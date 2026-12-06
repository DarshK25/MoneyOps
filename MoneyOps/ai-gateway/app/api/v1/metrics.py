"""
Prometheus Metrics Endpoint for AI Gateway
"""
from fastapi import APIRouter, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    Counter,
    Histogram,
    Gauge,
    generate_latest,
)

router = APIRouter()

# Custom Metrics
# Request metrics
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "endpoint"],
)

# AI/LLM Metrics
llm_invocation_total = Counter(
    "llm_invocation_total",
    "Total LLM invocations",
    ["provider", "model"],
)

llm_invocation_errors_total = Counter(
    "llm_invocation_errors_total",
    "Total LLM invocation errors",
    ["provider", "error_type"],
)

llm_invocation_duration_seconds = Histogram(
    "llm_invocation_duration_seconds",
    "LLM invocation latency",
    ["provider", "model"],
)

llm_calls_in_flight = Gauge(
    "llm_calls_in_flight",
    "LLM calls currently executing inside the bulkhead",
)

llm_bulkhead_queue_depth = Gauge(
    "llm_bulkhead_queue_depth",
    "LLM calls waiting for a bulkhead slot",
)

# RAG Metrics
rag_query_total = Counter(
    "rag_query_total",
    "Total RAG queries",
    ["query_type"],
)

rag_retrieval_latency_seconds = Histogram(
    "rag_retrieval_latency_seconds",
    "RAG retrieval latency",
    ["index_type"],
)

embedding_operations_total = Counter(
    "embedding_operations_total",
    "Total embedding operations",
    ["operation"],
)

rag_retrieval_outcomes_total = Counter(
    "rag_retrieval_outcomes_total",
    "RAG retrieval outcomes",
    ["outcome"],
)

rag_retrieval_candidates = Histogram(
    "rag_retrieval_candidates",
    "RAG candidate and kept chunk counts",
    ["stage"],
    buckets=[0, 1, 2, 3, 5, 8, 13, 21],
)

rag_top_score = Gauge(
    "rag_top_score",
    "Top RAG retrieval score",
    ["stage"],
)

rag_rerank_score_delta = Histogram(
    "rag_rerank_score_delta",
    "Change in top score after lexical/MMR reranking",
    buckets=[-0.5, -0.25, -0.1, 0, 0.1, 0.25, 0.5, 1.0],
)

# Agent Metrics
agent_execution_total = Counter(
    "agent_execution_total",
    "Total agent executions",
    ["agent_type", "status"],
)

agent_execution_duration_seconds = Histogram(
    "agent_execution_duration_seconds",
    "Agent execution time",
    ["agent_type"],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0],
)

# Cache Metrics
redis_cache_hits_total = Counter(
    "redis_cache_hits_total",
    "Total cache hits",
    ["cache_type", "service"],
)

redis_cache_misses_total = Counter(
    "redis_cache_misses_total",
    "Total cache misses",
    ["cache_type", "service"],
)

semantic_cache_hit_rate = Gauge(
    "semantic_cache_hit_rate",
    "Semantic cache hit rate (0-100)",
)

semantic_cache_lookups_total = Counter(
    "semantic_cache_lookups_total",
    "Semantic cache lookups by outcome",
    ["outcome"],
)

semantic_cache_writes_total = Counter(
    "semantic_cache_writes_total",
    "Semantic cache writes",
)


@router.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint"""
    return Response(content=generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
