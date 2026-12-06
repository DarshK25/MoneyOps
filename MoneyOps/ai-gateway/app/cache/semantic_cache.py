import hashlib
import json
import re
import time
import uuid
from typing import Optional, Dict, Any
from dataclasses import dataclass, field

from app.config import settings
from app.utils.logger import get_logger
from app.utils.tracing import get_org_id

logger = get_logger(__name__)

# Tier 1: Pinecone vector search
try:
    from pinecone import Pinecone as PineconeClient
    PINECONE_AVAILABLE = bool(settings.PINECONE_API_KEY)
except ImportError:
    PINECONE_AVAILABLE = False

# Tier 2: Redis exact-match
try:
    from app.integrations.redis_client import cache_get, cache_set, get_redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

# Tier 3: RapidFuzz fallback
try:
    from rapidfuzz import fuzz
    RAPIDFUZZ_AVAILABLE = True
except ImportError:
    RAPIDFUZZ_AVAILABLE = False

# ---------------------------------------------------------------------------
# Mutation guard
#
# Responses to state-changing requests must never be cached: serving a cached
# "created invoice INV-42" for a repeated command would silently skip the
# second mutation. Applied on BOTH get() and set() so a mutation can neither
# poison the cache nor be served from it, regardless of the caller.
# Conservative on purpose: a few read phrasings ("how do I add a client?")
# lose caching, but no write ever gets a cached answer.
# ---------------------------------------------------------------------------
_MUTATION_RE = re.compile(
    # Unambiguous mutation verbs: always a write
    r"\b(create|delete|remove|cancel|update|modify|edit|import|upload|approve|"
    r"reject|send|remind)\b"
    # "generate" and "schedule" are also read-only nouns/verbs in phrases like
    # "revenue we generate" or "repayment schedule", so require an object.
    r"|\bgenerate\s+(?:a\s+|an\s+|the\s+|new\s+)*"
    r"(?:invoice|bill|report|statement|quote|credit|payment)\b"
    r"|\bschedule\s+(?:a\s+|an\s+|the\s+|this\s+|next\s+)*"
    r"(?:payment|transfer|invoice|reminder|report)\b"
    # Ambiguous verbs ("add", "make", "record", "log", "issue") only count as
    # mutations when followed by a changeable object - "how much did I make
    # this month" or "show my activity log" stay cacheable.
    r"|\b(?:add|make|record|log|issue)\s+(?:a\s+|an\s+|the\s+|new\s+|another\s+|more\s+)*"
    r"(?:payment|invoice|bill|purchase|transfer|deposit|entry|transaction|"
    r"expense|client|customer|vendor|product|item|category|budget|user|member|"
    r"invite|note)\b"
    r"|\bissue\s+(?:a\s+|an\s+|the\s+)?(?:credit\s+note|refund|receipt|statement)\b"
    r"|\bmark\b.*\b(?:as\s+)?(?:paid|unpaid|disputed|void|sent|approved)\b"
    r"|\bemail\b.*\b(?:invoice|bill|statement|reminder|receipt)\b"
    r"|\bchange\b.*\b(?:due\s+date|amount|status|rate|address|owner|budget)\b"
    r"|\bmove\s+(?:\$?\d|[$])"
    # Verbs that are nouns in read-only phrasing ("show me refunds",
    # "transfer history") only count when an amount/object follows.
    r"|\brefund\b\s+(?:of\s+)?(?:\$?\d|[$])"
    r"|\bvoid\b\s+(?:the\s+|a\s+|an\s+)?(?:duplicate\s+|draft\s+|pending\s+)?"
    r"(?:invoice|bill|payment|transaction)\b"
    r"|\btransfer\b\s+(?:of\s+)?(?:\$?\d|[$])"
    r"|\btransfer\b.*\b(?:from|into|to)\b.*\b(?:account|savings|checking|reserve)\b"
    r"|\barchive\b.*\b(?:invoices?|records?|entries?|transactions?)\b"
    r"|\bclose\b.*\b(?:period|month|quarter|year|books)\b"
    r"|\breconcile\b"
    r"|\bapply\b.*\b(?:fee|discount|credit|penalty)\b"
    r"|\b(?:increase|decrease|raise|lower)\b.*\b(?:budget|rate|limit|price)\b"
    r"|\b(?:reimburse|withdraw)\b",
    re.IGNORECASE,
)


def is_mutation_query(query: str) -> bool:
    """True if the query looks like a state-changing request (never cacheable)."""
    if not query:
        return False
    return bool(_MUTATION_RE.search(query))


@dataclass
class CacheEntry:
    query: str
    response: str
    provider: str = ""
    tokens_used: int = 0
    latency_ms: float = 0.0
    timestamp: float = field(default_factory=time.time)
    hit_count: int = 1
    org_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "query": self.query,
            "response": self.response,
            "provider": self.provider,
            "tokens_used": self.tokens_used,
            "latency_ms": self.latency_ms,
            "timestamp": self.timestamp,
            "hit_count": self.hit_count,
            "org_id": self.org_id,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CacheEntry":
        return cls(
            query=d.get("query", ""),
            response=d.get("response", ""),
            provider=d.get("provider", ""),
            tokens_used=d.get("tokens_used", 0),
            latency_ms=d.get("latency_ms", 0.0),
            timestamp=d.get("timestamp", time.time()),
            hit_count=d.get("hit_count", 1),
            org_id=d.get("org_id", ""),
        )


class SemanticCache:
    CACHE_NAMESPACE = "semantic-cache"
    SHARED_SCOPE = "_shared"  # scope for callers with no org context
    DEFAULT_THRESHOLD = 0.55
    DEFAULT_FUZZY_THRESHOLD = 0.85
    DEFAULT_TTL = 3600
    MAX_MEMORY_ENTRIES = 2000

    def __init__(self, threshold: Optional[float] = None, ttl: Optional[int] = None):
        self.threshold = threshold if threshold is not None else \
            getattr(settings, "CACHE_SEMANTIC_THRESHOLD", self.DEFAULT_THRESHOLD)
        self.ttl = ttl if ttl is not None else \
            getattr(settings, "CACHE_SEMANTIC_TTL", self.DEFAULT_TTL)
        self.enabled = getattr(settings, "CACHE_SEMANTIC_ENABLED", True)

        self._pinecone = None
        self._pinecone_available = False
        self._init_pinecone()

        self._memory_store: Dict[str, CacheEntry] = {}
        self._stats = {
            "hits": 0, "misses": 0,
            "exact_hits": 0, "semantic_hits": 0, "fuzzy_hits": 0,
            "mutation_blocked": 0,
            "total_latency_saved_ms": 0.0,
            "total_tokens_saved": 0,
        }

    def _record_lookup_metric(self, outcome: str) -> None:
        try:
            from app.api.v1 import metrics as metrics_module
            metrics_module.semantic_cache_lookups_total.labels(outcome=outcome).inc()
            if outcome == "miss":
                metrics_module.redis_cache_misses_total.labels(
                    cache_type="semantic", service="ai-gateway"
                ).inc()
            elif outcome not in ("blocked", "disabled"):
                metrics_module.redis_cache_hits_total.labels(
                    cache_type="semantic", service="ai-gateway"
                ).inc()
            total = self._stats["hits"] + self._stats["misses"]
            if total:
                rate = (self._stats["hits"] / total) * 100.0
                metrics_module.semantic_cache_hit_rate.set(rate)
        except Exception:
            logger.debug("semantic_cache_metrics_error", exc_info=True)

    def _init_pinecone(self):
        if not PINECONE_AVAILABLE:
            return
        try:
            pc = PineconeClient(api_key=settings.PINECONE_API_KEY)
            self._index = pc.Index(settings.PINECONE_INDEX_NAME, host=settings.PINECONE_HOST) if settings.PINECONE_HOST else pc.Index(settings.PINECONE_INDEX_NAME)
            self._pinecone_available = True
            logger.info("semantic_cache_pinecone_ready", index=settings.PINECONE_INDEX_NAME)
        except Exception as e:
            logger.info("semantic_cache_pinecone_unavailable", error=str(e))

    @staticmethod
    def _normalize(query: str) -> str:
        return " ".join(query.lower().split())

    @staticmethod
    def _query_hash(query: str) -> str:
        return hashlib.sha256(SemanticCache._normalize(query).encode()).hexdigest()[:16]

    @staticmethod
    def _cache_key(org_id: Optional[str], query_hash: str) -> str:
        """Org-scoped cache key: org A can never read org B's entries."""
        scope = (org_id or "").strip() or SemanticCache.SHARED_SCOPE
        return f"semantic_cache:{scope}:{query_hash}"

    async def get(self, query: str, org_id: Optional[str] = None) -> Optional[CacheEntry]:
        if not self.enabled:
            return None
        if not query or not query.strip():
            return None

        if is_mutation_query(query):
            self._stats["mutation_blocked"] += 1
            self._record_lookup_metric("blocked")
            logger.info("cache_mutation_query_skipped", query=self._normalize(query)[:60])
            return None

        org = (org_id or get_org_id() or "").strip() or None
        normalized = self._normalize(query)
        qhash = self._query_hash(query)
        cache_key = self._cache_key(org, qhash)

        # Tier 1: Redis exact-match (O(1), fastest path)
        entry = await self._try_redis_get(cache_key)
        if entry:
            if not self._entry_in_scope(entry, org):
                return None
            self._stats["hits"] += 1
            self._stats["exact_hits"] += 1
            self._stats["total_latency_saved_ms"] += entry.latency_ms
            self._stats["total_tokens_saved"] += entry.tokens_used
            self._record_lookup_metric("exact_redis")
            logger.info("cache_hit_exact", query=normalized[:60], saved_ms=round(entry.latency_ms, 1))
            return entry

        # Tier 2: In-memory exact match (ultra-fast)
        entry = self._memory_store.get(cache_key)
        if entry and (time.time() - entry.timestamp) < self.ttl:
            if not self._entry_in_scope(entry, org):
                return None
            self._stats["hits"] += 1
            self._stats["exact_hits"] += 1
            self._stats["total_latency_saved_ms"] += entry.latency_ms
            self._stats["total_tokens_saved"] += entry.tokens_used
            self._record_lookup_metric("exact_memory")
            logger.info("cache_hit_memory_exact", query=normalized[:60])
            return entry

        # Tier 3: Pinecone semantic search (best similarity)
        entry = await self._try_pinecone_get(query, normalized, org)
        if entry:
            self._stats["hits"] += 1
            self._stats["semantic_hits"] += 1
            self._stats["total_latency_saved_ms"] += entry.latency_ms
            self._stats["total_tokens_saved"] += entry.tokens_used
            self._record_lookup_metric("semantic")
            return entry

        # Tier 4: In-memory fuzzy match (fallback)
        entry = self._try_fuzzy_get(normalized, org)
        if entry:
            self._stats["hits"] += 1
            self._stats["fuzzy_hits"] += 1
            self._stats["total_latency_saved_ms"] += entry.latency_ms
            self._stats["total_tokens_saved"] += entry.tokens_used
            self._record_lookup_metric("fuzzy")
            return entry

        self._stats["misses"] += 1
        self._record_lookup_metric("miss")
        return None

    @staticmethod
    def _entry_in_scope(entry: CacheEntry, org: Optional[str]) -> bool:
        """Belt-and-braces scope check for entries fetched by key."""
        entry_org = (entry.org_id or "").strip() or None
        return entry_org == (org or None)

    async def _try_redis_get(self, cache_key: str) -> Optional[CacheEntry]:
        if not REDIS_AVAILABLE:
            return None
        try:
            cached = await cache_get(cache_key)
            if cached:
                data = json.loads(cached)
                return CacheEntry.from_dict(data)
        except Exception as e:
            logger.debug("cache_redis_get_failed", error=str(e))
        return None

    async def _try_pinecone_get(self, query: str, normalized: str,
                                org: Optional[str]) -> Optional[CacheEntry]:
        if not self._pinecone_available:
            return None
        try:
            # Tenant isolation: server-side metadata filter when org is known;
            # when org is unknown, only entries with no org can be served.
            vector_filter = {"org_id": org} if org else None
            raw = self._index.search(
                namespace=self.CACHE_NAMESPACE,
                inputs={"text": query},
                top_k=5,
                filter=vector_filter,
            )
            hits = []
            if hasattr(raw, 'result') and hasattr(raw.result, 'hits'):
                for hit in raw.result.hits:
                    score = hit.score if hasattr(hit, 'score') else 0
                    if score >= self.threshold:
                        fields = hit.fields if hasattr(hit, 'fields') else {}
                        hit_org = (fields.get("org_id") or "").strip()
                        if org and hit_org != org:
                            continue
                        if not org and hit_org:
                            continue
                        hits.append(dict(score=score, id=hit.id if hasattr(hit, 'id') else ""))
                        for key in ("query", "response", "provider", "tokens_used", "latency_ms", "timestamp"):
                            hits[-1][key] = fields.get(key, "")

            if hits:
                best = max(hits, key=lambda h: h["score"])
                entry = CacheEntry(
                    query=best["query"], response=best["response"],
                    provider=best.get("provider", ""),
                    tokens_used=int(best.get("tokens_used", 0) or 0),
                    latency_ms=float(best.get("latency_ms", 0) or 0),
                    timestamp=float(best.get("timestamp", 0) or time.time()),
                    org_id=org or "",
                )
                await self._warm_redis(self._query_hash(query), entry, org)
                logger.info("cache_hit_semantic", query=normalized[:60],
                            score=round(best["score"], 3), matched=best["query"][:60])
                return entry
        except Exception as e:
            logger.debug("cache_pinecone_search_failed", error=str(e))
        return None

    def _try_fuzzy_get(self, normalized: str, org: Optional[str]) -> Optional[CacheEntry]:
        if not RAPIDFUZZ_AVAILABLE:
            return None
        best_score = 0.0
        best_entry = None
        now = time.time()
        threshold = max(self.threshold, self.DEFAULT_FUZZY_THRESHOLD)
        for key, entry in self._memory_store.items():
            if (now - entry.timestamp) >= self.ttl:
                continue
            if not self._entry_in_scope(entry, org):
                continue
            ratio = fuzz.token_sort_ratio(normalized, self._normalize(entry.query)) / 100.0
            if ratio > best_score and ratio >= threshold:
                best_score = ratio
                best_entry = entry

        if best_entry:
            logger.info("cache_hit_fuzzy", query=normalized[:60], score=round(best_score, 3))
            return best_entry
        return None

    async def set(self, query: str, response: str, provider: str = "",
                  tokens_used: int = 0, latency_ms: float = 0.0,
                  metadata: Optional[Dict] = None,
                  org_id: Optional[str] = None) -> bool:
        if not self.enabled or not query or not response:
            return False

        if is_mutation_query(query):
            self._stats["mutation_blocked"] += 1
            logger.info("cache_mutation_response_not_stored", query=self._normalize(query)[:60])
            return False

        org = (org_id or get_org_id() or "").strip() or None
        normalized = self._normalize(query)
        qhash = self._query_hash(query)
        cache_key = self._cache_key(org, qhash)
        entry = CacheEntry(
            query=normalized, response=response,
            provider=provider, tokens_used=tokens_used,
            latency_ms=latency_ms, org_id=org or "",
        )

        success = False

        # Pinecone store (async, fire-and-forget)
        if self._pinecone_available:
            try:
                self._index.upsert_records(
                    namespace=self.CACHE_NAMESPACE,
                    records=[{
                        "id": f"cache-{org or self.SHARED_SCOPE}-{qhash}-{uuid.uuid4().hex[:6]}",
                        "text": normalized,
                        "query": normalized,
                        "response": response,
                        "provider": provider,
                        "tokens_used": str(tokens_used),
                        "latency_ms": str(round(latency_ms, 2)),
                        "timestamp": str(time.time()),
                        "org_id": org or "",
                    }]
                )
                success = True
            except Exception as e:
                logger.debug("cache_pinecone_set_failed", error=str(e))

        # Redis store
        if REDIS_AVAILABLE:
            try:
                await cache_set(cache_key, json.dumps(entry.to_dict()), ttl_seconds=self.ttl)
                success = True
            except Exception as e:
                logger.debug("cache_redis_set_failed", error=str(e))

        # Memory store
        self._memory_store[cache_key] = entry
        if len(self._memory_store) > self.MAX_MEMORY_ENTRIES:
            self._trim_memory()

        try:
            from app.api.v1 import metrics as metrics_module
            metrics_module.semantic_cache_writes_total.inc()
        except Exception:
            logger.debug("semantic_cache_metrics_error", exc_info=True)

        if success:
            logger.info("cache_stored", query=normalized[:60], provider=provider,
                        org=org or self.SHARED_SCOPE)
        return success

    async def _warm_redis(self, qhash: str, entry: CacheEntry, org: Optional[str] = None):
        if not REDIS_AVAILABLE:
            return
        try:
            await cache_set(self._cache_key(org, qhash), json.dumps(entry.to_dict()), ttl_seconds=self.ttl)
        except Exception:
            pass

    def _trim_memory(self):
        sorted_keys = sorted(self._memory_store.keys(),
                             key=lambda k: self._memory_store[k].timestamp)
        excess = len(self._memory_store) - int(self.MAX_MEMORY_ENTRIES * 0.8)
        for key in sorted_keys[:excess]:
            del self._memory_store[key]

    async def clear(self) -> int:
        count = len(self._memory_store)
        self._memory_store.clear()

        # Tier 2: Redis. Without this, benchmark runs and "clear cache"
        # requests keep hitting entries from earlier runs.
        if REDIS_AVAILABLE:
            try:
                r = await get_redis()
                if r is not None:
                    keys = [key async for key in r.scan_iter(match="semantic_cache:*")]
                    if keys:
                        await r.delete(*keys)
            except Exception as e:
                logger.warning("cache_clear_redis_failed", error=str(e))

        # Tier 3: Pinecone namespace.
        if self._pinecone_available and getattr(self, "_index", None) is not None:
            try:
                self._index.delete(delete_all=True, namespace=self.CACHE_NAMESPACE)
            except Exception as e:
                logger.warning("cache_clear_pinecone_failed", error=str(e))

        self._stats = {"hits": 0, "misses": 0, "exact_hits": 0,
                       "semantic_hits": 0, "fuzzy_hits": 0,
                       "mutation_blocked": 0,
                       "total_latency_saved_ms": 0.0, "total_tokens_saved": 0}
        logger.info("cache_cleared", entries=count)
        return count

    def stats(self) -> Dict[str, Any]:
        total = self._stats["hits"] + self._stats["misses"]
        hit_rate = (self._stats["hits"] / total * 100) if total > 0 else 0.0
        return {
            "hits": self._stats["hits"],
            "misses": self._stats["misses"],
            "hit_rate_percent": round(hit_rate, 2),
            "exact_hits": self._stats["exact_hits"],
            "semantic_hits": self._stats["semantic_hits"],
            "fuzzy_hits": self._stats["fuzzy_hits"],
            "mutation_blocked": self._stats["mutation_blocked"],
            "total_requests": total,
            "total_latency_saved_ms": round(self._stats["total_latency_saved_ms"], 1),
            "total_tokens_saved": self._stats["total_tokens_saved"],
            "memory_entries": len(self._memory_store),
            "backends": {
                "pinecone": self._pinecone_available,
                "redis": REDIS_AVAILABLE,
                "rapidfuzz": RAPIDFUZZ_AVAILABLE,
            },
            "config": {
                "enabled": self.enabled,
                "threshold": self.threshold,
                "fuzzy_threshold": max(self.threshold, self.DEFAULT_FUZZY_THRESHOLD),
                "ttl_seconds": self.ttl,
                "org_scoped": True,
            },
        }

    async def clear_stats(self):
        self._stats = {"hits": 0, "misses": 0, "exact_hits": 0,
                       "semantic_hits": 0, "fuzzy_hits": 0,
                       "mutation_blocked": 0,
                       "total_latency_saved_ms": 0.0, "total_tokens_saved": 0}


semantic_cache = SemanticCache()
