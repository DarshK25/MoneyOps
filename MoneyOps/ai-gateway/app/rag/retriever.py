"""
Semantic retrieval over the RAG knowledge base (Pinecone records API).

The retriever is the read side of the pipeline and is deliberately thin:
search a namespace with an org filter, drop low-scored hits, assemble
grounding text with citation breadcrumbs. LLMs never see raw document soup -
they see formatted, attributed chunks.
"""

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.config import settings
from app.utils.logger import get_logger

logger = get_logger(__name__)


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


class RagRetriever:
    """
    Retrieval over the `knowledge-base` namespace.

    Tenant isolation: every search carries an org_id equality filter - this is
    the same discipline the backend enforces with OrgContext. A filter is also
    the cheapest "where" clause the vector DB offers (metadata filtering
    happens pre-ANN so it doesn't slow the search).
    """

    def __init__(self, min_score: Optional[float] = None):
        self.min_score = settings.RAG_MIN_SCORE if min_score is None else min_score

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
        vector_filter: Dict[str, Any] = {"org_id": org_id}
        if filter_extra:
            vector_filter.update(filter_extra)

        try:
            hits = await _get_manager().search_memory(
                settings.RAG_NAMESPACE,
                query,
                k,
                vector_filter,
            )
        except Exception as exc:
            logger.error("rag_retrieve_error", query=query[:80], error=str(exc))
            return RetrievalResult(
                query=query, chunks=[], context_text="", total_results=0,
                retrieval_ms=round((time.perf_counter() - started) * 1000, 2),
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
        kept = [c for c in chunks if c.score >= threshold]
        context_text = "\n\n".join(self._format_chunk(c) for c in kept)

        result = RetrievalResult(
            query=query,
            chunks=kept,
            context_text=context_text,
            total_results=len(chunks),
            retrieval_ms=round((time.perf_counter() - started) * 1000, 2),
            namespace=settings.RAG_NAMESPACE,
        )
        logger.info(
            "rag_retrieved",
            query=query[:80],
            org_id=(org_id or "")[:8],
            hits=len(chunks),
            kept=len(kept),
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
                    for k in ("doc_id", "title", "heading_path", "page", "source_line")
                    if c.metadata.get(k)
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
