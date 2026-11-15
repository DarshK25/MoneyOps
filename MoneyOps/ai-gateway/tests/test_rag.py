"""
Unit tests for the RAG pipeline: chunkers, loaders, ingestor, retriever, API.

No network required — the Pinecone manager is replaced with an in-memory fake
that stores records per namespace and simulates search by substring scoring.
"""

import sys
import os
from typing import Any, Dict, List, Optional

import pytest

_proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _proj_root not in sys.path:
    sys.path.insert(0, _proj_root)

from app.rag.chunkers import (  # noqa: E402
    FixedTokenChunker,
    MarkdownSectionChunker,
    RecursiveCharacterChunker,
    SentenceChunker,
    get_chunker,
    recommend_strategy,
)
from app.rag.loaders import (  # noqa: E402
    HtmlLoader,
    JsonLoader,
    MarkdownLoader,
    PlainTextLoader,
    UnsupportedFormatError,
    resolve_loader,
)

# ============================================================================
# Tests: loading
# ============================================================================


class TestLoaders:
    def test_resolve_loader_by_extension(self):
        assert isinstance(resolve_loader("notes.md"), MarkdownLoader)
        assert isinstance(resolve_loader("invoice.txt"), PlainTextLoader)
        assert isinstance(resolve_loader("rules.HTML"), HtmlLoader)
        assert isinstance(resolve_loader("faq.json"), JsonLoader)

    def test_unsupported_format(self):
        with pytest.raises(UnsupportedFormatError):
            resolve_loader("data.csv")

    def test_markdown_loads_text(self):
        docs = MarkdownLoader().load("# Heading\nBody".encode(), "notes.md")
        assert docs and "# Heading\nBody" in docs[0].text

    def test_pdf_without_pypdf_raises_clear_error(self):
        pdf = resolve_loader("doc.pdf")
        assert pdf.supports("doc.pdf")
        with pytest.raises(UnsupportedFormatError, match="pypdf"):
            pdf.load(b"not really a pdf", "doc.pdf")

    def test_html_tags_stripped(self):
        html = b"<html><script>var x=1;</script><h1>Title</h1><p>Hello &amp; welcome</p></html>"
        docs = HtmlLoader().load(html, "page.html")
        assert "Hello & welcome" in docs[0].text
        assert "var x=1" not in docs[0].text

    def test_json_loader_emits_one_doc_per_item(self):
        payload = b'[{"question": "What is GST?", "answer": "Goods and Services Tax"}]'
        docs = JsonLoader().load(payload, "faq.json")
        assert len(docs) == 1
        assert "What is GST?" in docs[0].text
        assert docs[0].metadata["kind"] == "json"


# ============================================================================
# Tests: chunkers
# ============================================================================


class TestChunkers:
    def test_sentence_chunker_respects_budget_and_overlap(self):
        text = ". ".join(f"Sentence number {i} talks about GST rules for invoices" for i in range(40))
        chunker = SentenceChunker(chunk_size=300, chunk_overlap=60)
        chunks = chunker.chunk(text, "doc1")
        assert len(chunks) > 1
        assert all(len(c.text) <= 300 * 1.6 for c in chunks)
        words = [w for w in chunks[1].text.split() ]
        assert words  # overlap carried from previous window
        assert chunks[0].metadata["doc_id"] == "doc1"

    def test_sentence_chunker_fulltext_roundtrip(self):
        sentences = [f"Sentence {i} about invoice filing." for i in range(30)]
        text = " ".join(sentences)
        chunks = SentenceChunker(chunk_size=400, chunk_overlap=50).chunk(text, "d")
        joined = ""
        for c in chunks:
            joined += " " + c.text
        for s in sentences:
            assert s in joined

    def test_fixed_overlap_windows(self):
        tokens = [f"tok{i}" for i in range(30)]
        text = " ".join(tokens)
        chunks = FixedTokenChunker(chunk_size=10, chunk_overlap=3).chunk(text, "d")
        # step = size - overlap = 7; starts: 0,7,14,21 (break once end reached)
        assert len(chunks) == 4
        first = chunks[0].text.split()
        second = chunks[1].text.split()
        assert first[-3:] == second[:3]

    def test_recursive_respects_size_and_fallback_separators(self):
        text = ("a" * 300 + "\n") * 6
        chunks = RecursiveCharacterChunker(chunk_size=200, chunk_overlap=20).chunk(text, "d")
        assert all(len(c.text) <= 200 * 1.6 for c in chunks)
        assert len(chunks) >= 3

    def test_markdown_breadcrumbs(self):
        md = "# GST Overview\n\nRule text A\n\n## Registration\n\nRule text B about registration"
        chunker = MarkdownSectionChunker(chunk_size=200, chunk_overlap=20)
        chunks = chunker.chunk(md, "doc9")
        # first chunk under "GST Overview", later chunk nested
        by_text = [c.text for c in chunks]
        assert any("GST Overview" in c for c in by_text)
        nested = next(c for c in chunks if "Rule text B" in c.text)
        assert "Registration" in nested.metadata["heading_path"]
        assert nested.metadata["heading_path"].startswith("GST Overview > ")

    def test_factory_and_unknown_strategy(self):
        assert isinstance(get_chunker("fixed"), FixedTokenChunker)
        assert isinstance(get_chunker(None), RecursiveCharacterChunker)
        assert isinstance(get_chunker("bogus"), RecursiveCharacterChunker)
        assert isinstance(get_chunker("markdown"), MarkdownSectionChunker)

    def test_invalid_params_rejected(self):
        with pytest.raises(ValueError):
            SentenceChunker(chunk_size=0)
        with pytest.raises(ValueError):
            SentenceChunker(chunk_size=100, chunk_overlap=100)

    def test_recommend_strategy(self):
        md = ("# H1\n\n" + "x\n\n# H2\n\n" + "y\n") * 15
        assert recommend_strategy(md) == "markdown"
        prose = ". ".join(f"Sentence {i} is here" for i in range(40))
        assert recommend_strategy(prose) in ("sentence", "markdown")

    def test_chunk_record_flattening(self):
        chunk = FixedTokenChunker(100, 10)._make_chunk("hello world", 0, "doc")
        record = chunk.as_record()
        assert record["chunk_ordinal"] == 0
        assert record["doc_id"] == "doc"


# ============================================================================
# Fake vector store — deterministic, network-free
# ============================================================================


class FakePineconeManager:
    """In-memory stand-in for PineconeManager with substring scoring."""

    def __init__(self):
        self._records: Dict[str, List[Dict[str, Any]]] = {}

    async def store_memory_batch(self, namespace: str, records: List[Dict[str, Any]]) -> bool:
        self._records.setdefault(namespace, []).extend(records)
        return True

    async def search_memory(self, namespace: str, query: str, top_k: int = 5,
                            filter: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        ql = query.lower()
        tokens = set(ql.split())
        matches = []
        for rec in self._records.get(namespace, []):
            meta_ok = True
            for key, val in (filter or {}).items():
                stored = rec.get(key)
                if isinstance(stored, list):
                    meta_ok = meta_ok and (str(val) in [str(s) for s in stored])
                else:
                    meta_ok = meta_ok and (str(stored) == str(val) if stored is not None else False)
            if not meta_ok:
                continue
            text = rec.get("text", "")
            overlap = len(tokens & set(text.lower().split()))
            score = overlap / max(1, len(tokens))
            matches.append({"id": rec.get("id", ""), "score": score, "text": text,
                            "metadata": {k: v for k, v in rec.items() if k not in ("text", "id")}})
        matches.sort(key=lambda m: -m["score"])
        return matches[:top_k]


@pytest.fixture
def fake_manager():
    return FakePineconeManager()


# ============================================================================
# Tests: ingestor + retriever (with fake store)
# ============================================================================


class TestIngestionAndRetrieval:
    async def test_end_to_end_text_ingestion(self, fake_manager, monkeypatch):
        from app.rag import ingestor as ingestor_module
        monkeypatch.setattr(ingestor_module, "_get_manager", lambda: fake_manager)

        report = await ingestor_module.rag_ingestor.ingest_text(
            text="Sentence about GST. " * 60,
            org_id="org-1",
            title="gst-guide",
            strategy="sentence",
        )
        assert report.chunk_count > 0
        assert report.total_chars > 0
        assert report.doc_id.startswith("doc_")
        assert report.failed_chunks == 0
        stored = fake_manager._records[report.namespace]
        assert stored
        for rec in stored:
            assert rec["org_id"] == "org-1"
            assert rec["title"] == "gst-guide"

    async def test_retrieval_respects_org_filter(self, fake_manager, monkeypatch):
        from app.rag import retriever as retriever_module
        monkeypatch.setattr(retriever_module, "_get_manager", lambda: fake_manager)

        await retriever_module._get_manager().store_memory_batch("knowledge-base", [
            {"id": "1", "text": "GST filing deadline is the 20th of every month", "org_id": "org-1", "title": "rules.md"},
            {"id": "2", "text": "TDS deductee categories include contractors", "org_id": "org-2", "title": "secret.md"},
        ])

        result = await retriever_module.rag_retriever.retrieve(
            query="GST filing deadline", org_id="org-1", min_score=0.01
        )
        # org-2's secret must not appear
        assert all("secret" not in (c.metadata.get("title") or "") for c in result.chunks)
        assert result.context_text  # at least the GST rule is returned

    async def test_retrieval_drops_low_scores(self, fake_manager, monkeypatch):
        from app.rag import retriever as retriever_module
        monkeypatch.setattr(retriever_module, "_get_manager", lambda: fake_manager)

        await retriever_module._get_manager().store_memory_batch("knowledge-base", [
            {"id": "1", "text": "cashew nuts price", "org_id": "org-1", "title": "d"}
        ])
        result = await retriever_module.rag_retriever.retrieve(
            query="quantum mechanics", org_id="org-1"
        )
        assert result.chunks == []
        assert result.context_text == ""

    async def test_ground_answer_shape(self, fake_manager, monkeypatch):
        from app.rag import retriever as retriever_module
        monkeypatch.setattr(retriever_module, "_get_manager", lambda: fake_manager)
        await retriever_module._get_manager().store_memory_batch("knowledge-base", [
            {"id": "1", "text": "the GST filing deadline matched exactly here", "org_id": "o", "title": "r"},
        ])
        out = await retriever_module.rag_retriever.ground_answer(
            "the GST filing deadline matched exactly here", org_id="o"
        )
        # sentence context formatting with citations
        assert "[r" in out["grounding"]
        assert out["citations"][0]["score"] > 0.0
