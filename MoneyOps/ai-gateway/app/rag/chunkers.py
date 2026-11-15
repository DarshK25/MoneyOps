"""
Chunking strategies for the RAG pipeline (strategy pattern).

Why chunking matters: Pinecone hosted embeddings (llama-text-embed-v2) have
a token ceiling, and retrieval quality degrades when a chunk is too big (diluted
meaning) or too small (lost context). Four strategies cover the realistic
corpus: rulebooks / prose, PDFs, markdown docs, anything else.
"""

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class Chunk:
    """A single retrievable unit produced by a ChunkingStrategy."""

    chunk_id: str
    text: str
    ordinal: int
    char_count: int
    metadata: Dict[str, Any] = field(default_factory=dict)

    def as_record(self) -> Dict[str, Any]:
        """Flattened record suitable for Pinecone upsert via PineconeManager."""
        record: Dict[str, Any] = {
            "text": self.text,
            "chunk_ordinal": self.ordinal,
            "char_count": self.char_count,
        }
        for key, value in self.metadata.items():
            record[key] = value
        return record


class ChunkingStrategy(ABC):
    """Base strategy: convert raw document text into a list of chunks."""

    def __init__(self, chunk_size: int = 800, chunk_overlap: int = 120):
        if chunk_shape_invalid(chunk_size):
            raise ValueError("chunk_size must be a positive integer")
        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must satisfy 0 <= overlap < chunk_size")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    @abstractmethod
    def chunk(self, text: str, doc_id: str, base_metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        """Split `text` into chunks, tagging each with `doc_id` and metadata."""

    def _make_chunk(self, text: str, ordinal: int, doc_id: str,
                    base_metadata: Optional[Dict[str, Any]] = None) -> Chunk:
        cleaned = text.strip()
        chunk_id = hashlib.sha256(f"{doc_id}:{ordinal}".encode()).hexdigest()[:16]
        metadata = dict(base_metadata or {})
        metadata.update({
            "doc_id": doc_id,
            "chunk_index": ordinal,
            "strategy": self.__class__.__name__,
        })
        return Chunk(
            chunk_id=chunk_id,
            text=cleaned,
            ordinal=ordinal,
            char_count=len(cleaned),
            metadata=metadata,
        )


class FixedTokenChunker(ChunkingStrategy):
    """
    Fixed window over whitespace-delimited tokens (approximates tokens well
    enough for english prose) with sliding overlap for continuity.
    Best for: bulk imports where structure is unknown and speed matters.
    """

    def chunk(self, text: str, doc_id: str, base_metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        tokens = text.split()
        if not tokens:
            return []
        step = max(1, self.chunk_size - self.chunk_overlap)
        chunks: List[Chunk] = []
        ordinal = 0
        for start in range(0, len(tokens), step):
            window = tokens[start:start + self.chunk_size]
            chunk_text = " ".join(window)
            chunks.append(self._make_chunk(chunk_text, ordinal, doc_id, base_metadata))
            ordinal += 1
            if start + self.chunk_size >= len(tokens):
                break
        return [c for c in chunks if c.text]


class SentenceChunker(ChunkingStrategy):
    """
    Splits into sentences then packs them into chunk_size windows, carrying
    `chunk_overlap` characters from the previous window for continuity.
    Best for: prose such as rulebooks, circulars, policy letters.
    """

    SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\u0900-\u097F])")

    def _sentences(self, text: str) -> List[str]:
        raw = self.SENTENCE_SPLIT.split(text.replace("\r\n", "\n"))
        return [s.strip() for s in raw if s and s.strip()]

    def chunk(self, text: str, doc_id: str, base_metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        # guard oversized sentences (no terminal punctuation) by hard splitting
        sentences: List[str] = []
        for sentence in self._sentences(text):
            if len(sentence) <= self.chunk_size * 1.5:
                sentences.append(sentence)
                continue
            sentences.extend(
                sentence[i:i + self.chunk_size]
                for i in range(0, len(sentence), self.chunk_size)
            )

        chunks: List[Chunk] = []
        current: List[str] = []
        current_len = 0
        tail = ""
        ordinal = 0

        for sentence in sentences:
            if current_len + len(sentence) + 1 > self.chunk_size and current:
                chunk_text = (tail + " " if tail else "") + " ".join(current)
                chunks.append(self._make_chunk(chunk_text, ordinal, doc_id, base_metadata))
                ordinal += 1
                # start next window with trailing overlap chars of the previous one
                tail = chunk_text[-self.chunk_overlap:].strip() if self.chunk_overlap else ""
                current = []
                current_len = 0
            current.append(sentence)
            current_len += len(sentence) + 1

        if current:
            chunk_text = (tail + " " if tail else "") + " ".join(current)
            chunks.append(self._make_chunk(chunk_text, ordinal, doc_id, base_metadata))
        return chunks


class RecursiveCharacterChunker(ChunkingStrategy):
    """
    Tries a hierarchy of separators (paragraph -> line -> sentence -> word ->
    char) so natural boundaries are respected with minimal splitting artifacts.
    This mirrors LangChain's RecursiveCharacterTextSplitter without the
    dependency. Best for: arbitrary text/resource bulk ingestion.
    """

    SEPARATORS = ["\n\n\n", "\n\n", "\n", ". ", "; ", ", ", " ", ""]

    def chunk(self, text: str, doc_id: str, base_metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        pieces = self._split(text, self.SEPARATORS)
        # merge small pieces into budgeted chunks
        merged: List[str] = []
        buf: List[str] = []
        buf_len = 0
        for piece in pieces:
            p = piece.strip()
            if not p:
                continue
            if buf_len + len(p) + 1 > self.chunk_size and buf:
                merged.append(" ".join(buf))
                overlap = buf[-1][-self.chunk_overlap:] if self.chunk_overlap else ""
                buf = [overlap.strip()] if overlap.strip() else []
                buf_len = len(buf[0]) + 1 if buf else 0
            buf.append(p)
            buf_len += len(p) + 1
        if buf:
            merged.append(" ".join(buf))
        return [
            self._make_chunk(t, i, doc_id, base_metadata)
            for i, t in enumerate(merged)
            if t.strip()
        ]

    def _split(self, text: str, separators: List[str]) -> List[str]:
        if not separators:
            return [text]
        sep, rest = separators[0], separators[1:]
        parts = text.split(sep) if sep else list(text)
        out: List[str] = []
        for part in parts:
            if len(part) <= self.chunk_size:
                out.append(part)
            else:
                out.extend(self._split(part, rest))
        return out


class MarkdownSectionChunker(ChunkingStrategy):
    """
    Splits markdown on headings, records the heading breadcrumb in metadata
    (retrieved at query time so answers can cite where a rule came from), and
    sub-chunks oversized sections with the recursive splitter. Best for: docs
    written in markdown.
    """

    HEADING = re.compile(r"^(#{1,6})\s+(.*)$")

    def __init__(self, chunk_size: int = 800, chunk_overlap: int = 120,
                 sub_splitter: Optional[ChunkingStrategy] = None):
        super().__init__(chunk_size, chunk_overlap)
        self.sub_splitter = sub_splitter or RecursiveCharacterChunker(chunk_size, chunk_overlap)

    def chunk(self, text: str, doc_id: str, base_metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        sections = self._sections(text)
        chunks: List[Chunk] = []
        ordinal = 0
        for heading_path, section_text, source_line in sections:
            if not section_text.strip():
                continue
            if len(section_text) <= self.chunk_size:
                pieces = [section_text]
            else:
                pieces = [c.text for c in self.sub_splitter.chunk(section_text, doc_id)]
            for piece in pieces:
                metadata = dict(base_metadata or {})
                metadata.update({
                    "heading_path": " > ".join(heading_path),
                    "heading": heading_path[-1] if heading_path else "",
                    "source_line": source_line,
                    "chunk_kind": "markdown_section",
                    "doc_id": doc_id,
                })
                chunk_id = hashlib.sha256(f"{doc_id}:{ordinal}".encode()).hexdigest()[:16]
                chunks.append(Chunk(
                    chunk_id=chunk_id,
                    text=piece.strip(),
                    ordinal=ordinal,
                    char_count=len(piece.strip()),
                    metadata=metadata,
                ))
                ordinal += 1
        return chunks

    def _sections(self, text: str) -> List[tuple]:
        sections: List[tuple] = []
        stack: List[str] = []
        current: List[str] = []
        source_line = 1
        for line_no, line in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
            match = self.HEADING.match(line)
            if match:
                if current:
                    sections.append((list(stack), "\n".join(current), source_line))
                level = len(match.group(1))
                stack = stack[:level - 1]
                stack.append(match.group(2).strip())
                current = [line]
                source_line = line_no
            else:
                current.append(line)
        if current:
            sections.append((list(stack), "\n".join(current), source_line))
        return sections


def chunk_shape_invalid(chunk_size: int) -> bool:
    return not isinstance(chunk_size, int) or chunk_size <= 0


_STRATEGIES = {
    "fixed": FixedTokenChunker,
    "sentence": SentenceChunker,
    "recursive": RecursiveCharacterChunker,
    "markdown": MarkdownSectionChunker,
}


def get_chunker(strategy: Optional[str] = None, chunk_size: int = 800,
                chunk_overlap: int = 120) -> ChunkingStrategy:
    """
    Factory. `strategy` is one of: fixed | sentence | recursive | markdown.
    Falls back to recursive for unknown/None values rather than failing - a
    bad strategy name should never block ingestion.
    """
    cls = _STRATEGIES.get((strategy or "recursive").lower())
    if cls is None:
        logger.warning("unknown_chunk_strategy", strategy=strategy, fallback="recursive")
        cls = RecursiveCharacterChunker
    if cls is MarkdownSectionChunker:
        return cls(chunk_size, chunk_overlap, sub_splitter=RecursiveCharacterChunker(chunk_size, chunk_overlap))
    return cls(chunk_size, chunk_overlap)


def recommend_strategy(text: str) -> str:
    """Heuristic: route a document to the chunking strategy best suited to it."""
    sample = text[:2000]
    heading_ratio = sum(1 for line in sample.splitlines() if MarkdownSectionChunker.HEADING.match(line)) / max(1, len(sample.splitlines()))
    if heading_ratio > 0.02:
        return "markdown"
    sentences = SentenceChunker.SENTENCE_SPLIT.findall(sample)
    if len(sentences) >= 8:
        return "sentence"
    return "recursive"
