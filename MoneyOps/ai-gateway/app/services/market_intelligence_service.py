"""
Shared market intelligence service used by both the Market Research page and
voice/agent flows.
"""
import asyncio
import json
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.adapters.backend_adapter import get_backend_adapter
from app.tools.market_intelligence import (
    fetch_competitor_intelligence,
    fetch_growth_opportunities,
    fetch_market_news,
)
from app.tools.multi_source_search import multi_source_search
from app.utils.logger import get_logger

logger = get_logger(__name__)
backend = get_backend_adapter()

_market_cache: Dict[str, Dict[str, Any]] = {}
_CACHE_TTL_SECONDS = 1800

_INDUSTRY_LABELS = {
    "energy_utilities": "EV charging & clean energy infrastructure",
    "it_software": "enterprise software & IT services",
    "manufacturing": "industrial manufacturing",
    "retail": "retail & e-commerce",
    "services": "B2B professional services",
    "healthcare": "healthcare & medtech",
    "education": "edtech & education services",
    "construction": "commercial construction & real estate",
    "finance": "fintech & financial services",
    "hospitality": "hospitality & commercial properties",
    "logistics": "logistics & EV fleet operations",
}


async def get_business_snapshot(org_uuid: str, business_id: int = 1, user_id: str = "") -> Dict[str, Any]:
    try:
        metrics_task = backend.get_finance_metrics(str(business_id), org_uuid, user_id or None)
        invoices_task = backend._request("GET", "/api/invoices", org_id=org_uuid, user_id=user_id or None)
        clients_task = backend.get_clients(org_uuid, user_id=user_id or None)

        metrics_resp, invoices_resp, clients = await asyncio.gather(
            metrics_task,
            invoices_task,
            clients_task,
            return_exceptions=True,
        )

        metrics = {}
        if not isinstance(metrics_resp, Exception) and getattr(metrics_resp, "success", False):
            metrics = metrics_resp.data or {}

        invoices = []
        if not isinstance(invoices_resp, Exception) and getattr(invoices_resp, "success", False):
            invoices = invoices_resp.data or []

        client_list = clients if not isinstance(clients, Exception) else []

        overdue = [item for item in invoices if item.get("status") == "OVERDUE"]
        paid = [item for item in invoices if item.get("status") == "PAID"]
        pending = [item for item in invoices if item.get("status") in ("DRAFT", "SENT")]

        return {
            "revenue": metrics.get("revenue", 0),
            "expenses": metrics.get("expenses", 0),
            "net_profit": metrics.get("netProfit", 0),
            "total_clients": len(client_list or []),
            "total_invoices": len(invoices),
            "paid_count": len(paid),
            "pending_count": len(pending),
            "overdue_count": len(overdue),
            "overdue_amount": sum(float(item.get("totalAmount", 0) or 0) for item in overdue),
            "profit_margin": round(
                (metrics.get("netProfit", 0) / metrics.get("revenue", 1)) * 100, 1
            ) if metrics.get("revenue", 0) > 0 else 0,
        }
    except Exception as exc:
        logger.error({"event": "business_snapshot_error", "error": str(exc)})
        return {}


def _normalize_business_profile(org: Dict[str, Any]) -> Dict[str, Any]:
    """Map the backend organization DTO into the profile shape the dashboard expects.

    The frontend filters citations and buyer lanes using snake_case aliases
    (business_name, industry_label, activity_label, services, target_market,
    state, region). We keep the original camelCase fields too so this stays
    backward compatible with other consumers.
    """
    if not isinstance(org, dict) or not org:
        return {}

    services = org.get("keyProducts")
    if not isinstance(services, list):
        services = []

    state = org.get("stateOfRegistration") or org.get("state") or ""
    business_name = (
        org.get("legalName")
        or org.get("tradingName")
        or org.get("name")
        or ""
    )

    profile = dict(org)
    profile.update(
        {
            "business_name": business_name,
            "industry_label": org.get("industry") or "",
            "activity_label": org.get("primaryActivity") or "",
            "services": services,
            "target_market": org.get("targetMarket") or "",
            "state": state,
            "region": org.get("region") or state,
            "city": org.get("city") or "",
        }
    )
    return profile


async def get_business_profile(
    org_uuid: str,
    business_id: int = 1,
    user_id: str = "",
) -> Dict[str, Any]:
    """Fetch the org/business profile used to filter market citations."""
    try:
        if user_id:
            resp = await backend.get_my_organization(user_id)
        else:
            resp = await backend._request(
                "GET", f"/api/org/{org_uuid}", org_id=org_uuid
            )

        data = resp.data if getattr(resp, "success", False) else {}
        if isinstance(data, dict) and isinstance(data.get("data"), dict):
            data = data["data"]
        return _normalize_business_profile(data if isinstance(data, dict) else {})
    except Exception as exc:
        logger.warning({"event": "business_profile_error", "error": str(exc)})
        return {}


def _normalize_cache_fragment(text: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return normalized[:80] or "default"


def _infer_market_topic(user_query: str = "", topic: Optional[str] = None) -> str:
    if topic:
        return topic

    text = (user_query or "").lower()
    if any(keyword in text for keyword in ("news", "headline", "latest", "live", "current update", "war", "crude oil", "oil price")):
        return "news"
    if any(keyword in text for keyword in ("growth", "opportunit", "expand", "scale")):
        return "growth"
    return "overview"


def _build_cache_key(org_uuid: str, topic: str, user_query: str = "") -> str:
    if topic == "overview":
        return f"{org_uuid}:overview"
    return f"{org_uuid}:{topic}:{_normalize_cache_fragment(user_query)}"


def _derive_search_profile(snapshot: Dict[str, Any]) -> Dict[str, str]:
    profile = snapshot.get("profile") if isinstance(snapshot.get("profile"), dict) else {}
    raw_industry = str(profile.get("industry_label") or profile.get("industry") or "").strip()
    industry_phrase = _INDUSTRY_LABELS.get(raw_industry.lower(), raw_industry.replace("_", " "))
    services = [str(s).strip() for s in (profile.get("services") or []) if str(s).strip()]
    activity = str(profile.get("activity_label") or profile.get("primaryActivity") or "").strip()
    region = str(profile.get("state") or profile.get("region") or "India").strip() or "India"
    business_name = str(profile.get("business_name") or "").strip()

    domain_parts = []
    if services:
        domain_parts.extend(services[:2])
    if industry_phrase:
        domain_parts.append(industry_phrase)
    elif activity:
        domain_parts.append(" ".join(activity.split()[:8]))
    domain_query = " ".join(domain_parts).strip() or "B2B SME India"
    return {
        "industry": industry_phrase or "B2B SME",
        "services": ", ".join(services[:4]),
        "domain_query": domain_query,
        "region": region,
        "business_name": business_name,
        "target_market": str(profile.get("target_market") or "B2B"),
    }


def _build_market_news_query(user_query: str, topic: str, search_ctx: Dict[str, str]) -> str:
    cleaned = (user_query or "").strip()
    if cleaned:
        return cleaned
    domain_q = search_ctx["domain_query"]
    region = search_ctx["region"]
    if topic == "news":
        return f"{domain_q} {region} India market policy news 2026"
    if topic == "growth":
        return f"{domain_q} {region} commercial expansion demand India 2026"
    return f"{domain_q} {region} India business market 2026"


async def _generate_qualified_leads(
    search_ctx: Dict[str, str],
    lead_hits: List[Dict[str, Any]],
    opp_hits: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Turn live web buyer signals + business profile into actionable B2B lead prospects."""
    combined_hits = (lead_hits + opp_hits)[:8]
    if combined_hits:
        try:
            from app.llm.multi_provider import llm_client

            signal_lines = "\n".join(
                f"- {h.get('title', 'Signal')} | {h.get('url', '')} | {(h.get('snippet') or h.get('content') or '')[:180]}"
                for h in combined_hits
            )
            prompt = (
                f"Business: {search_ctx['business_name'] or 'Indian B2B SME'}\n"
                f"Industry: {search_ctx['industry']}\n"
                f"Offerings: {search_ctx['services'] or search_ctx['domain_query']}\n"
                f"Region: {search_ctx['region']} ({search_ctx['target_market']})\n\n"
                f"Live market signals:\n{signal_lines}\n\n"
                "Generate 4 concrete, realistic B2B target buyer segments / prospect leads based on these signals. "
                "Return ONLY valid JSON array of 4 objects with keys:\n"
                "company_or_segment, buyer_role, signal, why_fit, outreach_angle, estimated_deal_inr, priority (high|medium), source_url"
            )
            raw = await asyncio.wait_for(
                llm_client.simple_completion(prompt=prompt, task_type="simple", max_tokens=700),
                timeout=7.0,
            )
            cleaned = (raw or "").strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            parsed = json.loads(cleaned)
            if isinstance(parsed, list) and parsed:
                return [item for item in parsed if isinstance(item, dict)][:5]
        except Exception as exc:
            logger.debug("lead_generation_llm_fallback", error=str(exc))

    # Grounded deterministic fallback from live search hits + business offerings
    region = search_ctx["region"]
    services = search_ctx["services"] or search_ctx["industry"]
    leads: List[Dict[str, Any]] = []
    for idx, hit in enumerate(combined_hits[:4]):
        leads.append({
            "company_or_segment": (hit.get("title") or f"Prospect Lane {idx + 1}")[:75],
            "buyer_role": "Head of Procurement / Infra & Facilities",
            "signal": (hit.get("snippet") or hit.get("content") or hit.get("title") or "")[:180],
            "why_fit": f"Direct demand alignment with {services} in {region}.",
            "outreach_angle": f"Offer a 30-day pilot & TCO audit for {services}.",
            "estimated_deal_inr": "₹3.5L – ₹8.0L" if idx < 2 else "₹1.8L – ₹4.5L",
            "priority": "high" if idx < 2 else "medium",
            "source_url": hit.get("url", ""),
        })
    return leads


async def _fetch_market_data(snapshot: Dict[str, Any], user_query: str, topic: str) -> Dict[str, Any]:
    revenue = snapshot.get("revenue", 0)
    total_clients = snapshot.get("total_clients", 0)
    search_ctx = _derive_search_profile(snapshot)
    industry = search_ctx["industry"]
    region = search_ctx["region"]
    news_query = _build_market_news_query(user_query, topic, search_ctx)
    leads_query = f"{search_ctx['domain_query']} commercial real estate fleet procurement tenders partnerships {region} India 2026"

    async def _timed(coro, default):
        try:
            return await asyncio.wait_for(coro, timeout=10.0)
        except Exception as exc:
            logger.warning("market_subcall_timeout_or_error", error=str(exc))
            return default

    if topic == "news":
        news, lead_search = await asyncio.gather(
            _timed(fetch_market_news(news_query), {"answer": "", "sources": [], "news": [], "news_items": [], "raw_results": []}),
            _timed(multi_source_search.search(leads_query, max_results=6), {"results": []}),
        )
        competitors = {}
        opportunities = {}
    else:
        news, competitors, opportunities, lead_search = await asyncio.gather(
            _timed(fetch_market_news(news_query), {"answer": "", "sources": [], "news": [], "news_items": [], "raw_results": []}),
            _timed(fetch_competitor_intelligence(search_ctx["domain_query"], search_ctx["target_market"], region), {"competitors_answer": "", "recent_moves": "", "moves_results": [], "sources": []}),
            _timed(fetch_growth_opportunities(search_ctx["domain_query"], revenue, total_clients, region), {"opportunities": "", "trends": "", "results": [], "sources": []}),
            _timed(multi_source_search.search(leads_query, max_results=6), {"results": []}),
        )

    # Keyless DuckDuckGo fallback via multi_source_search whenever Tavily/NewsAPI returned empty
    lead_hits = lead_search.get("results") or []
    if not (news.get("raw_results") or news.get("news_items")):
        fallback_news = await _timed(multi_source_search.search(news_query, max_results=8), {"results": []})
        fb_results = fallback_news.get("results") or []
        news["raw_results"] = [
            {"title": r.get("title", ""), "url": r.get("url", ""), "content": r.get("snippet", "")}
            for r in fb_results
        ]
        news["sources"] = [r.get("url", "") for r in fb_results if r.get("url")]

    if topic != "news" and not opportunities.get("results") and lead_hits:
        opportunities["results"] = [
            {"title": r.get("title", ""), "url": r.get("url", ""), "content": r.get("snippet", "")}
            for r in lead_hits
        ]

    leads = await _generate_qualified_leads(
        search_ctx=search_ctx,
        lead_hits=lead_hits,
        opp_hits=opportunities.get("results") or [],
    )

    return {
        "timestamp": datetime.now().isoformat(),
        "cached_at": time.time(),
        "industry": industry,
        "search_query": news_query,
        "news": news,
        "competitors": competitors,
        "opportunities": opportunities,
        "leads": leads,
        "geopolitical": {},
    }


def get_cached_market_intelligence(cache_key: str) -> Optional[Dict[str, Any]]:
    entry = _market_cache.get(cache_key) or _market_cache.get(f"{cache_key}:overview")
    if not entry:
        return None
    cached_at = float(entry.get("cached_at") or 0)
    if cached_at and (time.time() - cached_at) > _CACHE_TTL_SECONDS:
        return None
    return entry


def set_cached_market_intelligence(cache_key: str, market_data: Dict[str, Any]) -> None:
    has_content = bool(
        (market_data.get("news") or {}).get("raw_results")
        or (market_data.get("news") or {}).get("news_items")
        or (market_data.get("opportunities") or {}).get("results")
        or market_data.get("leads")
    )
    if not has_content:
        return
    _market_cache[cache_key] = market_data
    if ":" not in cache_key:
        _market_cache[f"{cache_key}:overview"] = market_data


async def get_market_intelligence_payload(
    org_uuid: str,
    business_id: int = 1,
    user_id: str = "",
    force_refresh: bool = False,
    user_query: str = "",
    topic: Optional[str] = None,
    profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    snapshot, derived_profile = await asyncio.gather(
        get_business_snapshot(org_uuid=org_uuid, business_id=business_id, user_id=user_id),
        get_business_profile(org_uuid=org_uuid, business_id=business_id, user_id=user_id),
    )
    snapshot = snapshot or {}

    # Caller-provided profile wins; otherwise use the live org profile. Exposing
    # it both top-level and inside the snapshot keeps older consumers working.
    merged_profile = {**derived_profile, **(profile or {})} if profile else derived_profile
    if merged_profile:
        snapshot.setdefault("profile", merged_profile)

    effective_topic = _infer_market_topic(user_query=user_query, topic=topic)
    cache_key = _build_cache_key(org_uuid, effective_topic, user_query if effective_topic != "overview" else "")

    cached = None if force_refresh else get_cached_market_intelligence(cache_key)
    if cached:
        market_data = cached
    else:
        market_data = await _fetch_market_data(snapshot, user_query, effective_topic)
        set_cached_market_intelligence(cache_key, market_data)

    return {
        "success": True,
        "snapshot": snapshot,
        "market": market_data,
        "cached": cached is not None,
        "timestamp": market_data.get("timestamp"),
        "profile": merged_profile,
        "topic": effective_topic,
    }
