"""Tests for RAG lexical/MMR reranking and retrieval quality metrics."""

from typing import Any, Dict, List, Optional

import pytest
from prometheus_client import generate_latest

from app.rag.retriever import RagReranker, RagRetriever, RetrievedChunk


def chunk(chunk_id: str, text: str, score: float, **metadata: Any) -> RetrievedChunk:
    return RetrievedChunk(chunk_id=chunk_id, text=text, score=score, metadata=metadata)


class FakeManager:
    def __init__(self, hits: List[Dict[str, Any]]):
        self.hits = hits

    async def search_memory(
        self,
        namespace: str,
        query: str,
        top_k: int = 5,
        filter: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        return self.hits[:top_k]


class BrokenManager:
    async def search_memory(self, *args: Any, **kwargs: Any) -> List[Dict[str, Any]]:
        raise RuntimeError("pinecone unavailable")


def test_reranker_promotes_exact_query_terms() -> None:
    segments = [
        chunk("generic", "General business guidance and operational advice", 0.9),
        chunk("gst", "GST filing deadline is the 20th of every month", 0.55),
        chunk("tds", "TDS payment schedule for contractors", 0.5),
    ]
    reranker = RagReranker(lexical_weight=0.6, mmr_lambda=1.0)

    ranked = reranker.rerank("GST filing deadline", segments, top_k=2)

    assert [item.chunk_id for item in ranked] == ["gst", "generic"]
    assert ranked[0].metadata["lexical_score"] == 0.7
    assert ranked[0].metadata["rerank_score"] > ranked[1].metadata["rerank_score"]


def test_mmr_prefers_diverse_evidence_over_duplicates() -> None:
    segments = [
        chunk("a", "gst filing deadline rules and late fee details", 0.9),
        chunk("b", "gst filing deadline rules and late fee details", 0.88),
        chunk("c", "tds payment schedule for contractors", 0.7),
    ]
    reranker = RagReranker(lexical_weight=0.0, mmr_lambda=0.5)

    ranked = reranker.rerank("gst filing deadline", segments, top_k=2)

    assert ranked[0].chunk_id == "a"
    assert ranked[1].chunk_id == "c"


def test_reranker_handles_empty_input() -> None:
    assert RagReranker().rerank("gst", [], top_k=5) == []
    assert RagReranker().rerank("gst", [chunk("a", "gst", 1.0)], top_k=0) == []


@pytest.mark.asyncio
async def test_retriever_reranks_candidate_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    hits = [
        {"id": "generic", "text": "General business guidance", "score": 0.9, "metadata": {}},
        {"id": "gst", "text": "GST filing deadline is monthly", "score": 0.55, "metadata": {}},
    ]
    manager = FakeManager(hits)
    from app.rag import retriever as retriever_module
    monkeypatch.setattr(retriever_module, "_get_manager", lambda: manager)

    retriever = RagRetriever(
        min_score=0.0,
        rerank_enabled=True,
        rerank_candidate_multiplier=2,
        lexical_weight=0.6,
        mmr_lambda=1.0,
    )
    result = await retriever.retrieve("GST filing deadline", org_id="org-1", top_k=1)

    assert result.reranked is True
    assert result.candidate_count == 2
    assert [item.chunk_id for item in result.chunks] == ["gst"]


@pytest.mark.asyncio
async def test_retriever_can_disable_reranking(monkeypatch: pytest.MonkeyPatch) -> None:
    hits = [
        {"id": "generic", "text": "General business guidance", "score": 0.9, "metadata": {}},
        {"id": "gst", "text": "GST filing deadline is monthly", "score": 0.55, "metadata": {}},
    ]
    manager = FakeManager(hits)
    from app.rag import retriever as retriever_module
    monkeypatch.setattr(retriever_module, "_get_manager", lambda: manager)

    retriever = RagRetriever(min_score=0.0, rerank_enabled=False)
    result = await retriever.retrieve("GST filing deadline", org_id="org-1", top_k=2)

    assert result.reranked is False
    assert [item.chunk_id for item in result.chunks] == ["generic", "gst"]


@pytest.mark.asyncio
async def test_retrieval_metrics_record_success_and_degraded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hits = [
        {"id": "gst", "text": "GST filing deadline is monthly", "score": 0.9, "metadata": {}},
    ]
    from app.rag import retriever as retriever_module

    monkeypatch.setattr(retriever_module, "_get_manager", lambda: FakeManager(hits))
    await RagRetriever(min_score=0.0, rerank_enabled=True).retrieve(
        "GST filing deadline", org_id="org-1"
    )

    monkeypatch.setattr(retriever_module, "_get_manager", lambda: BrokenManager())
    result = await RagRetriever(min_score=0.0).retrieve("GST", org_id="org-1")

    assert result.degraded is True
    body = generate_latest().decode("utf-8")
    assert 'rag_retrieval_outcomes_total{outcome="success"}' in body
    assert 'rag_retrieval_outcomes_total{outcome="degraded"}' in body
    assert "rag_rerank_score_delta_bucket" in body
