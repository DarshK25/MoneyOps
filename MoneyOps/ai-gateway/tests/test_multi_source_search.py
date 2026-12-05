"""Multi-source search: caching, provider fallback and result shape."""
import pytest

from app.tools.multi_source_search import MultiSourceSearch

RESULTS = [
    {
        "title": "India SME market outlook",
        "snippet": "SME lending is expected to grow in 2026.",
        "url": "https://example.com/a",
        "source": "test",
    },
    {
        "title": "MSME trends",
        "snippet": "Digital adoption is rising among Indian MSMEs.",
        "url": "https://example.com/b",
        "source": "test",
    },
]


@pytest.mark.asyncio
async def test_search_uses_fallback_provider_and_shape(monkeypatch):
    search = MultiSourceSearch()

    async def no_tavily(query, limit):
        return [], "tavily: not configured"

    async def fake_ddg(query, limit):
        return [dict(r) for r in RESULTS], None

    monkeypatch.setattr(search, "_search_tavily", no_tavily)
    monkeypatch.setattr(search, "_search_duckduckgo", fake_ddg)

    result = await search.search("india sme outlook", max_results_per_source=1)

    assert result["provider"] == "duckduckgo"
    assert len(result["results"]) == 1
    assert result["sources"] == ["https://example.com/a"]
    assert "Web context" in result["synthesized_answer"]
    assert "error" not in result


@pytest.mark.asyncio
async def test_search_caches_repeated_queries(monkeypatch):
    search = MultiSourceSearch()
    calls = {"ddg": 0}

    async def no_tavily(query, limit):
        return [], None

    async def fake_ddg(query, limit):
        calls["ddg"] += 1
        return [dict(r) for r in RESULTS], None

    monkeypatch.setattr(search, "_search_tavily", no_tavily)
    monkeypatch.setattr(search, "_search_duckduckgo", fake_ddg)

    first = await search.search("cache me", max_results=2)
    second = await search.search("  CACHE   me ", max_results=2)

    assert calls["ddg"] == 1
    assert first.get("cached") is None
    assert second["cached"] is True
    assert second["results"] == first["results"]


@pytest.mark.asyncio
async def test_search_degrades_gracefully_when_all_providers_fail(monkeypatch):
    search = MultiSourceSearch()

    async def fail_tavily(query, limit):
        return [], "tavily: boom"

    async def fail_ddg(query, limit):
        return [], "duckduckgo: boom"

    monkeypatch.setattr(search, "_search_tavily", fail_tavily)
    monkeypatch.setattr(search, "_search_duckduckgo", fail_ddg)

    result = await search.search("anything")

    assert result["results"] == []
    assert result["synthesized_answer"] == ""
    assert "tavily: boom" in result["error"]
    assert "duckduckgo: boom" in result["error"]


@pytest.mark.asyncio
async def test_empty_query_is_rejected_without_calling_providers(monkeypatch):
    search = MultiSourceSearch()
    called = {"count": 0}

    async def spy(query, limit):
        called["count"] += 1
        return [], None

    monkeypatch.setattr(search, "_search_tavily", spy)
    monkeypatch.setattr(search, "_search_duckduckgo", spy)

    result = await search.search("   ")

    assert result["error"] == "empty_query"
    assert called["count"] == 0
