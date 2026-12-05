"""
Deterministic client-revenue analytics.

This is the grounded implementation behind requests such as:

    "Show me my top five clients by revenue this quarter, compare them with last
     quarter, identify clients whose revenue has declined, and tell me what
     actions I should take."

Everything here is computed from invoices. Recommendations are derived from the
computed deltas - no LLM is allowed to invent a number. When the data needed for
a comparison is missing, the result says so explicitly instead of fabricating it.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


EXCLUDED_STATUSES = {"DRAFT", "CANCELLED", "VOID", "DELETED", "REJECTED"}

_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}


def detect_top_n(text: str, default: int = 5) -> int:
    import re

    match = re.search(r"\btop\s+(\d+|" + "|".join(_NUMBER_WORDS) + r")\b", text or "", re.I)
    if match:
        token = match.group(1).lower()
        return int(token) if token.isdigit() else _NUMBER_WORDS.get(token, default)
    match = re.search(r"\b(\d+)\s+(?:clients?|customers?|accounts?)\b", text or "", re.I)
    if match:
        return int(match.group(1))
    return default


def detect_period_hint(text: str) -> Optional[str]:
    import re

    lowered = (text or "").lower()
    if re.search(r"\b(this|current)\s+quarter\b", lowered):
        return "current_quarter"
    if re.search(r"\b(last|previous|prior)\s+quarter\b", lowered):
        return "previous_quarter"
    if re.search(r"\b(this|current)\s+month\b", lowered):
        return "current_month"
    if re.search(r"\b(last|previous|prior)\s+month\b", lowered):
        return "previous_month"
    if re.search(r"\bquarter\b|\bq[1-4]\b", lowered):
        return "current_quarter"
    if re.search(r"\b(year|ytd|year to date)\b", lowered):
        return "current_year"
    if re.search(r"\bmonth\b", lowered):
        return "current_month"
    return None


@dataclass
class Period:
    label: str
    short_label: str
    start: date
    end: date

    def contains(self, value: date) -> bool:
        return self.start <= value <= self.end

    def to_dict(self) -> Dict[str, Any]:
        return {
            "label": self.label,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
        }


def _quarter_bounds(year: int, quarter: int) -> Tuple[date, date]:
    start_month = (quarter - 1) * 3 + 1
    start = date(year, start_month, 1)
    if quarter == 4:
        end = date(year, 12, 31)
    else:
        end = date(year, start_month + 3, 1) - timedelta(days=1)
    return start, end


def _safe_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        try:
            return datetime.utcfromtimestamp(float(value) / 1000.0).date()
        except (ValueError, OverflowError, OSError):
            return None
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%b %d, %Y"):
        try:
            return datetime.strptime(text[: len(fmt) + 4], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _invoice_date(invoice: Dict[str, Any]) -> Optional[date]:
    for key in ("createdAt", "issueDate", "invoiceDate", "date", "issuedAt", "created_at"):
        parsed = _safe_date(invoice.get(key))
        if parsed:
            return parsed
    return None


def _client_key(invoice: Dict[str, Any]) -> str:
    name = invoice.get("clientName") or invoice.get("client") or invoice.get("customerName")
    if isinstance(name, dict):
        name = name.get("name")
    if name:
        return str(name).strip()
    client_id = invoice.get("clientId") or invoice.get("client_id")
    return f"Client {client_id}" if client_id else "Unknown client"


def _amount(invoice: Dict[str, Any]) -> float:
    for key in ("totalAmount", "grandTotal", "total", "amount"):
        value = invoice.get(key)
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def compute_periods(period_hint: Optional[str], as_of: Optional[date] = None) -> Tuple[Period, Period]:
    """Return (current_period, previous_period) for a supported period hint."""
    today = as_of or date.today()
    hint = period_hint or "current_quarter"

    if hint in ("previous_quarter", "last_quarter"):
        quarter = (today.month - 1) // 3 + 1
        prev_year, prev_quarter = (today.year - 1, 4) if quarter == 1 else (today.year, quarter - 1)
        current_start, current_end = _quarter_bounds(prev_year, prev_quarter)
        p_year, p_quarter = (prev_year - 1, 4) if prev_quarter == 1 else (prev_year, prev_quarter - 1)
        previous_start, previous_end = _quarter_bounds(p_year, p_quarter)
        current = Period(
            label=f"Q{prev_quarter} {prev_year}",
            short_label=f"Q{prev_quarter} {prev_year}",
            start=current_start,
            end=current_end,
        )
        previous = Period(
            label=f"Q{p_quarter} {p_year}",
            short_label=f"Q{p_quarter} {p_year}",
            start=previous_start,
            end=previous_end,
        )
        return current, previous

    if hint in ("current_month", "previous_month"):
        if hint == "previous_month":
            first_this = today.replace(day=1)
            last_prev = first_this - timedelta(days=1)
            current = Period(
                label=last_prev.strftime("%B %Y"),
                short_label=last_prev.strftime("%b %Y"),
                start=last_prev.replace(day=1),
                end=last_prev,
            )
        else:
            current = Period(
                label=today.strftime("%B %Y"),
                short_label=today.strftime("%b %Y"),
                start=today.replace(day=1),
                end=today,
            )
        prev_anchor = current.start - timedelta(days=1)
        previous = Period(
            label=prev_anchor.strftime("%B %Y"),
            short_label=prev_anchor.strftime("%b %Y"),
            start=prev_anchor.replace(day=1),
            end=prev_anchor,
        )
        return current, previous

    if hint == "current_year":
        current = Period(
            label=f"Year to date {today.year}",
            short_label=f"YTD {today.year}",
            start=date(today.year, 1, 1),
            end=today,
        )
        previous = Period(
            label=f"Full year {today.year - 1}",
            short_label=str(today.year - 1),
            start=date(today.year - 1, 1, 1),
            end=date(today.year - 1, 12, 31),
        )
        return current, previous

    # default: current quarter vs previous quarter
    quarter = (today.month - 1) // 3 + 1
    start, _ = _quarter_bounds(today.year, quarter)
    current = Period(
        label=f"Q{quarter} {today.year} (quarter to date)",
        short_label=f"Q{quarter} {today.year}",
        start=start,
        end=today,
    )
    p_year, p_quarter = (today.year - 1, 4) if quarter == 1 else (today.year, quarter - 1)
    p_start, p_end = _quarter_bounds(p_year, p_quarter)
    previous = Period(
        label=f"Q{p_quarter} {p_year}",
        short_label=f"Q{p_quarter} {p_year}",
        start=p_start,
        end=p_end,
    )
    return current, previous


def format_inr(value: float) -> str:
    """Format a number using Indian digit grouping (1,23,456)."""
    try:
        amount = round(float(value))
    except (TypeError, ValueError):
        amount = 0
    sign = "-" if amount < 0 else ""
    digits = str(abs(amount))
    if len(digits) <= 3:
        grouped = digits
    else:
        head, tail = digits[:-3], digits[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        grouped = ",".join(parts) + "," + tail
    return f"{sign}Rs.{grouped}"


def _pct(delta: float, base: float) -> Optional[float]:
    if base == 0:
        return None
    return (delta / base) * 100.0


def analyze_client_revenue(
    invoices: List[Dict[str, Any]],
    period_hint: Optional[str] = None,
    top_n: int = 5,
    as_of: Optional[date] = None,
) -> Dict[str, Any]:
    """Compute a fully grounded client-revenue comparison."""
    current, previous = compute_periods(period_hint, as_of=as_of)

    current_by_client: Dict[str, float] = {}
    previous_by_client: Dict[str, float] = {}
    excluded = 0
    undated = 0
    considered = 0

    for invoice in invoices or []:
        if not isinstance(invoice, dict):
            continue
        status = str(invoice.get("status") or "").upper()
        if status in EXCLUDED_STATUSES:
            excluded += 1
            continue
        issued = _invoice_date(invoice)
        if issued is None:
            undated += 1
            continue
        considered += 1
        client = _client_key(invoice)
        amount = _amount(invoice)
        if current.contains(issued):
            current_by_client[client] = current_by_client.get(client, 0.0) + amount
        elif previous.contains(issued):
            previous_by_client[client] = previous_by_client.get(client, 0.0) + amount

    clients = set(current_by_client) | set(previous_by_client)
    rows: List[Dict[str, Any]] = []
    for client in clients:
        cur = current_by_client.get(client, 0.0)
        prev = previous_by_client.get(client, 0.0)
        delta = cur - prev
        rows.append(
            {
                "client": client,
                "current_revenue": cur,
                "previous_revenue": prev,
                "delta": delta,
                "delta_pct": _pct(delta, prev),
                "is_new": prev == 0 and cur > 0,
                "is_lost": cur == 0 and prev > 0,
            }
        )

    ranked = sorted(rows, key=lambda r: r["current_revenue"], reverse=True)
    top_clients = []
    for index, row in enumerate(ranked[: max(top_n, 0)], start=1):
        item = dict(row)
        item["rank"] = index
        top_clients.append(item)

    declining = sorted(
        [r for r in rows if r["delta"] < 0],
        key=lambda r: r["delta"],
    )
    growing = sorted(
        [r for r in rows if r["delta"] > 0],
        key=lambda r: r["delta"],
        reverse=True,
    )

    current_total = sum(current_by_client.values())
    previous_total = sum(previous_by_client.values())
    total_delta = current_total - previous_total

    compared = bool(current_by_client) and bool(previous_by_client)
    retrieved = considered > 0

    current_count = len(current_by_client)
    previous_count = len(previous_by_client)
    concentrated_share = (
        (top_clients[0]["current_revenue"] / current_total * 100.0)
        if top_clients and current_total > 0
        else 0.0
    )

    recommendations: List[Dict[str, Any]] = []
    if compared:
        for row in declining[:3]:
            pct = row.get("delta_pct")
            if row["is_lost"]:
                action = (
                    f"Contact {row['client']} immediately: they generated "
                    f"{format_inr(row['previous_revenue'])} last period and nothing this period."
                )
                priority = "high"
            else:
                action = (
                    f"Follow up with {row['client']}: revenue fell from "
                    f"{format_inr(row['previous_revenue'])} to {format_inr(row['current_revenue'])} "
                    f"({pct:.1f}%). Confirm upcoming orders and outstanding invoices."
                )
                priority = "high" if (pct is not None and pct <= -30) else "medium"
            recommendations.append(
                {
                    "action": action,
                    "reason": f"Revenue decline of {format_inr(abs(row['delta']))}",
                    "client": row["client"],
                    "priority": priority,
                }
            )

        if total_delta < 0:
            pct = _pct(total_delta, previous_total)
            recommendations.append(
                {
                    "action": (
                        "Review the sales pipeline for the affected accounts and set a collection "
                        "follow-up cadence for overdue invoices."
                    ),
                    "reason": (
                        f"Total revenue is down {format_inr(abs(total_delta))}"
                        + (f" ({pct:.1f}%)" if pct is not None else "")
                    ),
                    "priority": "high",
                }
            )
        if concentrated_share >= 40:
            recommendations.append(
                {
                    "action": (
                        f"Reduce concentration risk: {top_clients[0]['client']} is "
                        f"{concentrated_share:.0f}% of this period's revenue."
                    ),
                    "reason": "Single-client concentration above 40%",
                    "priority": "medium",
                }
            )
        if not declining:
            recommendations.append(
                {
                    "action": (
                        "No client-level declines were detected. Protect the top accounts with "
                        "regular check-ins and ask for referrals or upsell conversations."
                    ),
                    "reason": "All comparable clients held or grew revenue",
                    "priority": "low",
                }
            )
    else:
        recommendations.append(
            {
                "action": (
                    "Record invoice dates and issue invoices consistently so period-over-period "
                    "comparisons can be produced."
                ),
                "reason": "A full previous-period comparison is not available in the current records",
                "priority": "medium",
            }
        )

    if undated > 0:
        recommendations.append(
            {
                "action": (
                    f"Backfill invoice dates for {undated} invoice(s) that could not be assigned "
                    "to a period; they are excluded from this analysis."
                ),
                "reason": "Missing invoice dates reduce the accuracy of period comparisons",
                "priority": "low",
            }
        )

    assumptions = [
        "Revenue is the invoice total (totalAmount) excluding DRAFT/CANCELLED/VOID invoices.",
        "Invoices are assigned to the period of their creation/issue date.",
        "The current period is measured to today's date; the previous period is complete.",
    ]

    capabilities = {
        "retrieved": retrieved,
        "compared": compared,
        "identified_declining": compared,
        "recommendations": len(recommendations) > 0,
    }

    return {
        "analysis_type": "client_revenue",
        "as_of": (as_of or date.today()).isoformat(),
        "periods": {"current": current.to_dict(), "previous": previous.to_dict()},
        "top_clients": top_clients,
        "declining_clients": declining[: max(top_n, 10)],
        "growing_clients": growing[: max(top_n, 10)],
        "totals": {
            "current_revenue": current_total,
            "previous_revenue": previous_total,
            "delta": total_delta,
            "delta_pct": _pct(total_delta, previous_total),
        },
        "client_counts": {"current": current_count, "previous": previous_count},
        "concentration": {"top_client_share_pct": round(concentrated_share, 2)},
        "recommendations": recommendations[:6],
        "assumptions": assumptions,
        "data_quality": {
            "invoices_considered": considered,
            "excluded_invoices": excluded,
            "undated_invoices": undated,
        },
        "capabilities": capabilities,
    }


def _format_client_line(row: Dict[str, Any]) -> str:
    if row.get("is_new"):
        change = "new this period"
    elif row.get("is_lost"):
        change = "no revenue this period"
    else:
        pct = row.get("delta_pct")
        change = f"{pct:+.1f}% vs previous" if pct is not None else "no previous revenue"
    return (
        f"{row.get('rank', '-')}. {row['client']} - {format_inr(row['current_revenue'])} "
        f"({change})"
    )


def render_analysis(result: Dict[str, Any], top_n: int = 5) -> str:
    """Render a factual, data-rich natural-language response."""
    periods = result.get("periods", {})
    current = periods.get("current", {})
    previous = periods.get("previous", {})
    dq = result.get("data_quality", {})
    caps = result.get("capabilities", {})

    if not caps.get("retrieved"):
        return (
            "I could not find any usable invoices for the requested period, so I cannot produce "
            "a revenue analysis. Please check that invoices exist and have issue dates recorded."
        )

    lines: List[str] = []
    lines.append(
        f"Client revenue analysis: {current.get('label', 'current period')} vs "
        f"{previous.get('label', 'previous period')}."
    )

    top_clients = result.get("top_clients", [])
    if top_clients:
        lines.append("")
        lines.append(f"Top {min(top_n, len(top_clients))} clients by current-period revenue:")
        for row in top_clients[:top_n]:
            lines.append(_format_client_line(row))

    totals = result.get("totals", {})
    if caps.get("compared"):
        pct = totals.get("delta_pct")
        direction = "up" if totals.get("delta", 0) >= 0 else "down"
        pct_text = f" ({abs(pct):.1f}%)" if pct is not None else ""
        lines.append("")
        lines.append(
            f"Total revenue is {direction} {format_inr(abs(totals.get('delta', 0)))}{pct_text}: "
            f"{format_inr(totals.get('previous_revenue', 0))} -> "
            f"{format_inr(totals.get('current_revenue', 0))}."
        )

        declining = result.get("declining_clients", [])
        lines.append("")
        if declining:
            lines.append(f"Clients whose revenue declined ({len(declining)}):")
            for row in declining[:top_n]:
                if row.get("is_lost"):
                    detail = (
                        f"{row['client']} - {format_inr(row['previous_revenue'])} previous, "
                        "nothing this period"
                    )
                else:
                    pct = row.get("delta_pct")
                    pct_text = f"{pct:+.1f}%" if pct is not None else "down"
                    detail = (
                        f"{row['client']} - {format_inr(row['previous_revenue'])} -> "
                        f"{format_inr(row['current_revenue'])} ({pct_text})"
                    )
                lines.append(f"- {detail}")
        else:
            lines.append("No client-level revenue declines were detected among comparable clients.")
    else:
        lines.append("")
        lines.append(
            "I could not compute a period-over-period comparison because at least one of the "
            "periods has no dated invoices. The top-client ranking above is still based on the "
            "invoices that do have dates."
        )

    recommendations = result.get("recommendations", [])
    if recommendations:
        lines.append("")
        lines.append("Recommended actions:")
        for rec in recommendations[:5]:
            lines.append(f"- [{rec.get('priority', 'low').upper()}] {rec.get('action')}")

    lines.append("")
    lines.append(
        f"Based on {dq.get('invoices_considered', 0)} invoices"
        + (f"; {dq.get('excluded_invoices', 0)} draft/cancelled excluded" if dq.get("excluded_invoices") else "")
        + (f"; {dq.get('undated_invoices', 0)} undated excluded" if dq.get("undated_invoices") else "")
        + "."
    )

    return "\n".join(lines)
