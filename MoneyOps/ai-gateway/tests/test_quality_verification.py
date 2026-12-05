"""Verification, evaluation, recovery and tracing behaviour."""
import json

from app.quality.models import (
    ToolStatus,
    VerificationStatus,
)
from app.quality.orchestrator import QualityPipeline
from app.quality.redaction import redact
from app.quality.task_understanding import build_contract
from app.quality.trace import trace_store
from app.quality.verifier import (
    ExecutionVerifier,
    classify_operation,
    extract_record_ids,
)


FLAGSHIP = (
    "Show me my top five clients by revenue this quarter, compare them with last "
    "quarter, identify clients whose revenue has declined, and tell me what actions "
    "I should take."
)


def _full_output():
    return {
        "success": True,
        "operation": "client_revenue_analysis",
        "response": (
            "Top clients: ABC Enterprises Rs.1,50,000, Beta Traders Rs.80,000. "
            "Beta Traders declined from Rs.1,00,000 to Rs.80,000."
        ),
        "top_clients": [
            {"client": "ABC Enterprises", "current_revenue": 150000, "previous_revenue": 100000},
            {"client": "Beta Traders", "current_revenue": 80000, "previous_revenue": 100000},
        ],
        "declining_clients": [{"client": "Beta Traders", "delta": -20000}],
        "recommendations": [{"action": "Follow up with Beta Traders"}],
        "capabilities": {
            "retrieved": True,
            "compared": True,
            "identified_declining": True,
            "recommendations": True,
        },
    }


def test_full_client_revenue_contract_is_verified():
    pipeline = QualityPipeline()
    contract = build_contract(FLAGSHIP, org_id="org_1")
    record = pipeline.record_from_output(contract, "finance_executor", _full_output())

    final = pipeline.finalize(
        contract=contract,
        records=[record],
        message=(
            "Top clients this quarter: ABC Enterprises Rs.1,50,000 and Beta Traders "
            "Rs.80,000. Beta Traders declined from Rs.1,00,000 to Rs.80,000. "
            "Recommended action: follow up with Beta Traders."
        ),
        primary_output=_full_output(),
    )

    quality = final["quality"]
    assert quality["verification_status"] == VerificationStatus.VERIFIED.value
    assert quality["completeness"] == 1.0
    assert quality["evaluation"]["blocking_issues"] == []
    assert quality["requirements"][1]["evidence"] == ["Analysis capability 'compared' confirmed"]
    assert all(r["status"] == "completed" for r in quality["requirements"])


def test_false_success_is_blocking_and_rewritten_honestly():
    pipeline = QualityPipeline()
    contract = build_contract(
        "Create an invoice for ABC Enterprises for Rs.45,000", org_id="org_1"
    )
    output = {
        "success": True,
        "operation": "invoice_created",
        "response": "Invoice created successfully.",
    }
    record = pipeline.record_from_output(contract, "finance_executor", output)

    final = pipeline.finalize(
        contract=contract,
        records=[record],
        message="Your invoice has been generated successfully!",
        primary_output=output,
    )

    quality = final["quality"]
    assert quality["verification_status"] == VerificationStatus.FAILED.value
    assert quality["evaluation"]["blocking_issues"]
    assert quality["response_rewritten"] is True
    assert "successfully" not in final["message"].lower()
    assert "not able to verify" in final["message"].lower()
    assert "could not complete" in final["message"].lower()


def test_missing_org_scope_blocks_business_data_request():
    pipeline = QualityPipeline()
    contract = build_contract("Show me my overdue invoices", org_id="")
    output = {"success": True, "operation": "invoice_query", "response": "3 overdue invoices"}
    record = pipeline.record_from_output(contract, "finance_executor", output)

    final = pipeline.finalize(
        contract=contract,
        records=[record],
        message="You have 3 overdue invoices.",
        primary_output=output,
    )

    quality = final["quality"]
    assert quality["verification_status"] == VerificationStatus.FAILED.value
    blocking = [i for i in quality["evaluation"]["blocking_issues"] if "scoped" in i]
    assert blocking
    assert "couldn't fully verify" in final["message"].lower()


def test_partial_result_lists_what_could_not_be_completed():
    pipeline = QualityPipeline()
    contract = build_contract(
        "Show my top clients by revenue this quarter and compare with last quarter",
        org_id="org_1",
    )
    output = {
        "success": True,
        "operation": "client_revenue_analysis",
        "response": "I could not compute a period-over-period comparison.",
        "top_clients": [{"client": "ABC", "current_revenue": 100}],
        "recommendations": [{"action": "Backfill invoice dates"}],
        "capabilities": {
            "retrieved": True,
            "compared": False,
            "identified_declining": False,
            "recommendations": True,
        },
    }
    record = pipeline.record_from_output(contract, "finance_executor", output)

    final = pipeline.finalize(
        contract=contract,
        records=[record],
        message="I found your top clients but could not compute a comparison.",
        primary_output=output,
    )

    quality = final["quality"]
    assert quality["verification_status"] == VerificationStatus.PARTIAL.value
    assert 0 < quality["completeness"] < 1
    assert quality["evaluation"]["blocking_issues"] == []
    assert "what i could not complete" in final["message"].lower()
    assert quality["response_rewritten"] is True


def test_ungrounded_monetary_figure_is_flagged():
    pipeline = QualityPipeline()
    contract = build_contract("What is my revenue this month?", org_id="org_1")
    output = {
        "success": True,
        "operation": "balance_check",
        "response": "Revenue is Rs.9,99,999 this month.",
    }
    record = pipeline.record_from_output(contract, "finance_executor", output)

    final = pipeline.finalize(
        contract=contract,
        records=[record],
        message="Revenue is Rs.9,99,999 this month.",
        primary_output=output,
    )

    groundedness = next(
        finding
        for finding in final["quality"]["evaluation"]["findings"]
        if finding["dimension"] == "factual_groundedness"
    )
    assert groundedness["passed"] is False
    assert final["quality"]["evaluation"]["suggestions"]


def test_recovery_only_for_transient_read_only_failures():
    pipeline = QualityPipeline()

    read_only_contract = build_contract("Show my revenue this month", org_id="org_1")
    read_only_record = pipeline.record_from_output(
        read_only_contract,
        "finance_executor",
        {"success": False, "operation": "execution_error"},
    )
    assert pipeline.should_recover(
        read_only_contract, [read_only_record], {"success": False, "operation": "execution_error"}
    )

    mutation_contract = build_contract("Create an invoice for ABC for Rs.1000", org_id="org_1")
    mutation_record = pipeline.record_from_output(
        mutation_contract,
        "finance_executor",
        {"success": False, "operation": "execution_error"},
    )
    assert not pipeline.should_recover(
        mutation_contract, [mutation_record], {"success": False, "operation": "execution_error"}
    )

    deterministic_failure = pipeline.record_from_output(
        read_only_contract, "finance_executor", {"success": False, "operation": "not_found"}
    )
    assert not pipeline.should_recover(
        read_only_contract, [deterministic_failure], {"success": False, "operation": "not_found"}
    )


def test_verifier_marks_unpersisted_mutation_as_blocking():
    verifier = ExecutionVerifier()
    contract = build_contract("Record a payment of Rs.5000 from ABC", org_id="org_1")
    record = _record(contract, action="payment_recorded", read_only=False, record_ids=[])

    result = verifier.verify(contract, [record], {"success": True})

    assert result.status == VerificationStatus.FAILED
    assert result.blocked is True
    assert any(c.name == "execution_persisted" for c in result.checks)


def _record(contract, action, read_only, record_ids):
    from app.quality.models import ToolExecutionRecord

    return ToolExecutionRecord(
        tool="finance_executor",
        action=action,
        status=ToolStatus.SUCCEEDED,
        read_only=read_only,
        record_ids=record_ids,
    )


def test_field_helpers():
    assert classify_operation("client_revenue_analysis") is True
    assert classify_operation("invoice_created") is False
    assert classify_operation("create invoice") is False
    assert extract_record_ids({"invoice_id": "inv_1", "id": "inv_1", "client_id": None}) == ["inv_1"]


def test_trace_capture_redacts_and_lists_events():
    pipeline = QualityPipeline()
    contract = pipeline.start("Show my top clients by revenue", None, "org_trace", "user_trace")
    output = {
        "success": True,
        "operation": "client_revenue_analysis",
        "response": "Top client ABC",
        "capabilities": {"retrieved": True},
    }
    record = pipeline.record_from_output(contract, "finance_executor", output)
    pipeline.finalize(contract, [record], "Top client ABC", output)

    trace = trace_store.get(contract.task_id)
    assert trace is not None
    stages = [event.stage for event in trace.events]
    assert "intent" in stages
    assert "execution" in stages
    assert "verification" in stages
    assert "evaluation" in stages
    assert "response" in stages
    serialized = json.dumps(trace.to_dict())
    assert "secret" not in serialized.lower()


def test_redaction_masks_secrets_and_truncates():
    redacted = redact(
        {
            "api_key": "sk-123",
            "nested": {"password": "hunter2", "authorization": "Bearer x"},
            "ok": "visible",
            "long": "a" * 600,
        }
    )
    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["nested"]["password"] == "[REDACTED]"
    assert redacted["nested"]["authorization"] == "[REDACTED]"
    assert redacted["ok"] == "visible"
    assert redacted["long"].endswith("...[truncated]")
