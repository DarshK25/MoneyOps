"""
Multi-source web search used by market intelligence tools.

Providers are tried in order:
1. Tavily (best quality, requires ``TAVILY_API_KEY``).
2. DuckDuckGo HTML endpoint (keyless fallback).

Results are cached for an hour, and every failure degrades gracefully to an
empty result set with an explicit ``error`` field instead of silently inventing
market data.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import re
import time
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from app.utils.logger import get_logger

logger = get_logger(__name__)

_CACHE_TTL_SECONDS = 3600
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)


class _DuckDuckGoParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: List[Dict[str, str]] = []
        self._current: Optional[Dict[str, str]] = None
        self._capture: Optional[str] = None

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        classes = attrs_dict.get("class", "") or ""
        if tag == "a" and "result__a" in classes:
            self._current = {
                "title": "",
                "url": self._clean_url(attrs_dict.get("href", "")),
                "snippet": "",
                "source": "duckduckgo",
            }
            self._capture = "title"
        elif tag == "a" and "result__snippet" in classes and self._current is not None:
            self._capture = "snippet"

    def handle_endtag(self, tag):
        if tag == "a":
            if self._capture == "snippet" and self._current is not None:
                self.results.append(self._current)
                self._current = None
            self._capture = None

    def handle_data(self, data):
        if not self._capture or self._current is None:
            return
        text = data.strip()
        if not text:
            return
        if self._capture == "title":
            self._current["title"] += (" " if self._current["title"] else "") + text
        elif self._capture == "snippet":
            self._current["snippet"] += (" " if self._current["snippet"] else "") + text

    @staticmethod
    def _clean_url(href: str) -> str:
        if not href:
            return ""
        if "uddg=" in href:
            parsed = parse_qs(urlparse(href).query)
            if parsed.get("uddg"):
                return unquote(parsed["uddg"][0])
        return href


class MultiSourceSearch:
    def __init__(self):
        self.providers: Dict[str, Dict[str, Any]] = {
            "tavily": {"enabled": True},
            "duckduckgo": {"enabled": True},
        }
        self._cache: Dict[str, Dict[str, Any]] = {}

    async def search(
        self,
        query: str,
        max_results: int = 5,
        max_results_per_source: Optional[int] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        query = (query or "").strip()
        limit = int(max_results_per_source or max_results or 5)
        if not query:
            return {"results": [], "sources": [], "synthesized_answer": "", "error": "empty_query"}

        cache_key = self._cache_key(query, limit)
        cached = self._cache.get(cache_key)
        if cached and (time.time() - cached["timestamp"]) < _CACHE_TTL_SECONDS:
            return {**cached["value"], "cached": True}

        errors: List[str] = []
        results: List[Dict[str, Any]] = []
        provider_used = None
        enabled = set(self.providers.keys()) if self.providers else {"tavily", "duckduckgo"}

        if "tavily" in enabled:
            tavily_results, tavily_error = await self._call_provider(
                self._search_tavily, query, limit
            )
            if tavily_results:
                results = tavily_results
                provider_used = "tavily"
            elif tavily_error:
                errors.append(tavily_error)

        if not results and "duckduckgo" in enabled:
            ddg_results, ddg_error = await self._call_provider(
                self._search_duckduckgo, query, limit
            )
            if ddg_results:
                results = ddg_results
                provider_used = "duckduckgo"
            elif ddg_error:
                errors.append(ddg_error)

        results = results[:limit]
        sources = [r.get("url") for r in results if r.get("url")]
        synthesized = self._synthesize(query, results)

        value = {
            "query": query,
            "results": results,
            "sources": sources,
            "synthesized_answer": synthesized,
            "provider": provider_used,
            "result_count": len(results),
        }
        if errors and not results:
            value["error"] = "; ".join(errors)

        if results:
            self._cache[cache_key] = {"timestamp": time.time(), "value": value}
        return value

    # ------------------------------------------------------------------
    @staticmethod
    async def _call_provider(provider, query: str, limit: int):
        """Invoke a provider whether it returns ``(results, error)`` or a legacy dict."""
        try:
            value = await provider(query, limit)
        except TypeError:
            value = await provider(query, max_results=limit)
        if isinstance(value, dict):
            return list(value.get("results") or []), value.get("error")
        if isinstance(value, tuple) and len(value) == 2:
            return list(value[0] or []), value[1]
        return list(value or []), None

    async def _search_tavily(self, query: str, limit: int):
        api_key = None
        try:
            from app.config import settings

            api_key = getattr(settings, "TAVILY_API_KEY", None)
        except Exception:
            api_key = None

        if not api_key:
            return [], None

        try:
            from tavily import TavilyClient

            def _run():
                client = TavilyClient(api_key=api_key)
                return client.search(query, max_results=limit)

            payload = await asyncio.to_thread(_run)
            results = []
            for item in payload.get("results", []) or []:
                results.append(
                    {
                        "title": item.get("title", ""),
                        "snippet": item.get("content", ""),
                        "url": item.get("url", ""),
                        "source": "tavily",
                        "published": item.get("published_date", ""),
                    }
                )
            return results, None
        except Exception as exc:
            logger.warning("tavily_search_failed", error=str(exc))
            return [], f"tavily: {exc}"

    async def _search_duckduckgo(self, query: str, limit: int):
        try:
            async with httpx.AsyncClient(
                timeout=12.0, follow_redirects=True, headers={"User-Agent": _USER_AGENT}
            ) as client:
                response = await client.get(
                    "https://html.duckduckgo.com/html/", params={"q": query}
                )
            if response.status_code != 200:
                return [], f"duckduckgo: HTTP {response.status_code}"
            parser = _DuckDuckGoParser()
            parser.feed(response.text)
            results = [r for r in parser.results if r.get("title")][:limit]
            for item in results:
                item["snippet"] = html.unescape(item.get("snippet", ""))
                item["title"] = html.unescape(item.get("title", ""))
            return results, None
        except Exception as exc:
            logger.warning("duckduckgo_search_failed", error=str(exc))
            return [], f"duckduckgo: {exc}"

    @staticmethod
    def _synthesize(query: str, results: List[Dict[str, Any]]) -> str:
        if not results:
            return ""
        parts = []
        for item in results[:5]:
            snippet = re.sub(r"\s+", " ", item.get("snippet", "")).strip()
            if snippet:
                parts.append(snippet)
        if not parts:
            return ""
        return f"Web context for '{query}': " + " ".join(parts)

    @staticmethod
    def _cache_key(query: str, limit: int) -> str:
        normalized = " ".join(query.lower().split())
        digest = hashlib.sha256(f"{normalized}|{limit}".encode("utf-8")).hexdigest()
        return digest


multi_source_search = MultiSourceSearch()
