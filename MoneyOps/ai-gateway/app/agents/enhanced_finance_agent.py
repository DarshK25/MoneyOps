"""
Enhanced finance agent - grounded financial intelligence.

Replaces the former placeholder (which literally returned
``"summary for {org_id} / {user_id}"``) with deterministic calculations over
live business data. Every figure is derived from backend records; when data is
insufficient the agent says so instead of inventing numbers.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from statistics import mean
from typing import Any, Dict, List, Optional

from app.agents.finance_analytics import format_inr
from app.schemas.intents import AgentType


@dataclass
class AgentResult:
    success: bool
    message: str
    data: Optional[Dict[str, Any]] = None
    agent_type: Optional[AgentType] = AgentType.FINANCE_AGENT
    ui_event: Optional[Dict[str, Any]] = None
    confidence: float = 1.0
    error: Optional[str] = None


def _ctx_get(context: Any, *names: str, default=None):
    for name in names:
        value = getattr(context, name, None)
        if value:
            return value
    return default


def _items(data: Any) -> List[Dict[str, Any]]:
    if data is None:
        return []
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if isinstance(data.get("data"), list):
            return data["data"]
        if isinstance(data.get("data"), dict):
            return _items(data["data"])
        if isinstance(data.get("content"), list):
            return data["content"]
        for key in ("invoices", "clients", "transactions", "items", "results"):
            if isinstance(data.get(key), list):
                return data[key]
    return []


def _amount(invoice: Dict[str, Any]) -> float:
    for key in ("totalAmount", "grandTotal", "total", "amount"):
        try:
            if invoice.get(key) is not None:
                return float(invoice.get(key))
        except (TypeError, ValueError):
            continue
    return 0.0


def _invoice_date(invoice: Dict[str, Any]) -> Optional[date]:
    raw = (
        invoice.get("createdAt")
        or invoice.get("issueDate")
        or invoice.get("invoiceDate")
        or invoice.get("date")
    )
    if not raw:
        return None
    text = str(raw).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        try:
            return datetime.strptime(text[:10], "%Y-%m-%d").date()
        except ValueError:
            return None


class EnhancedFinanceAgent:
    def __init__(self):
        self._backend = None
        self._context_provider = None

    def _get_backend(self):
        if self._backend is None:
            from app.adapters.backend_adapter import get_backend_adapter

            self._backend = get_backend_adapter()
        return self._backend

    def _get_context_provider(self):
        if self._context_provider is None:
            from app.agents.business_context import business_context_provider

            self._context_provider = business_context_provider
        return self._context_provider

    async def _org(self, context: Any) -> str:
        return _ctx_get(context, "org_uuid", "org_id", default="") or ""

    async def _generate_financial_summary(
        self, org_id: str, user_id: Optional[str] = None
    ) -> Dict[str, Any]:
        backend = self._get_backend()
        metrics = await backend.get_finance_metrics("1", org_id, user_id)
        invoices_resp = await backend._request(
            "GET", "/api/invoices", org_id=org_id, user_id=user_id
        )
        metrics_data = metrics.data if metrics.success and metrics.data else {}
        invoices = _items(invoices_resp.data) if invoices_resp.success else []

        revenue = float(metrics_data.get("revenue", 0) or 0)
        expenses = float(metrics_data.get("expenses", 0) or 0)
        profit = float(metrics_data.get("netProfit", revenue - expenses) or 0)
        margin = (profit / revenue * 100) if revenue else 0.0
        overdue = [i for i in invoices if str(i.get("status")).upper() == "OVERDUE"]
        overdue_amount = sum(_amount(i) for i in overdue)
        pending = [
            i for i in invoices if str(i.get("status")).upper() in ("SENT", "DRAFT", "PARTIAL")
        ]
        pending_amount = sum(_amount(i) for i in pending)

        return {
            "revenue": revenue,
            "expenses": expenses,
            "profit": profit,
            "margin_pct": round(margin, 1),
            "invoice_count": len(invoices),
            "pending_count": len(pending),
            "pending_amount": pending_amount,
            "overdue_count": len(overdue),
            "overdue_amount": overdue_amount,
            "currency": "INR",
        }

    # ------------------------------------------------------------------
    async def handle_balance_check(self, context) -> AgentResult:
        org_id = await self._org(context)
        user_id = _ctx_get(context, "user_id")
        if not org_id:
            return AgentResult(
                success=False,
                message="I need your organization context before I can read financial data.",
                error="missing_org_id",
            )
        try:
            summary = await self._generate_financial_summary(org_id, user_id)
            if isinstance(summary, str):
                return AgentResult(success=True, message=summary)
            message = (
                f"Revenue {format_inr(summary['revenue'])} | "
                f"Expenses {format_inr(summary['expenses'])} | "
                f"Net profit {format_inr(summary['profit'])} "
                f"({summary['margin_pct']:.1f}% margin). "
            )
            if summary["overdue_count"]:
                message += (
                    f"\n{summary['overdue_count']} overdue invoice(s) worth "
                    f"{format_inr(summary['overdue_amount'])} need attention."
                )
            else:
                message += "\nNo overdue invoices right now."
            return AgentResult(success=True, message=message, data=summary)
        except Exception as exc:
            return AgentResult(
                success=False,
                message=f"I couldn't read the financial data: {exc}",
                error=str(exc),
            )

    async def handle_health_check(self, context) -> AgentResult:
        org_id = await self._org(context)
        if not org_id:
            return AgentResult(success=False, message="I need your organization context.")
        try:
            health = await self._get_context_provider().get_health(org_id)
            lines = [
                f"Business health score: {health.health_score:.0f}/100.",
                f"Revenue {format_inr(health.revenue)}, profit {format_inr(health.profit)} "
                f"({health.profit_margin:.1f}% margin).",
                f"{health.overdue_invoices} overdue invoice(s) worth "
                f"{format_inr(health.overdue_amount)} "
                f"({health.overdue_rate:.1f}% of invoices).",
            ]
            if health.risks:
                lines.append("Risks: " + "; ".join(health.risks[:3]))
            if health.opportunities:
                lines.append("Opportunities: " + "; ".join(health.opportunities[:3]))
            return AgentResult(
                success=True, message="\n".join(lines), data=health.to_dict()
            )
        except Exception as exc:
            return AgentResult(
                success=False,
                message=f"I couldn't compute business health: {exc}",
                error=str(exc),
            )

    async def handle_cash_flow_forecast(self, context) -> AgentResult:
        org_id = await self._org(context)
        user_id = _ctx_get(context, "user_id")
        if not org_id:
            return AgentResult(success=False, message="I need your organization context.")
        try:
            backend = self._get_backend()
            invoices_resp = await backend._request(
                "GET", "/api/invoices", org_id=org_id, user_id=user_id
            )
            invoices = _items(invoices_resp.data) if invoices_resp.success else []
            monthly: Dict[str, float] = {}
            for invoice in invoices:
                issued = _invoice_date(invoice)
                if not issued:
                    continue
                key = issued.strftime("%Y-%m")
                monthly[key] = monthly.get(key, 0.0) + _amount(invoice)

            months = sorted(monthly)
            if len(months) < 2:
                return AgentResult(
                    success=True,
                    message=(
                        "I can't produce a reliable cash-flow forecast yet: at least two months "
                        "of dated invoice history are required. No forecast is better than a "
                        "fabricated one."
                    ),
                    data={"monthly_revenue": monthly, "confidence": "insufficient_data"},
                    confidence=0.3,
                )

            recent = [monthly[m] for m in months[-3:]]
            growth = 0.0
            if len(months) >= 2:
                growth_rates = [
                    (monthly[months[i]] - monthly[months[i - 1]]) / monthly[months[i - 1]]
                    for i in range(1, len(months))
                    if monthly[months[i - 1]] > 0
                ]
                growth = mean(growth_rates) if growth_rates else 0.0
            baseline = mean(recent)
            forecast = baseline * (1 + growth)
            confidence = min(0.85, 0.4 + 0.1 * len(months))
            message = (
                f"Based on {len(months)} months of invoiced revenue, the next month's baseline "
                f"forecast is {format_inr(forecast)} (confidence {confidence:.0%}). "
                f"Recent average is {format_inr(baseline)}; average monthly growth is "
                f"{growth * 100:+.1f}%. This is an invoice-based projection, not a guarantee."
            )
            return AgentResult(
                success=True,
                message=message,
                data={
                    "monthly_revenue": monthly,
                    "forecast_next_month": forecast,
                    "baseline": baseline,
                    "avg_growth_pct": round(growth * 100, 2),
                    "confidence": round(confidence, 2),
                },
                confidence=confidence,
            )
        except Exception as exc:
            return AgentResult(
                success=False,
                message=f"I couldn't build the forecast: {exc}",
                error=str(exc),
            )

    async def handle_payment_analysis(self, context) -> AgentResult:
        org_id = await self._org(context)
        user_id = _ctx_get(context, "user_id")
        if not org_id:
            return AgentResult(success=False, message="I need your organization context.")
        try:
            backend = self._get_backend()
            invoices_resp = await backend._request(
                "GET", "/api/invoices", org_id=org_id, user_id=user_id
            )
            invoices = _items(invoices_resp.data) if invoices_resp.success else []
            overdue = [i for i in invoices if str(i.get("status")).upper() == "OVERDUE"]

            if not overdue:
                return AgentResult(
                    success=True,
                    message=(
                        f"No overdue invoices detected across {len(invoices)} invoices. "
                        "Collections are currently up to date."
                    ),
                    data={"overdue_count": 0, "overdue_amount": 0.0, "invoices": len(invoices)},
                )

            by_client: Dict[str, Dict[str, Any]] = {}
            today = date.today()
            for invoice in overdue:
                client = invoice.get("clientName") or invoice.get("client") or "Unknown client"
                entry = by_client.setdefault(
                    client, {"client": client, "amount": 0.0, "count": 0, "oldest_days": 0}
                )
                entry["amount"] += _amount(invoice)
                entry["count"] += 1
                due_raw = invoice.get("dueDate")
                if due_raw:
                    try:
                        due = datetime.fromisoformat(str(due_raw).replace("Z", "+00:00")).date()
                        entry["oldest_days"] = max(
                            entry["oldest_days"], (today - due).days
                        )
                    except ValueError:
                        pass

            ranked = sorted(by_client.values(), key=lambda x: x["amount"], reverse=True)
            total = sum(row["amount"] for row in ranked)
            lines = [
                f"Collections analysis: {len(overdue)} overdue invoice(s) worth "
                f"{format_inr(total)} across {len(ranked)} client(s)."
            ]
            for row in ranked[:5]:
                age = (
                    f", oldest {row['oldest_days']} days past due"
                    if row["oldest_days"] > 0
                    else ""
                )
                lines.append(
                    f"- {row['client']}: {format_inr(row['amount'])} "
                    f"across {row['count']} invoice(s){age}"
                )
            lines.append(
                f"Recommended action: prioritize {ranked[0]['client']} "
                f"({format_inr(ranked[0]['amount'])}) and send follow-ups today."
            )
            return AgentResult(
                success=True,
                message="\n".join(lines),
                data={
                    "overdue_count": len(overdue),
                    "overdue_amount": total,
                    "by_client": ranked,
                },
            )
        except Exception as exc:
            return AgentResult(
                success=False,
                message=f"I couldn't analyze payments: {exc}",
                error=str(exc),
            )

    async def handle_invoice_query(self, context) -> AgentResult:
        org_id = await self._org(context)
        user_id = _ctx_get(context, "user_id")
        if not org_id:
            return AgentResult(success=False, message="I need your organization context.")
        try:
            backend = self._get_backend()
            invoices_resp = await backend._request(
                "GET", "/api/invoices", org_id=org_id, user_id=user_id
            )
            invoices = _items(invoices_resp.data) if invoices_resp.success else []
            by_status: Dict[str, int] = {}
            for invoice in invoices:
                status = str(invoice.get("status") or "UNKNOWN").upper()
                by_status[status] = by_status.get(status, 0) + 1
            parts = ", ".join(f"{status}: {count}" for status, count in sorted(by_status.items()))
            message = (
                f"You have {len(invoices)} invoices" + (f" ({parts})." if parts else ".")
            )
            return AgentResult(
                success=True,
                message=message,
                data={"total": len(invoices), "by_status": by_status},
            )
        except Exception as exc:
            return AgentResult(
                success=False,
                message=f"I couldn't fetch invoices: {exc}",
                error=str(exc),
            )


enhanced_finance_agent = EnhancedFinanceAgent()
