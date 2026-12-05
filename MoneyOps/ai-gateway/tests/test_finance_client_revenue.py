"""Deterministic client-revenue analytics tests (grounded calculations)."""
from datetime import date

from app.agents.finance_analytics import (
    analyze_client_revenue,
    compute_periods,
    detect_period_hint,
    detect_top_n,
    format_inr,
    render_analysis,
)


AS_OF = date(2026, 11, 15)

INVOICES = [
    # current quarter (Q4 2026)
    {"clientName": "ABC Enterprises", "totalAmount": 120000, "createdAt": "2026-10-05", "status": "PAID"},
    {"clientName": "ABC Enterprises", "totalAmount": 30000, "createdAt": "2026-11-01", "status": "SENT"},
    {"clientName": "Beta Traders", "totalAmount": 80000, "createdAt": "2026-10-10", "status": "PAID"},
    {"clientName": "Gamma LLP", "totalAmount": 50000, "createdAt": "2026-11-02", "status": "SENT"},
    # previous quarter (Q3 2026)
    {"clientName": "ABC Enterprises", "totalAmount": 100000, "createdAt": "2026-08-01", "status": "PAID"},
    {"clientName": "Beta Traders", "totalAmount": 100000, "createdAt": "2026-08-15", "status": "PAID"},
    {"clientName": "Delta Corp", "totalAmount": 90000, "createdAt": "2026-09-01", "status": "PAID"},
    {"clientName": "Epsilon Co", "totalAmount": 40000, "createdAt": "2026-07-10", "status": "PAID"},
    # excluded / undated
    {"clientName": "Should Not Count", "totalAmount": 500000, "createdAt": "2026-10-01", "status": "DRAFT"},
    {"clientName": "Undated Co", "totalAmount": 10000, "status": "SENT"},
]


def test_detect_helpers():
    assert detect_top_n("top five clients by revenue") == 5
    assert detect_top_n("show me the top 3 customers") == 3
    assert detect_period_hint("this quarter vs last quarter") == "current_quarter"
    assert detect_period_hint("previous month") == "previous_month"


def test_periods_are_quarter_based():
    current, previous = compute_periods("current_quarter", as_of=AS_OF)
    assert current.start == date(2026, 10, 1)
    assert current.end == AS_OF
    assert previous.start == date(2026, 7, 1)
    assert previous.end == date(2026, 9, 30)


def test_analysis_computes_grounded_totals_and_deltas():
    result = analyze_client_revenue(
        INVOICES, period_hint="current_quarter", top_n=3, as_of=AS_OF
    )

    assert result["capabilities"] == {
        "retrieved": True,
        "compared": True,
        "identified_declining": True,
        "recommendations": True,
    }

    totals = result["totals"]
    assert totals["current_revenue"] == 280000
    assert totals["previous_revenue"] == 330000
    assert totals["delta"] == -50000

    top = {row["client"]: row for row in result["top_clients"]}
    assert top["ABC Enterprises"]["current_revenue"] == 150000
    assert top["ABC Enterprises"]["delta"] == 50000
    assert top["ABC Enterprises"]["delta_pct"] == 50.0
    assert top["Beta Traders"]["delta"] == -20000
    assert len(result["top_clients"]) == 3

    declining = [row["client"] for row in result["declining_clients"]]
    assert declining[:3] == ["Delta Corp", "Epsilon Co", "Beta Traders"]

    recs = [rec["action"] for rec in result["recommendations"]]
    assert any("Delta Corp" in action for action in recs)
    assert any("Total revenue is down" in rec["reason"] for rec in result["recommendations"])

    dq = result["data_quality"]
    assert dq["excluded_invoices"] == 1
    assert dq["undated_invoices"] == 1
    assert dq["invoices_considered"] == 8


def test_analysis_is_honest_when_previous_period_missing():
    only_current = [i for i in INVOICES if i.get("createdAt", "") >= "2026-10-01"]
    result = analyze_client_revenue(
        only_current, period_hint="current_quarter", top_n=5, as_of=AS_OF
    )
    assert result["capabilities"]["retrieved"] is True
    assert result["capabilities"]["compared"] is False
    assert result["declining_clients"] == []


def test_render_is_data_rich_and_never_invents_comparison():
    result = analyze_client_revenue(
        INVOICES, period_hint="current_quarter", top_n=3, as_of=AS_OF
    )
    text = render_analysis(result, top_n=3)
    assert "Top 3 clients" in text
    assert "ABC Enterprises" in text
    assert "Recommended actions" in text
    assert "Total revenue is down" in text
    assert "invoices" in text.lower()


def test_format_inr_uses_indian_grouping():
    assert format_inr(150000) == "Rs.1,50,000"
    assert format_inr(12345678) == "Rs.1,23,45,678"
    assert format_inr(0) == "Rs.0"
