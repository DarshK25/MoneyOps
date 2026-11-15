"""
Org-scoping + mutation-exclusion regression tests for the semantic cache.

Run:  python -m pytest tests/test_semantic_cache_org_scope.py -v
"""
import asyncio
import sys
import time
from unittest.mock import MagicMock

import pytest

from app.cache.semantic_cache import SemanticCache, is_mutation_query
from app.utils.tracing import get_org_id, set_org_id

# The package app.cache re-exports the singleton instance under the same
# name as this module, so resolve the real module object explicitly.
sc_module = sys.modules["app.cache.semantic_cache"]


@pytest.fixture(autouse=True)
def clean_org_context():
    """Every test starts and ends with no org context."""
    set_org_id(None)
    yield
    set_org_id(None)


@pytest.fixture
def cache():
    """Memory-only SemanticCache (Redis/Pinecone disabled, low threshold)."""
    cache = SemanticCache(threshold=0.3, ttl=3600)
    cache._pinecone_available = False
    cache._memory_store = {}
    # Force memory-only tiers regardless of local env/.env keys
    original_redis = sc_module.REDIS_AVAILABLE
    original_fuzz = sc_module.RAPIDFUZZ_AVAILABLE
    sc_module.REDIS_AVAILABLE = False
    sc_module.RAPIDFUZZ_AVAILABLE = True
    yield cache
    sc_module.REDIS_AVAILABLE = original_redis
    sc_module.RAPIDFUZZ_AVAILABLE = original_fuzz


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Org isolation
# ---------------------------------------------------------------------------

def test_exact_hits_never_cross_orgs(cache):
    async def scenario():
        await cache.set("what is my revenue this month", "Revenue is 1.2L",
                        org_id="org-a")
        hit_a = await cache.get("what is my revenue this month", org_id="org-a")
        hit_b = await cache.get("what is my revenue this month", org_id="org-b")
        return hit_a, hit_b

    hit_a, hit_b = run(scenario())
    assert hit_a is not None and hit_a.response == "Revenue is 1.2L"
    assert hit_b is None


def test_fuzzy_hits_never_cross_orgs(cache):
    async def scenario():
        await cache.set("what is my revenue this month", "Revenue is 1.2L",
                        org_id="org-a")
        miss = await cache.get("how much revenue did I make this month",
                               org_id="org-b")
        hit = await cache.get("how much revenue did I make this month",
                              org_id="org-a")
        return miss, hit

    miss, hit = run(scenario())
    assert miss is None
    assert hit is not None and hit.response == "Revenue is 1.2L"


def test_unscoped_and_org_scoped_entries_are_isolated(cache):
    async def scenario():
        await cache.set("show pending invoices", "You have 3 pending",
                        org_id=None)
        from_org = await cache.get("show pending invoices", org_id="org-a")
        unscoped_hit = await cache.get("show pending invoices", org_id=None)
        return from_org, unscoped_hit

    from_org, unscoped_hit = run(scenario())
    assert from_org is None
    assert unscoped_hit is not None


def test_contextvar_org_used_when_param_omitted(cache):
    async def scenario():
        set_org_id("ctx-org")
        await cache.set("cash flow summary", "Positive", org_id=None)
        cross = await cache.get("cash flow summary", org_id="other-org")
        same = await cache.get("cash flow summary")
        return cross, same

    cross, same = run(scenario())
    assert cross is None
    assert same is not None and same.response == "Positive"
    assert same.org_id == "ctx-org"


# ---------------------------------------------------------------------------
# Mutation exclusion
# ---------------------------------------------------------------------------

def test_mutation_responses_never_stored(cache):
    async def scenario():
        stored = await cache.set("create invoice for Acme for 5000",
                                 "Created invoice INV-42", org_id="org-a")
        hit = await cache.get("create invoice for Acme for 5000", org_id="org-a")
        return stored, hit

    stored, hit = run(scenario())
    assert stored is False
    assert hit is None
    assert cache.stats()["mutation_blocked"] >= 1


def test_mutation_queries_never_served_from_cache(cache):
    """Even if a mutation-shaped entry somehow exists, get() must not serve it."""
    async def scenario():
        entry = sc_module.CacheEntry(
            query="create invoice for Acme for 5000",
            response="Created invoice INV-42",
            org_id="org-a",
        )
        cache._memory_store[cache._cache_key("org-a", cache._query_hash("create invoice for Acme for 5000"))] = entry
        hit = await cache.get("create invoice for Acme for 5000", org_id="org-a")
        return hit

    assert run(scenario()) is None


def test_mutation_detection_patterns():
    assert is_mutation_query("create invoice for Acme")
    assert is_mutation_query("Delete the transaction txn-9")
    assert is_mutation_query("mark invoice INV-1 as paid")
    assert is_mutation_query("send a reminder to Acme")
    assert is_mutation_query("add a new client called Globex")
    assert is_mutation_query("update the budget to 50000")
    assert is_mutation_query("generate invoice for March")
    # Reads stay cacheable
    assert not is_mutation_query("show my paid invoices")
    assert not is_mutation_query("what is my revenue this month")
    assert not is_mutation_query("how many clients do I have")


# ---------------------------------------------------------------------------
# Pinecone tier: server-side filter + post-filter
# ---------------------------------------------------------------------------

def _pinecone_raw(hits):
    raw = MagicMock()
    raw.result = MagicMock()
    raw.result.hits = hits
    return raw


def test_pinecone_search_filters_by_org(cache):
    async def scenario():
        cache._pinecone_available = True
        cache._index = MagicMock()
        cache._index.search.return_value = _pinecone_raw([])
        await cache.get("revenue summary", org_id="org-a")
        _, kwargs = cache._index.search.call_args
        return kwargs.get("filter")

    assert run(scenario()) == {"org_id": "org-a"}


def test_pinecone_hit_with_wrong_org_is_rejected(cache):
    async def scenario():
        cache._pinecone_available = True
        cache._index = MagicMock()
        hit = MagicMock()
        hit.score = 0.97
        hit.id = "cache-x"
        hit.fields = {
            "query": "revenue summary",
            "response": "Org B's private revenue!",
            "org_id": "org-b",
            "tokens_used": "10",
            "latency_ms": "5",
            "timestamp": str(time.time()),
        }
        cache._index.search.return_value = _pinecone_raw([hit])
        return await cache.get("revenue summary", org_id="org-a")

    assert run(scenario()) is None


def test_pinecone_hit_with_matching_org_is_served(cache):
    async def scenario():
        cache._pinecone_available = True
        cache._index = MagicMock()
        hit = MagicMock()
        hit.score = 0.97
        hit.id = "cache-x"
        hit.fields = {
            "query": "revenue summary",
            "response": "Org A revenue is 4.5L",
            "org_id": "org-a",
            "tokens_used": "10",
            "latency_ms": "5",
            "timestamp": str(time.time()),
        }
        cache._index.search.return_value = _pinecone_raw([hit])
        return await cache.get("revenue summary", org_id="org-a")

    entry = run(scenario())
    assert entry is not None
    assert entry.response == "Org A revenue is 4.5L"


def test_pinecone_hit_with_org_metadata_rejected_for_unscoped_lookup(cache):
    """Unscoped lookups must not serve entries belonging to any org."""
    async def scenario():
        cache._pinecone_available = True
        cache._index = MagicMock()
        hit = MagicMock()
        hit.score = 0.97
        hit.id = "cache-x"
        hit.fields = {
            "query": "revenue summary",
            "response": "Some org's private data",
            "org_id": "org-b",
            "timestamp": str(time.time()),
        }
        cache._index.search.return_value = _pinecone_raw([hit])
        return await cache.get("revenue summary")

    assert run(scenario()) is None
