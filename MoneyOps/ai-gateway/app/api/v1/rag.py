"""
RAG API - ingestion + retrieval endpoints for the knowledge base.

Mounted at /api/v1/rag by app.main. Tenant scoping: X-Org-Id header is
required and is stamped on every chunk / applied to every search so tenants
never see each other's documents.
"""

from fastapi import APIRouter, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field
from typing import Any, Dict, List, Optional

from app.config import settings
from app.rag.ingestor import rag_ingestor
from app.rag.loaders import UnsupportedFormatError
from app.rag.retriever import RagRetriever
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/rag", tags=["RAG"])

_retriever = RagRetriever()


class IngestTextRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    text: str = Field(..., min_length=1)
    strategy: Optional[str] = Field(default="auto")  # auto|fixed|sentence|recursive|markdown
    tags: Optional[List[str]] = None
    chunk_size: Optional[int] = None
    chunk_overlap: Optional[int] = None


class IngestResponse(BaseModel):
    success: bool
    doc_id: Optional[str] = None
    filename: Optional[str] = None
    strategy: str = ""
    chunk_count: int = 0
    total_chars: int = 0
    chunk_ms: float = 0.0
    upsert_ms: float = 0.0
    namespace: str = ""
    failed_chunks: int = 0
    error: Optional[str] = None


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=2)
    top_k: Optional[int] = Field(default=None, ge=1, le=25)
    min_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    tags: Optional[List[str]] = None


class QueryResponse(BaseModel):
    success: bool
    available: bool
    context_text: str = ""
    chunks: List[Dict[str, Any]] = []
    citations: List[Dict[str, Any]] = []
    retrieval_ms: float = 0.0
    namespace: str = ""
    error: Optional[str] = None


def _require_org(x_org_id: Optional[str]) -> str:
    org_id = (x_org_id or "").strip()
    if not org_id:
        raise HTTPException(status_code=400, detail="X-Org-Id header is required for RAG operations")
    return org_id


@router.post("/ingest", response_model=IngestResponse)
async def ingest_text(request: IngestTextRequest, x_org_id: Optional[str] = Header(default=None)):
    """Ingest raw text into the knowledge base (chunked + vectorized)."""
    org_id = _require_org(x_org_id)
    if (request.strategy or "auto") not in ("auto", "fixed", "sentence", "recursive", "markdown"):
        raise HTTPException(status_code=400, detail=f"Unknown strategy '{request.strategy}'")
    try:
        report = await rag_ingestor.ingest_text(
            text=request.text,
            org_id=org_id,
            title=request.title,
            strategy=request.strategy,
            tags=request.tags,
        )
        return IngestResponse(
            success=True,
            doc_id=report.doc_id,
            filename=report.filename,
            strategy=report.strategy,
            chunk_count=report.chunk_count,
            total_chars=report.total_chars,
            chunk_ms=report.chunk_ms,
            upsert_ms=report.upsert_ms,
            namespace=report.namespace,
            failed_chunks=report.failed_chunks,
        )
    except Exception as exc:
        logger.error("rag_api_ingest_error", error=str(exc), title=request.title)
        return IngestResponse(success=False, error=str(exc), strategy=request.strategy or "auto")


@router.post("/ingest/file", response_model=IngestResponse)
async def ingest_file(file: UploadFile, x_org_id: Optional[str] = Header(default=None)):
    """Ingest an uploaded document (.txt/.md/.html/.json/.pdf)."""
    org_id = _require_org(x_org_id)
    filename = file.filename or "upload.bin"
    try:
        content = await file.read()
        report = await rag_ingestor.ingest(
            content=content,
            filename=filename,
            org_id=org_id,
            strategy="auto",
        )
        return IngestResponse(
            success=True,
            doc_id=report.doc_id,
            filename=report.filename,
            strategy=report.strategy,
            chunk_count=report.chunk_count,
            total_chars=report.total_chars,
            chunk_ms=report.chunk_ms,
            upsert_ms=report.upsert_ms,
            namespace=report.namespace,
            failed_chunks=report.failed_chunks,
        )
    except UnsupportedFormatError as exc:
        raise HTTPException(status_code=415, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        logger.error("rag_api_ingest_file_error", error=str(exc), file=filename)
        return IngestResponse(success=False, error=str(exc), strategy="auto")


@router.post("/query", response_model=QueryResponse)
async def query_knowledge_base(request: QueryRequest, x_org_id: Optional[str] = Header(default=None)):
    """Semantic retrieval over the org's knowledge base."""
    org_id = _require_org(x_org_id)
    try:
        result = await _retriever.retrieve(
            query=request.query,
            org_id=org_id,
            top_k=request.top_k,
            min_score=request.min_score,
            filter_extra={"tags": request.tags} if request.tags else None,
        )
        return QueryResponse(
            success=True,
            available=bool(result.context_text),
            context_text=result.context_text,
            chunks=[
                {
                    "chunk_id": c.chunk_id,
                    "score": round(c.score, 4),
                    "text": c.text,
                    "metadata": c.metadata,
                }
                for c in result.chunks
            ],
            citations=[
                {
                    k: c.metadata.get(k)
                    for k in ("doc_id", "title", "heading_path", "page", "source_line")
                    if c.metadata.get(k)
                }
                for c in result.chunks
            ],
            retrieval_ms=result.retrieval_ms,
            namespace=settings.RAG_NAMESPACE,
            error=result.error,
        )
    except Exception as exc:
        logger.error("rag_api_query_error", error=str(exc), query=request.query[:80])
        return QueryResponse(success=False, available=False, error=str(exc))


@router.get("/status")
async def rag_status():
    """Pipeline health: configured strategy/limits and backing index."""
    return {
        "success": True,
        "namespace": settings.RAG_NAMESPACE,
        "chunking": {
            "strategy": settings.RAG_CHUNK_STRATEGY,
            "chunk_size_chars": settings.RAG_CHUNK_SIZE_CHARS,
            "overlap_chars": settings.RAG_CHUNK_OVERLAP_CHARS,
        },
        "retrieval": {
            "top_k": settings.RAG_TOP_K,
            "min_score": settings.RAG_MIN_SCORE,
        },
        "pinecone_configured": bool(settings.PINECONE_API_KEY),
    }
