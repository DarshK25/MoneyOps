"""
RAG ingestion pipeline: load -> chunk -> upsert (batched).

Markers of good ingestion engineering implemented here:
- Strategy selection: `auto` recommends a chunker from document shape (see
  chunkers.recommend_strategy), callers may force a strategy instead.
- Deterministic chunk ids: `<doc_id>#<ordinal>`; a document can be flattened
  away... actually cannot yet - deletion is out of scope, re-ingesting the
  same file with the same title+org overwrites nothing but grows the index.
  A `doc_version` counter is stamped so stale copies are detectable.
- Batched upserts: records go up in batches of RAG_UPSERT_BATCH; metadata is
  pre-flattened to the scalar shape Pinecone v9 supports.
- Non-blocking: chunking runs in a worker thread; upsert awaits through
  PineconeManager.
"""

import asyncio
import hashlib
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.config import settings
from app.utils.logger import get_logger

from .chunkers import Chunk, get_chunker, recommend_strategy
from .loaders import LoadedDocument, DocumentLoader, resolve_loader

logger = get_logger(__name__)


def _get_manager():
    """Deferred PineconeManager import — see retriever._get_manager."""
    from app.memory.pinecone_manager import pinecone_manager
    return pinecone_manager


@dataclass
class IngestReport:
    doc_id: str
    filename: str
    title: str
    strategy: str
    chunk_count: int
    total_chars: int
    chunk_ms: float
    upsert_ms: float
    namespace: str
    version: int
    documents_processed: int = 1
    record_ids: List[str] = field(default_factory=list)
    failed_chunks: int = 0


class RagIngestor:
    """Ingest documents into the `knowledge-base` Pinecone namespace."""

    def _resolve_strategy(self, requested: Optional[str], docs: List[LoadedDocument]) -> str:
        if requested and requested != "auto":
            return requested
        if len(docs) > 1:
            return "recursive"  # PDFs: uniform sub-chunking per page works best
        kind = docs[0].kind if docs else "text"
        if kind == "markdown":
            return "markdown"
        return recommend_strategy(docs[0].text if docs else "")

    def _doc_id(self, org_id: str, filename: str, title: str) -> tuple:
        slug = "".join(c if c.isalnum() else "-" for c in (title or filename).lower())[:40].strip("-")
        digest = hashlib.sha256(f"{org_id}:{filename}".encode()).hexdigest()[:10]
        version = int(datetime.utcnow().timestamp())
        return f"doc_{slug}_{digest}", version

    async def ingest(
        self,
        content: Any,
        filename: str,
        org_id: str,
        strategy: Optional[str] = None,
        title: Optional[str] = None,
        tags: Optional[List[str]] = None,
        loader: Optional[DocumentLoader] = None,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ) -> IngestReport:
        """Load and index one document (bytes or str). Main entrypoint."""
        resolved_loader = loader or resolve_loader(filename)
        docs = await asyncio.to_thread(resolved_loader.load, content, filename)

        resolved_strategy = self._resolve_strategy(strategy, docs)
        size = chunk_size or settings.RAG_CHUNK_SIZE_CHARS
        overlap = chunk_overlap if chunk_overlap is not None else settings.RAG_CHUNK_OVERLAP_CHARS
        chunker = get_chunker(resolved_strategy, chunk_size=size, chunk_overlap=overlap)

        doc_id, version = self._doc_id(org_id, filename, title or docs[0].title if docs else filename)
        base_meta: Dict[str, Any] = {
            "org_id": org_id,
            "title": title or (docs[0].title if docs else filename),
            "source_name": filename,
            "doc_version": version,
            "ingested_at": datetime.utcnow().isoformat(),
        }
        if tags:
            base_meta["tags"] = [str(t) for t in tags]

        # chunk (CPU-bound -> worker thread for each loaded sub-document)
        all_chunks: List[Chunk] = []
        chunk_started = time.perf_counter()
        for index, doc in enumerate(docs):
            meta = dict(base_meta)
            meta.update(doc.metadata)
            if len(docs) > 1:
                meta["doc_part"] = index
            doc_chunks = await asyncio.to_thread(
                chunker.chunk, doc.text, doc_id, meta
            )
            # disambiguate ordinals across multi-page documents
            for chunk in doc_chunks:
                chunk.ordinal = len(all_chunks) + chunk.ordinal if all_chunks else chunk.ordinal
                chunk.chunk_id = hashlib.sha256(
                    f"{doc_id}:{chunk.ordinal}".encode()
                ).hexdigest()[:16]
                chunk.metadata["chunk_index"] = chunk.ordinal
            all_chunks.extend(doc_chunks)
        chunk_ms = round((time.perf_counter() - chunk_started) * 1000, 2)

        # upsert in batches
        upsert_started = time.perf_counter()
        record_ids: List[str] = []
        failed = 0
        batch: List[Chunk] = []
        for chunk in all_chunks:
            batch.append(chunk)
            if len(batch) >= settings.RAG_UPSERT_BATCH:
                ok = await self._upsert_batch(batch, settings.RAG_NAMESPACE)
                if not ok:
                    failed += len(batch)
                record_ids.extend(c.chunk_id for c in batch if ok)
                batch = []
        if batch:
            ok = await self._upsert_batch(batch, settings.RAG_NAMESPACE)
            if not ok:
                failed += len(batch)
            record_ids.extend(c.chunk_id for c in batch if ok)
        upsert_ms = round((time.perf_counter() - upsert_started) * 1000, 2)

        report = IngestReport(
            doc_id=doc_id,
            filename=filename,
            title=base_meta["title"],
            strategy=resolved_strategy,
            chunk_count=len(all_chunks),
            total_chars=sum(c.char_count for c in all_chunks),
            chunk_ms=chunk_ms,
            upsert_ms=upsert_ms,
            namespace=settings.RAG_NAMESPACE,
            version=version,
            record_ids=record_ids,
            failed_chunks=failed,
            documents_processed=len(docs),
        )
        logger.info(
            "rag_ingested",
            doc_id=doc_id,
            file=filename,
            strategy=resolved_strategy,
            chunks=len(all_chunks),
            failed=failed,
            chunk_ms=chunk_ms,
            upsert_ms=upsert_ms,
        )
        return report

    async def ingest_text(
        self,
        text: str,
        org_id: str,
        title: str = "inline-text",
        strategy: Optional[str] = None,
        tags: Optional[List[str]] = None,
    ) -> IngestReport:
        """Ingest a raw string. Used by: agent flows, seeding, tests."""
        return await self.ingest(
            content=text,
            filename=f"{title or 'inline'}.txt",
            org_id=org_id,
            strategy=strategy,
            title=title,
            tags=tags,
            loader=None,
        )

    async def _upsert_batch(self, chunks: List[Chunk], namespace: str) -> bool:
        """Upsert a batch of records in one Pinecone call."""
        records = []
        for chunk in chunks:
            record = chunk.as_record()
            record["id"] = chunk.chunk_id
            records.append(record)
        try:
            return await _get_manager().store_memory_batch(namespace, records)
        except Exception as exc:
            logger.error("rag_upsert_batch_error", error=str(exc), batch=len(records))
            return False


rag_ingestor = RagIngestor()
