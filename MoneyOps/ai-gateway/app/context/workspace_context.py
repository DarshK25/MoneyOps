"""
Unified Workspace Context ("Eyes") & Visual Block Builders for MoneyOps Agents.

Loads all account, organization, financial, transaction, invoice, client,
compliance, and optional web/market presence data in parallel so every agent
operates on complete, grounded workspace facts.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from app.utils.logger import get_logger

logger = get_logger(__name__)


def _unwrap_items(payload: Any) -> List[Dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            return [item for item in payload["data"] if isinstance(item, dict)]
        if isinstance(payload.get("data"), dict):
            return _unwrap_items(payload["data"])
        if isinstance(payload.get("content"), list):
            return [item for item in payload["content"] if isinstance(item, dict)]
        for key in ("clients", "invoices", "transactions", "items", "results", "insights"):
            if isinstance(payload.get(key), list):
                return [item for item in payload[key] if isinstance(item, dict)]
    return []


def _unwrap_obj(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    inner = payload.get("data")
    if isinstance(inner, dict):
        return inner
    return payload


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _parse_date(val: Any) -> Optional[date]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, (list, tuple)) and len(val) >= 3:
        try:
            return date(int(val[0]), int(val[1]), int(val[2]))
        except (TypeError, ValueError):
            return None
    text = str(val).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def compute_business_health_score(
    revenue: float,
    expenses: float,
    invoices: List[Dict[str, Any]],
    transactions: List[Dict[str, Any]],
    compliance_status: Dict[str, Any],
    org_profile: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute a transparent 0-100 Business Health Score with exact factor explanations."""
    total_billed = sum(_to_float(inv.get("totalAmount")) for inv in invoices if inv.get("status") != "CANCELLED")
    paid_invoices = [inv for inv in invoices if inv.get("status") == "PAID"]
    overdue_invoices = [inv for inv in invoices if inv.get("status") == "OVERDUE"]
    paid_amt = sum(_to_float(inv.get("totalAmount")) for inv in paid_invoices)
    overdue_amt = sum(_to_float(inv.get("totalAmount")) for inv in overdue_invoices)

    # 1. Collection Efficiency (0 - 25)
    collection_rate = (paid_amt / total_billed * 100.0) if total_billed > 0 else (100.0 if revenue > 0 else 0.0)
    collection_pts = round(min(25.0, (collection_rate / 100.0) * 25.0), 1)

    # 2. Profitability & Margin (0 - 25)
    profit = revenue - expenses
    margin = (profit / revenue * 100.0) if revenue > 0 else 0.0
    if revenue <= 0:
        profit_pts = 5.0 if len(invoices) > 0 else 0.0
    elif margin >= 25:
        profit_pts = 25.0
    elif margin >= 10:
        profit_pts = 18.0 + ((margin - 10) / 15.0) * 7.0
    elif margin > 0:
        profit_pts = 10.0 + (margin / 10.0) * 8.0
    else:
        profit_pts = max(0.0, 8.0 + (margin / 25.0) * 8.0)
    profit_pts = round(profit_pts, 1)

    # 3. Overdue Exposure (0 - 20)
    overdue_ratio = (overdue_amt / max(total_billed, 1.0)) * 100.0 if total_billed > 0 else 0.0
    if not invoices:
        overdue_pts = 10.0
    else:
        overdue_pts = round(max(0.0, 20.0 - (overdue_ratio * 0.6)), 1)

    # 4. Expense & Bookkeeping Hygiene (0 - 15)
    expense_txns = [t for t in transactions if str(t.get("type", "")).upper() == "EXPENSE"]
    uncategorized_count = sum(
        1 for t in expense_txns
        if not t.get("category") or str(t.get("category", "")).lower() == "uncategorized"
    )
    missing_receipt_count = sum(1 for t in expense_txns if t.get("hasReceipt") is False)
    if not expense_txns:
        hygiene_pts = 8.0
    else:
        issue_ratio = (uncategorized_count + missing_receipt_count * 0.5) / max(len(expense_txns), 1)
        hygiene_pts = round(max(3.0, 15.0 - issue_ratio * 15.0), 1)

    # 5. Compliance Readiness (0 - 15)
    audit_score = _to_float(
        (compliance_status.get("auditReadiness") or {}).get("score")
        or compliance_status.get("score"),
        default=0.0,
    )
    has_gstin = bool(org_profile.get("gstin"))
    if audit_score > 0:
        compliance_pts = round(min(15.0, (audit_score / 100.0) * 15.0), 1)
    else:
        compliance_pts = 12.0 if has_gstin else 7.0

    total_score = int(round(min(100.0, collection_pts + profit_pts + overdue_pts + hygiene_pts + compliance_pts)))
    grade = (
        "Strong" if total_score >= 80
        else "Healthy" if total_score >= 65
        else "Needs Attention" if total_score >= 45
        else "Critical"
    )

    factors = [
        {
            "key": "collection_efficiency",
            "label": "Collection Efficiency",
            "score": collection_pts,
            "max": 25,
            "pct": round((collection_pts / 25.0) * 100),
            "status": "good" if collection_pts >= 18 else "warning" if collection_pts >= 12 else "risk",
            "detail": f"{collection_rate:.1f}% of billed value collected (Rs.{paid_amt:,.0f} of Rs.{total_billed:,.0f})",
        },
        {
            "key": "profitability",
            "label": "Profitability & Margin",
            "score": profit_pts,
            "max": 25,
            "pct": round((profit_pts / 25.0) * 100),
            "status": "good" if profit_pts >= 18 else "warning" if profit_pts >= 11 else "risk",
            "detail": f"Net margin {margin:.1f}% (Revenue Rs.{revenue:,.0f}, Expenses Rs.{expenses:,.0f})",
        },
        {
            "key": "overdue_risk",
            "label": "Overdue Exposure",
            "score": overdue_pts,
            "max": 20,
            "pct": round((overdue_pts / 20.0) * 100),
            "status": "good" if overdue_pts >= 15 else "warning" if overdue_pts >= 10 else "risk",
            "detail": f"{len(overdue_invoices)} overdue invoice(s) totaling Rs.{overdue_amt:,.0f} ({overdue_ratio:.1f}% of billed)",
        },
        {
            "key": "expense_hygiene",
            "label": "Expense & ITC Hygiene",
            "score": hygiene_pts,
            "max": 15,
            "pct": round((hygiene_pts / 15.0) * 100),
            "status": "good" if hygiene_pts >= 11 else "warning" if hygiene_pts >= 8 else "risk",
            "detail": f"{uncategorized_count} uncategorized, {missing_receipt_count} missing receipts out of {len(expense_txns)} expenses",
        },
        {
            "key": "compliance_readiness",
            "label": "Compliance & GST Readiness",
            "score": compliance_pts,
            "max": 15,
            "pct": round((compliance_pts / 15.0) * 100),
            "status": "good" if compliance_pts >= 11 else "warning" if compliance_pts >= 8 else "risk",
            "detail": f"GSTIN {'registered' if has_gstin else 'not set'}; compliance score {audit_score:.0f}%" if audit_score else ("GSTIN registered" if has_gstin else "GST profile incomplete"),
        },
    ]

    reasons_low = [f["detail"] for f in sorted(factors, key=lambda x: x["pct"]) if f["pct"] < 75][:3]
    return {
        "score": total_score,
        "grade": grade,
        "collection_rate": round(collection_rate, 1),
        "margin_pct": round(margin, 1),
        "overdue_ratio_pct": round(overdue_ratio, 1),
        "factors": factors,
        "drag_factors": reasons_low,
    }


async def load_workspace_context(
    backend,
    org_id: str,
    user_id: Optional[str] = None,
    business_id: str = "1",
    context_snapshot: Optional[Dict[str, Any]] = None,
    include_web: bool = False,
    web_query: str = "",
) -> Dict[str, Any]:
    """Load complete business context in parallel with safe snapshot fallbacks."""
    snapshot = context_snapshot if isinstance(context_snapshot, dict) else {}

    async def _safe(coro):
        try:
            return await asyncio.wait_for(coro, timeout=8.0)
        except Exception as exc:
            logger.debug("workspace_ctx_call_failed", error=str(exc))
            return None

    org_coro = (
        backend.get_my_organization(user_id)
        if user_id
        else backend._request("GET", f"/api/org/{org_id}", org_id=org_id)
    )

    results = await asyncio.gather(
        _safe(org_coro),
        _safe(backend.get_finance_metrics(business_id, org_id, user_id)),
        _safe(backend.get_invoices(org_id, limit=100, user_id=user_id)),
        _safe(backend.get_clients(org_id, limit=100, user_id=user_id)),
        _safe(backend._request("GET", "/api/transactions", params={"page": 0, "size": 100}, org_id=org_id, user_id=user_id)),
        _safe(backend._request("GET", "/api/compliance/status", params={"businessId": business_id}, org_id=org_id, user_id=user_id)),
        _safe(backend._request("GET", "/api/deadlines", params={"businessId": business_id}, org_id=org_id, user_id=user_id)),
        _safe(backend.get_finance_insights(business_id, org_id, user_id)),
        return_exceptions=True,
    )

    org_resp, metrics_resp, invoices_resp, clients_raw, txns_resp, comp_resp, deadlines_resp, insights_resp = results

    org_profile = _unwrap_obj(getattr(org_resp, "data", None)) if getattr(org_resp, "success", False) else {}
    metrics = _unwrap_obj(getattr(metrics_resp, "data", None)) if getattr(metrics_resp, "success", False) else {}
    if not metrics and isinstance(snapshot.get("finance"), dict):
        metrics = snapshot["finance"]

    invoices = _unwrap_items(getattr(invoices_resp, "data", None)) if getattr(invoices_resp, "success", False) else []
    clients = clients_raw if isinstance(clients_raw, list) else _unwrap_items(clients_raw)
    if not clients and isinstance(snapshot.get("clients"), list):
        clients = snapshot["clients"]

    transactions = _unwrap_items(getattr(txns_resp, "data", None)) if getattr(txns_resp, "success", False) else []
    compliance_status = _unwrap_obj(getattr(comp_resp, "data", None)) if getattr(comp_resp, "success", False) else {}
    deadlines_obj = _unwrap_obj(getattr(deadlines_resp, "data", None)) if getattr(deadlines_resp, "success", False) else {}
    deadlines = deadlines_obj.get("upcoming", []) if isinstance(deadlines_obj.get("upcoming"), list) else _unwrap_items(deadlines_obj)
    backend_insights = _unwrap_items(getattr(insights_resp, "data", None)) if getattr(insights_resp, "success", False) else []

    revenue = _to_float(metrics.get("revenue"))
    expenses = _to_float(metrics.get("expenses"))
    net_profit = _to_float(metrics.get("netProfit"), revenue - expenses)
    if revenue == 0 and transactions:
        revenue = sum(_to_float(t.get("amount")) for t in transactions if str(t.get("type", "")).upper() == "INCOME")
    if expenses == 0 and transactions:
        expenses = sum(_to_float(t.get("amount")) for t in transactions if str(t.get("type", "")).upper() == "EXPENSE")
    if net_profit == 0 and (revenue or expenses):
        net_profit = revenue - expenses

    # Expense breakdown by category
    expense_by_category: Dict[str, float] = defaultdict(float)
    monthly_cashflow: Dict[str, Dict[str, float]] = defaultdict(lambda: {"revenue": 0.0, "expenses": 0.0})
    for txn in transactions:
        amt = abs(_to_float(txn.get("amount")))
        t_type = str(txn.get("type", "")).upper()
        dt = _parse_date(txn.get("transactionDate") or txn.get("date") or txn.get("createdAt"))
        m_key = dt.strftime("%b %y") if dt else "Other"
        if t_type == "EXPENSE":
            cat = str(txn.get("category") or "uncategorized").replace("_", " ").title()
            expense_by_category[cat] += amt
            monthly_cashflow[m_key]["expenses"] += amt
        elif t_type == "INCOME":
            monthly_cashflow[m_key]["revenue"] += amt

    # Top clients by billed revenue from invoices
    client_totals: Dict[str, Dict[str, float]] = defaultdict(lambda: {"billed": 0.0, "paid": 0.0, "overdue": 0.0})
    for inv in invoices:
        if inv.get("status") == "CANCELLED":
            continue
        cname = str(inv.get("clientName") or "Client").strip()
        amt = _to_float(inv.get("totalAmount"))
        client_totals[cname]["billed"] += amt
        if inv.get("status") == "PAID":
            client_totals[cname]["paid"] += amt
        elif inv.get("status") == "OVERDUE":
            client_totals[cname]["overdue"] += amt

    top_clients = [
        {"name": name, **vals}
        for name, vals in sorted(client_totals.items(), key=lambda x: x[1]["billed"], reverse=True)[:6]
    ]

    health = compute_business_health_score(
        revenue=revenue,
        expenses=expenses,
        invoices=invoices,
        transactions=transactions,
        compliance_status=compliance_status,
        org_profile=org_profile,
    )

    web_presence: Dict[str, Any] = {}
    if include_web:
        try:
            from app.tools.multi_source_search import multi_source_search

            company = org_profile.get("legalName") or org_profile.get("tradingName") or org_profile.get("name") or ""
            industry = org_profile.get("industry") or ""
            state = org_profile.get("stateOfRegistration") or "India"
            q = (web_query or "").strip() or f"{company} {industry} {state} India market news".strip()
            web_presence = await asyncio.wait_for(
                multi_source_search.search(q, max_results=5),
                timeout=6.0,
            )
        except Exception as exc:
            logger.debug("workspace_web_lookup_failed", error=str(exc))

    return {
        "org_profile": org_profile,
        "org_name": org_profile.get("legalName") or org_profile.get("tradingName") or org_profile.get("name") or "Your Business",
        "metrics": {
            "revenue": revenue,
            "expenses": expenses,
            "net_profit": net_profit,
            "margin_pct": round((net_profit / revenue * 100.0), 1) if revenue > 0 else 0.0,
            "collection_rate": health["collection_rate"],
            "total_invoices": len(invoices),
            "total_clients": len(clients),
            "total_transactions": len(transactions),
        },
        "invoices": invoices,
        "clients": clients,
        "transactions": transactions,
        "expense_by_category": dict(sorted(expense_by_category.items(), key=lambda x: x[1], reverse=True)),
        "monthly_cashflow": [{"month": k, **v} for k, v in list(monthly_cashflow.items())[-6:]],
        "top_clients": top_clients,
        "compliance_status": compliance_status,
        "deadlines": deadlines,
        "backend_insights": backend_insights,
        "health": health,
        "web_presence": web_presence,
    }


def build_business_visuals(ctx: Dict[str, Any], focus: str = "overview") -> List[Dict[str, Any]]:
    """Build rich, colored visual blocks (KPI cards, charts, health gauges, action chips)."""
    visuals: List[Dict[str, Any]] = []
    m = ctx.get("metrics", {})
    health = ctx.get("health", {})
    invoices = ctx.get("invoices", [])

    paid_amt = sum(_to_float(i.get("totalAmount")) for i in invoices if i.get("status") == "PAID")
    pending_amt = sum(_to_float(i.get("totalAmount")) for i in invoices if i.get("status") in ("DRAFT", "SENT"))
    overdue_amt = sum(_to_float(i.get("totalAmount")) for i in invoices if i.get("status") == "OVERDUE")

    visuals.append({
        "type": "kpi_grid",
        "title": f"{ctx.get('org_name', 'Business')} Live Snapshot",
        "items": [
            {
                "label": "Revenue",
                "value": f"₹{m.get('revenue', 0):,.0f}",
                "sub": f"{m.get('total_invoices', 0)} invoices",
                "tone": "emerald",
            },
            {
                "label": "Expenses",
                "value": f"₹{m.get('expenses', 0):,.0f}",
                "sub": f"{m.get('total_transactions', 0)} transactions",
                "tone": "amber",
            },
            {
                "label": "Net Profit",
                "value": f"₹{m.get('net_profit', 0):,.0f}",
                "sub": f"{m.get('margin_pct', 0):.1f}% margin",
                "tone": "emerald" if m.get("net_profit", 0) >= 0 else "crimson",
            },
            {
                "label": "Health Score",
                "value": f"{health.get('score', 0)}/100",
                "sub": health.get("grade", "Healthy"),
                "tone": "emerald" if health.get("score", 0) >= 75 else "amber" if health.get("score", 0) >= 50 else "crimson",
            },
        ],
    })

    if focus in ("health", "overview") and health.get("factors"):
        visuals.append({
            "type": "health_breakdown",
            "title": f"Business Health Breakdown ({health.get('score', 0)}/100 · {health.get('grade', '')})",
            "score": health.get("score", 0),
            "grade": health.get("grade", ""),
            "factors": health["factors"],
        })

    if focus in ("overview", "cashflow", "balance") and ctx.get("monthly_cashflow"):
        visuals.append({
            "type": "bar_chart",
            "title": "Revenue vs Expenses Trend (₹)",
            "xKey": "month",
            "series": [
                {"key": "revenue", "label": "Revenue", "color": "#4CBB17"},
                {"key": "expenses", "label": "Expenses", "color": "#F59E0B"},
            ],
            "data": ctx["monthly_cashflow"],
        })

    if focus in ("overview", "expenses") and ctx.get("expense_by_category"):
        palette = ["#4CBB17", "#60A5FA", "#F59E0B", "#A78BFA", "#06B6D4", "#F97316", "#EC4899"]
        visuals.append({
            "type": "donut_chart",
            "title": "Expense Breakdown by Category",
            "data": [
                {"name": name, "value": round(val, 2), "color": palette[idx % len(palette)]}
                for idx, (name, val) in enumerate(list(ctx["expense_by_category"].items())[:6])
            ],
        })

    if focus in ("invoices", "collections") and invoices:
        visuals.append({
            "type": "donut_chart",
            "title": "Invoice Receivables Mix",
            "data": [
                {"name": "Collected", "value": round(paid_amt, 2), "color": "#4CBB17"},
                {"name": "Pending", "value": round(pending_amt, 2), "color": "#60A5FA"},
                {"name": "Overdue", "value": round(overdue_amt, 2), "color": "#CD1C18"},
            ],
        })

    if ctx.get("top_clients"):
        visuals.append({
            "type": "bar_chart",
            "title": "Top Clients: Billed vs Collected (₹)",
            "xKey": "name",
            "series": [
                {"key": "billed", "label": "Billed", "color": "#60A5FA"},
                {"key": "paid", "label": "Collected", "color": "#4CBB17"},
                {"key": "overdue", "label": "Overdue", "color": "#CD1C18"},
            ],
            "data": ctx["top_clients"][:5],
        })

    visuals.append({
        "type": "action_chips",
        "title": "Recommended Next Actions",
        "items": [
            {"label": "Review Overdue Invoices", "path": "/invoices"},
            {"label": "Open Transactions & CSV Import", "path": "/transactions"},
            {"label": "View Market Leads", "path": "/market"},
            {"label": "Check Cash Flow Forecast", "path": "/cashflow"},
        ],
    })
    return visuals
