"""
Semantic retrieval over the RAG knowledge base (Pinecone records API).

The retriever is the read side of the pipeline and is deliberately thin:
search a namespace with an org filter, drop low-scored hits, assemble
grounding text with citation breadcrumbs. LLMs never see raw document soup -
they see formatted, attributed chunks.
"""

import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from app.config import settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "how", "in", "is", "it", "of", "on", "or", "that", "the", "this",
    "to", "was", "were", "what", "when", "where", "which", "who", "why", "with",
})


def _tokens(text: str) -> Set[str]:
    return {
        token
        for token in _TOKEN_RE.findall((text or "").lower())
        if len(token) > 1 and token not in _STOPWORDS
    }


def _jaccard(left: Set[str], right: Set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _metrics_module():
    try:
        from app.api.v1 import metrics as metrics_module
        return metrics_module
    except Exception:
        return None


def _record_retrieval_metrics(
    outcome: str,
    candidate_count: int,
    chunks: List["RetrievedChunk"],
    reranked: bool,
    latency_ms: float,
    score_delta: float = 0.0,
) -> None:
    metrics_module = _metrics_module()
    if metrics_module is None:
        return
    try:
        metrics_module.rag_query_total.labels(query_type="knowledge_base").inc()
        metrics_module.rag_retrieval_outcomes_total.labels(outcome=outcome).inc()
        metrics_module.rag_retrieval_latency_seconds.labels(
            index_type="knowledge_base"
        ).observe(latency_ms / 1000.0)
        metrics_module.rag_retrieval_candidates.labels(stage="candidates").observe(candidate_count)
        metrics_module.rag_retrieval_candidates.labels(stage="kept").observe(len(chunks))
        top_score = max((chunk.score for chunk in chunks), default=0.0)
        metrics_module.rag_top_score.labels(stage="kept").set(top_score)
        if reranked:
            metrics_module.rag_rerank_score_delta.observe(score_delta)
    except Exception:
        logger.debug("rag_metrics_error", exc_info=True)


def _get_manager():
    """
    Deferred import of the Pinecone singleton.

    Rationale: PineconeManager is constructed at import time elsewhere; here
    we resolve it per call so (a) RAG works with any backend swap in tests,
    (b) importing this module never requires a live vector store.
    """
    from app.memory.pinecone_manager import pinecone_manager
    return pinecone_manager


@dataclass
class RetrievedChunk:
    chunk_id: str
    text: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RetrievalResult:
    query: str
    chunks: List[RetrievedChunk]
    context_text: str
    total_results: int
    retrieval_ms: float
    namespace: str
    degraded: bool = False
    error: Optional[str] = None
    reranked: bool = False
    candidate_count: int = 0


class RagReranker:
    """
    Hybrid lexical + semantic reranker with maximal marginal relevance.

    Vector search is good at recall but can rank generic chunks above exact
    term matches. This reranker blends the vector score with query-term
    coverage in the chunk body and metadata, then applies MMR so near
    duplicate chunks do not crowd out diverse evidence.
    """

    def __init__(self, lexical_weight: float = 0.35, mmr_lambda: float = 0.75):
        if not 0.0 <= lexical_weight <= 1.0:
            raise ValueError("lexical_weight must be between 0 and 1")
        if not 0.0 <= mmr_lambda <= 1.0:
            raise ValueError("mmr_lambda must be between 0 and 1")
        self.lexical_weight = lexical_weight
        self.mmr_lambda = mmr_lambda

    def _relevance(self, query_tokens: Set[str], chunk: RetrievedChunk) -> Tuple[float, float]:
        if not query_tokens:
            return chunk.score, 0.0
        body = _tokens(chunk.text)
        metadata = _tokens(" ".join(
            str(chunk.metadata.get(key, ""))
            for key in ("title", "source_name", "heading_path", "heading")
        ))
        body_coverage = len(query_tokens & body) / len(query_tokens)
        metadata_coverage = len(query_tokens & metadata) / len(query_tokens)
        lexical = (0.7 * body_coverage) + (0.3 * metadata_coverage)
        relevance = ((1.0 - self.lexical_weight) * chunk.score) + (
            self.lexical_weight * lexical
        )
        return relevance, lexical

    def rerank(
        self,
        query: str,
        chunks: List[RetrievedChunk],
        top_k: int,
    ) -> List[RetrievedChunk]:
        if not chunks or top_k <= 0:
            return []

        query_tokens = _tokens(query)
        scored: List[Tuple[RetrievedChunk, float, float]] = []
        for chunk in chunks:
            relevance, lexical = self._relevance(query_tokens, chunk)
            scored.append((chunk, relevance, lexical))
        scored.sort(key=lambda item: item[1], reverse=True)

        selected: List[Tuple[RetrievedChunk, float, float]] = []
        selection_tokens: List[Set[str]] = []
        pool = list(scored)
        while pool and len(selected) < top_k:
            best_index = 0
            best_value = float("-inf")
            for index, (chunk, relevance, _) in enumerate(pool):
                chunk_tokens = _tokens(chunk.text)
                redundancy = max(
                    (_jaccard(chunk_tokens, chosen) for chosen in selection_tokens),
                    default=0.0,
                )
                value = (self.mmr_lambda * relevance) - (
                    (1.0 - self.mmr_lambda) * redundancy
                )
                if value > best_value:
                    best_value = value
                    best_index = index

            chunk, relevance, lexical = pool.pop(best_index)
            selection_tokens.append(_tokens(chunk.text))
            selected.append((
                RetrievedChunk(
                    chunk_id=chunk.chunk_id,
                    text=chunk.text,
                    score=chunk.score,
                    metadata={
                        **chunk.metadata,
                        "rerank_score": round(relevance, 6),
                        "lexical_score": round(lexical, 6),
                    },
                ),
                relevance,
                lexical,
            ))

        return [item[0] for item in selected]


class RagRetriever:
    """
    Retrieval over the `knowledge-base` namespace.

    Tenant isolation: every search carries an org_id equality filter - this is
    the same discipline the backend enforces with OrgContext. A filter is also
    the cheapest "where" clause the vector DB offers (metadata filtering
    happens pre-ANN so it doesn't slow the search).
    """

    def __init__(
        self,
        min_score: Optional[float] = None,
        rerank_enabled: Optional[bool] = None,
        rerank_candidate_multiplier: Optional[int] = None,
        lexical_weight: Optional[float] = None,
        mmr_lambda: Optional[float] = None,
    ):
        self.min_score = settings.RAG_MIN_SCORE if min_score is None else min_score
        self.rerank_enabled = (
            settings.RAG_RERANK_ENABLED if rerank_enabled is None else rerank_enabled
        )
        self.rerank_candidate_multiplier = max(
            1,
            rerank_candidate_multiplier
            if rerank_candidate_multiplier is not None
            else settings.RAG_RERANK_CANDIDATE_MULTIPLIER,
        )
        self.reranker = RagReranker(
            lexical_weight=(
                settings.RAG_RERANK_LEXICAL_WEIGHT
                if lexical_weight is None
                else lexical_weight
            ),
            mmr_lambda=(
                settings.RAG_RERANK_MMR_LAMBDA if mmr_lambda is None else mmr_lambda
            ),
        )

    def _format_chunk(self, chunk: RetrievedChunk) -> str:
        meta = chunk.metadata
        source = meta.get("title") or meta.get("source_name") or "document"
        heading = meta.get("heading_path") or meta.get("heading") or ""
        page = f" (page {meta['page']})" if meta.get("page") else ""
        prefix = f"[{source}" + (f" | {heading}" if heading else "") + f"{page}]"
        return f"{prefix} {chunk.text}"

    async def retrieve(
        self,
        query: str,
        org_id: str,
        top_k: Optional[int] = None,
        min_score: Optional[float] = None,
        filter_extra: Optional[Dict[str, Any]] = None,
    ) -> RetrievalResult:
        started = time.perf_counter()
        k = top_k or settings.RAG_TOP_K
        threshold = self.min_score if min_score is None else min_score
        candidate_k = k * self.rerank_candidate_multiplier if self.rerank_enabled else k
        vector_filter: Dict[str, Any] = {"org_id": org_id}
        if filter_extra:
            vector_filter.update(filter_extra)

        try:
            hits = await _get_manager().search_memory(
                settings.RAG_NAMESPACE,
                query,
                candidate_k,
                vector_filter,
            )
        except Exception as exc:
            logger.error("rag_retrieve_error", query=query[:80], error=str(exc))
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            _record_retrieval_metrics(
                outcome="degraded",
                candidate_count=0,
                chunks=[],
                reranked=False,
                latency_ms=elapsed_ms,
            )
            return RetrievalResult(
                query=query, chunks=[], context_text="", total_results=0,
                retrieval_ms=elapsed_ms,
                namespace=settings.RAG_NAMESPACE, degraded=True, error=str(exc),
            )

        chunks = [
            RetrievedChunk(
                chunk_id=hit.get("id", ""),
                text=hit.get("text", ""),
                score=float(hit.get("score") or 0.0),
                metadata=hit.get("metadata", {}),
            )
            for hit in hits
        ]
        candidates = [c for c in chunks if c.score >= threshold]
        semantic_top_score = max((c.score for c in candidates), default=0.0)

        if self.rerank_enabled:
            kept = self.reranker.rerank(query, candidates, k)
        else:
            kept = candidates[:k]

        score_delta = max((c.score for c in kept), default=0.0) - semantic_top_score
        context_text = "\n\n".join(self._format_chunk(c) for c in kept)

        result = RetrievalResult(
            query=query,
            chunks=kept,
            context_text=context_text,
            total_results=len(chunks),
            retrieval_ms=round((time.perf_counter() - started) * 1000, 2),
            namespace=settings.RAG_NAMESPACE,
            reranked=self.rerank_enabled,
            candidate_count=len(candidates),
        )
        outcome = "empty" if not kept else "success"
        _record_retrieval_metrics(
            outcome=outcome,
            candidate_count=len(candidates),
            chunks=kept,
            reranked=self.rerank_enabled,
            latency_ms=result.retrieval_ms,
            score_delta=score_delta,
        )
        logger.info(
            "rag_retrieved",
            query=query[:80],
            org_id=(org_id or "")[:8],
            hits=len(chunks),
            candidates=len(candidates),
            kept=len(kept),
            reranked=self.rerank_enabled,
            ms=result.retrieval_ms,
        )
        return result

    async def ground_answer(
        self,
        query: str,
        org_id: str,
        top_k: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Convenience API for agents: returns (grounding block, citations,
        availability flag) ready to be appended to an LLM context or reply.
        """
        result = await self.retrieve(query, org_id, top_k=top_k)
        citations = [
            {
                "chunk_id": c.chunk_id,
                "score": round(c.score, 4),
                "meta": {
                    k: c.metadata.get(k)
                    for k in (
                        "doc_id", "title", "heading_path", "page", "source_line",
                        "rerank_score", "lexical_score",
                    )
                    if c.metadata.get(k) is not None
                },
            }
            for c in result.chunks
        ]
        return {
            "available": bool(result.context_text) and not result.degraded,
            "grounding": result.context_text,
            "citations": citations,
            "retrieval_ms": result.retrieval_ms,
            "error": result.error,
        }


# Module-level convenience instance
rag_retriever = RagRetriever()
