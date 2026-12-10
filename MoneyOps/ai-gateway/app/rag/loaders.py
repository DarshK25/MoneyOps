"""
Document loaders for RAG ingestion.

A loader turns raw bytes/str into one or more LoadedDocument objects with
consistent metadata. PDF support uses `pypdf` when installed and degrades to
an explicit error otherwise (no silent empty text).

Strategy: the registry picks the loader by file extension and returns
LoadedDocument objects ready for the chunker.
"""

import html
import io
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.utils.logger import get_logger

logger = get_logger(__name__)


class UnsupportedFormatError(Exception):
    """Raised when no loader can handle the given filename / media type."""


@dataclass
class LoadedDocument:
    """A loaded, ready-to-chunk document."""

    text: str
    title: str
    source_name: str
    kind: str  # text | markdown | pdf_page | json
    metadata: Dict[str, Any] = field(default_factory=dict)


class DocumentLoader:
    """Interface: a loader declares support and converts content to documents."""

    extensions: tuple = ()
    kind: str = "text"

    def supports(self, filename: str) -> bool:
        fname = (filename or "").lower()
        return any(fname.endswith(ext) for ext in self.extensions)

    def load(self, content: bytes, filename: str) -> List[LoadedDocument]:
        raise NotImplementedError


class PlainTextLoader(DocumentLoader):
    """Best for: .txt and conveniently anything else unstructured."""

    extensions = (".txt", ".text")
    kind = "text"

    def load(self, content: bytes, filename: str) -> List[LoadedDocument]:
        text = _decode_text(content)
        return [_doc(text, _strip_ext(filename), self)]


class MarkdownLoader(DocumentLoader):
    """Best for: .md files — MarkdownSectionChunker consumes these happily."""

    extensions = (".md", ".markdown")
    kind = "markdown"

    def load(self, content: bytes, filename: str) -> List[LoadedDocument]:
        text = _decode_text(content)
        return [_doc(text, _strip_ext(filename), self)]


class PdfLoader(DocumentLoader):
    """Best for: .pdf — one LoadedDocument per page (page number kept in
    metadata so retried chunks can cite 'page 7'). Requires `pypdf`."""

    extensions = (".pdf",)
    kind = "pdf_page"

    def load(self, content: bytes, filename: str) -> List[LoadedDocument]:
        try:
            from pypdf import PdfReader
        except ImportError as exc:  # pragma: no cover - exercised in docs
            raise UnsupportedFormatError(
                "PDF ingestion requires the optional `pypdf` package: pip install pypdf"
            ) from exc

        reader = PdfReader(io.BytesIO(content))
        title = _strip_ext(filename)
        docs: List[LoadedDocument] = []
        for page_no, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if not page_text:
                continue
            docs.append(LoadedDocument(
                text=page_text,
                title=title,
                source_name=filename,
                kind=self.kind,
                metadata={"page": page_no, "page_count": len(reader.pages)},
            ))
        if not docs:
            raise ValueError(f"PDF '{filename}' contains no extractable text")
        logger.info("pdf_loaded", file=filename, pages=len(docs))
        return docs


class HtmlLoader(DocumentLoader):
    """Best for: .html — naive tag stripping is good enough for circulars."""

    extensions = (".html", ".htm")
    kind = "text"

    TAG = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)
    ANY_TAG = re.compile(r"<[^>]+>")

    def load(self, content: bytes, filename: str) -> List[LoadedDocument]:
        text = _decode_text(content)
        text = self.TAG.sub(" ", text)
        text = self.ANY_TAG.sub(" ", text)
        text = html.unescape(text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
        return [_doc(text.strip(), _strip_ext(filename), self)]


HTMLLoader = HtmlLoader


class JsonLoader(DocumentLoader):
    """Best for: .json — each top-level item becomes one document (faq sets)."""

    extensions = (".json",)
    kind = "json"

    def load(self, content: bytes, filename: str) -> List[LoadedDocument]:
        payload = json.loads(_decode_text(content))
        title = _strip_ext(filename)
        docs: List[LoadedDocument] = []

        def _emit(obj: Any, label: str):
            if isinstance(obj, str) and obj.strip():
                docs.append(_doc(obj, label, self, {"item": label}))
            elif isinstance(obj, dict):
                text_parts = [
                    f"{k}: {v}" for k, v in obj.items() if isinstance(v, (str, int, float, bool))
                ]
                if text_parts:
                    docs.append(_doc("\n".join(text_parts), label, self, {"item": label}))
            elif isinstance(obj, list):
                for i, item in enumerate(obj):
                    _emit(item, f"{label}[{i}]")

        _emit(payload, title)
        if not docs:
            raise ValueError(f"JSON '{filename}' produced no text documents")
        return docs


JSONLoader = JsonLoader
PDFLoader = PdfLoader


def _decode_text(content: bytes) -> str:
    if isinstance(content, str):
        return content
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return content.decode(encoding)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return content.decode("utf-8", errors="replace")


def _strip_ext(filename: str) -> str:
    base = (filename or "document").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return base.rsplit(".", 1)[0] or "document"


def _doc(text: str, title: str, loader: DocumentLoader, extra: Optional[Dict[str, Any]] = None) -> LoadedDocument:
    metadata = {"kind": loader.kind}
    if extra:
        metadata.update(extra)
    return LoadedDocument(text=text, title=title, source_name=title, kind=loader.kind, metadata=metadata)


_STACK: List[DocumentLoader] = [JsonLoader(), MarkdownLoader(), HtmlLoader(), PdfLoader(), PlainTextLoader()]


def resolve_loader(filename: str) -> DocumentLoader:
    """Pick a loader for the given filename, or raise UnsupportedFormatError."""
    for loader in _STACK:
        if loader.supports(filename):
            return loader
    raise UnsupportedFormatError(f"No loader registered for file '{filename}'")
