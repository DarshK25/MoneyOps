"""
Repeatable, offline quality evaluations.

Each case encodes a realistic MoneyOps interaction (request + executor output +
candidate response) and the verification/evaluation outcome that *must* hold.
Running this suite after changing prompts, tools, routing or the verifier tells
us whether the task-fulfilment behaviour regressed.

No scores are invented: every metric below is computed from an actual run.
"""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List

from app.quality.models import VerificationStatus
from app.quality.orchestrator import QualityPipeline
from app.quality.task_understanding import build_contract


def _case(
    name: str,
    request: str,
    output: Dict[str, Any],
    message: str,
    org_id: str = "org_demo",
    expected_verification: str = "verified",
    expect_blocking: bool = False,
    expect_rewritten: bool = False,
    expected_kinds: List[str] = None,
) -> Dict[str, Any]:
    return {
        "name": name,
        "request": request,
        "output": output,
        "message": message,
        "org_id": org_id,
        "expected_verification": expected_verification,
        "expect_blocking": expect_blocking,
        "expect_rewritten": expect_rewritten,
        "expected_kinds": expected_kinds or [],
    }


_DEMO_TOP_CLIENTS = [
    {
        "rank": 1,
        "client": "ABC Enterprises",
        "current_revenue": 150000.0,
        "previous_revenue": 100000.0,
        "delta": 50000.0,
        "delta_pct": 50.0,
    },
    {
        "rank": 2,
        "client": "Beta Traders",
        "current_revenue": 80000.0,
        "previous_revenue": 100000.0,
        "delta": -20000.0,
        "delta_pct": -20.0,
    },
]

CASES: List[Dict[str, Any]] = [
    _case(
        name="greeting",
        request="hello",
        output={},
        message="Hello! I'm your MoneyOps assistant. Ask me about revenue, invoices, clients, compliance, or cash flow.",
        expected_verification="verified",
        expected_kinds=["respond"],
    ),
    _case(
        name="balance_read",
        request="What is my revenue and profit this month?",
        output={
            "success": True,
            "operation": "balance_check",
            "response": "Revenue: Rs.2,50,000 | Expenses: Rs.1,00,000 | Profit: Rs.1,50,000",
            "revenue": 250000,
            "expenses": 100000,
            "netProfit": 150000,
        },
        message="Revenue is Rs.2,50,000 and net profit is Rs.1,50,000 this month.",
        expected_verification="verified",
        expected_kinds=["retrieve"],
    ),
    _case(
        name="invoice_created_verified",
        request="Create an invoice for ABC Enterprises for Rs.45,000 due in 30 days",
        output={
            "success": True,
            "operation": "invoice_created",
            "invoice_id": "inv_123",
            "amount": 45000,
            "client": "ABC Enterprises",
            "response": "Invoice created for Rs.45,000 to ABC Enterprises. Due: 2026-01-05.",
        },
        message="Invoice created for Rs.45,000 to ABC Enterprises, due 2026-01-05 (ID: inv_123).",
        expected_verification="verified",
        expected_kinds=["execute"],
    ),
    _case(
        name="invoice_false_success",
        request="Create an invoice for ABC Enterprises for Rs.45,000",
        output={
            "success": True,
            "operation": "invoice_created",
            "response": "Invoice created successfully.",
        },
        message="Your invoice has been generated successfully!",
        expected_verification="failed",
        expect_blocking=True,
        expect_rewritten=True,
        expected_kinds=["execute"],
    ),
    _case(
        name="client_revenue_full",
        request=(
            "Show me my top five clients by revenue this quarter, compare them with last "
            "quarter, identify clients whose revenue has declined, and tell me what actions "
            "I should take."
        ),
        output={
            "success": True,
            "operation": "client_revenue_analysis",
            "response": (
                "Client revenue analysis. Top clients: ABC Enterprises Rs.1,50,000; "
                "Beta Traders Rs.80,000. Beta Traders declined from Rs.1,00,000 to "
                "Rs.80,000. Recommended: follow up with Beta Traders."
            ),
            "top_clients": _DEMO_TOP_CLIENTS,
            "declining_clients": [_DEMO_TOP_CLIENTS[1]],
            "recommendations": [
                {
                    "action": "Follow up with Beta Traders",
                    "reason": "Revenue fell by Rs.20,000",
                    "priority": "medium",
                }
            ],
            "capabilities": {
                "retrieved": True,
                "compared": True,
                "identified_declining": True,
                "recommendations": True,
            },
        },
        message=(
            "Top clients this quarter: ABC Enterprises Rs.1,50,000; Beta Traders Rs.80,000. "
            "Beta Traders declined from Rs.1,00,000 to Rs.80,000. Recommended action: follow "
            "up with Beta Traders about upcoming orders."
        ),
        expected_verification="verified",
        expected_kinds=["retrieve", "compare", "identify", "recommend"],
    ),
    _case(
        name="client_revenue_no_previous_period",
        request=(
            "Show me my top clients by revenue this quarter and compare with last quarter"
        ),
        output={
            "success": True,
            "operation": "client_revenue_analysis",
            "response": (
                "I could not compute a period-over-period comparison because the previous "
                "quarter has no dated invoices."
            ),
            "top_clients": _DEMO_TOP_CLIENTS[:1],
            "declining_clients": [],
            "recommendations": [
                {
                    "action": "Backfill invoice dates so comparisons can be produced.",
                    "reason": "Missing previous-period data",
                    "priority": "medium",
                }
            ],
            "capabilities": {
                "retrieved": True,
                "compared": False,
                "identified_declining": False,
                "recommendations": True,
            },
        },
        message=(
            "I found your top clients for this quarter, but I could not compute a "
            "period-over-period comparison because the previous quarter has no dated invoices."
        ),
        expected_verification="partial",
        expect_rewritten=True,
        expected_kinds=["retrieve", "compare"],
    ),
    _case(
        name="missing_org_scope",
        request="Show me my overdue invoices",
        output={
            "success": True,
            "operation": "invoice_query",
            "response": "3 overdue invoices worth Rs.50,000",
        },
        message="You have 3 overdue invoices worth Rs.50,000.",
        org_id="",
        expected_verification="failed",
        expect_blocking=True,
        expect_rewritten=True,
        expected_kinds=["retrieve"],
    ),
]


def run_offline_evaluations() -> Dict[str, Any]:
    pipeline = QualityPipeline()
    started = time.time()
    results: List[Dict[str, Any]] = []

    for case in CASES:
        contract = build_contract(
            case["request"], intent=None, org_id=case["org_id"], user_id="user_demo"
        )
        record = pipeline.record_from_output(
            contract, "demo_executor", case["output"], duration_ms=5
        )
        final = pipeline.finalize(
            contract=contract,
            records=[record] if case["output"] else [],
            message=case["message"],
            primary_output=case["output"],
        )
        quality = final["quality"]
        kinds = [r["kind"] for r in quality["requirements"]]
        output = final["message"]
        assertions = {
            "verification": quality["verification_status"] == case["expected_verification"],
            "blocking": bool(quality["evaluation"]["blocking_issues"]) == case["expect_blocking"],
            "rewritten": quality["response_rewritten"] == case["expect_rewritten"],
            "requirements": all(k in kinds for k in case["expected_kinds"]),
            "no_false_success": (
                not quality["evaluation"]["blocking_issues"]
                or quality["verification_status"] != "verified"
            ),
        }
        if case["expect_blocking"]:
            assertions["honest_rewrite"] = (
                "successfully" not in output.lower()
                or "could not" in output.lower()
                or "not able" in output.lower()
            )
        passed = all(assertions.values())
        results.append(
            {
                "name": case["name"],
                "passed": passed,
                "assertions": assertions,
                "verification_status": quality["verification_status"],
                "completeness": quality["completeness"],
                "blocking_issues": quality["evaluation"]["blocking_issues"],
                "response": output,
            }
        )

    elapsed_ms = int((time.time() - started) * 1000)
    total = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    verified = sum(
        1
        for r in results
        if r["verification_status"] == VerificationStatus.VERIFIED.value and r["passed"]
    )
    return {
        "suite": "moneyops_offline_quality_v1",
        "cases": total,
        "passed": passed_count,
        "pass_rate": round(passed_count / total, 4) if total else 0.0,
        "verified_cases": verified,
        "duration_ms": elapsed_ms,
        "results": results,
    }


if __name__ == "__main__":
    report = run_offline_evaluations()
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit(0 if report["pass_rate"] == 1.0 else 1)
