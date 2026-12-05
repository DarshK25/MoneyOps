"""Task-understanding tests: every request becomes explicit requirements."""
from app.quality.models import RequirementKind
from app.quality.task_understanding import build_contract
from app.schemas.intents import Intent


FLAGSHIP = (
    "Show me my top five clients by revenue this quarter, compare them with last "
    "quarter, identify clients whose revenue has declined, and tell me what actions "
    "I should take."
)


def test_flagship_request_decomposes_into_verifyable_requirements():
    contract = build_contract(FLAGSHIP, intent=Intent.ANALYTICS_QUERY, org_id="org_1")

    kinds = [r.kind for r in contract.requirements]
    assert RequirementKind.RETRIEVE in kinds
    assert RequirementKind.COMPARE in kinds
    assert RequirementKind.IDENTIFY in kinds
    assert RequirementKind.RECOMMEND in kinds
    assert contract.metadata["expected_analysis"] == "client_revenue"
    assert contract.metadata["top_n"] == 5
    assert contract.metadata["period_hint"] == "current_quarter"
    assert len(contract.requirements) == 4


def test_simple_balance_query_requires_retrieval_only():
    contract = build_contract("What is my revenue this month?", org_id="org_1")
    kinds = [r.kind for r in contract.requirements]
    assert kinds == [RequirementKind.RETRIEVE]
    assert contract.metadata["expected_analysis"] is None


def test_create_invoice_requires_verified_execution():
    contract = build_contract(
        "Create an invoice for ABC Enterprises for Rs.45,000", org_id="org_1"
    )
    kinds = [r.kind for r in contract.requirements]
    assert kinds == [RequirementKind.EXECUTE]
    assert contract.metadata["mutating"] is True


def test_greeting_is_a_simple_response_requirement():
    contract = build_contract("hello", org_id="org_1")
    assert [r.kind for r in contract.requirements] == [RequirementKind.RESPOND]


def test_empty_message_requests_clarification():
    contract = build_contract("   ", org_id="org_1")
    assert [r.kind for r in contract.requirements] == [RequirementKind.CLARIFY]


def test_requirement_metadata_records_original_intent():
    contract = build_contract("List my overdue invoices", intent=Intent.INVOICE_QUERY, org_id="o")
    assert contract.intent == "INVOICE_QUERY"
    assert contract.metadata["mutating"] is False
