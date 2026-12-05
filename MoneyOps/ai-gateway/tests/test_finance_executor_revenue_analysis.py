"""FinanceExecutor integration: the flagship request is actually fulfilled."""

import pytest

from app.agents.base_executor import AgentRole, ExecutionState, FinanceExecutor
from app.agents.finance_analytics import analyze_client_revenue


class FakeBackendResponse:
    def __init__(self, data, success=True, error=None):
        self.data = data
        self.success = success
        self.error = error
        self.status_code = 200


class FakeBackend:
    def __init__(self, invoices):
        self.invoices = invoices

    async def _request(self, method, path, org_id=None, user_id=None, **kwargs):
        if path == "/api/invoices":
            return FakeBackendResponse(self.invoices)
        return FakeBackendResponse(None, success=False, error="not found")

    async def get_finance_metrics(self, business_id, org_id, user_id=None):
        return FakeBackendResponse({"revenue": 0, "expenses": 0, "netProfit": 0})


INVOICES = [
    {"clientName": "ABC Enterprises", "totalAmount": 120000, "createdAt": "2026-10-05", "status": "PAID"},
    {"clientName": "ABC Enterprises", "totalAmount": 30000, "createdAt": "2026-11-01", "status": "SENT"},
    {"clientName": "Beta Traders", "totalAmount": 80000, "createdAt": "2026-10-10", "status": "PAID"},
    {"clientName": "Beta Traders", "totalAmount": 100000, "createdAt": "2026-08-15", "status": "PAID"},
    {"clientName": "Delta Corp", "totalAmount": 90000, "createdAt": "2026-09-01", "status": "PAID"},
]


def _executor(invoices):
    executor = FinanceExecutor.__new__(FinanceExecutor)
    executor.name = "finance_executor"
    executor.role = AgentRole.FINANCE_OPS
    executor.backend = FakeBackend(invoices)
    return executor


def test_classify_flagship_request_as_client_revenue_analysis():
    executor = _executor(INVOICES)
    request = (
        "show me my top five clients by revenue this quarter, compare them with last "
        "quarter, identify clients whose revenue has declined, and tell me what actions "
        "i should take."
    )
    assert executor._classify_action(request) == "client revenue analysis"


def test_classify_does_not_hijack_invoice_creation():
    executor = _executor(INVOICES)
    assert executor._classify_action("create an invoice for a client for 45000") == "create invoice"
    assert executor._classify_action("record a payment from ABC") == "record payment"


@pytest.mark.asyncio
async def test_client_revenue_analysis_handler_returns_grounded_structured_data():
    executor = _executor(INVOICES)
    state = ExecutionState(
        user_request=(
            "show me my top five clients by revenue this quarter, compare them with last "
            "quarter, identify clients whose revenue has declined, and tell me what actions "
            "i should take."
        ),
        org_id="org_1",
        user_id="user_1",
    )

    result = await executor._client_revenue_analysis(state)

    assert result["success"] is True
    assert result["operation"] == "client_revenue_analysis"
    assert result["capabilities"]["retrieved"] is True
    assert result["capabilities"]["compared"] is True
    assert result["top_clients"][0]["client"] == "ABC Enterprises"
    assert result["declining_clients"]
    assert result["recommendations"]
    assert "clients by current-period revenue" in result["response"]
    assert "Recommended actions" in result["response"]
    # shared context enables later agents to reuse the analysis
    assert "finance_executor:client_revenue_analysis" in state.shared_memory


@pytest.mark.asyncio
async def test_client_revenue_analysis_handler_is_honest_without_data():
    executor = _executor([])
    state = ExecutionState(user_request="top clients by revenue this quarter", org_id="org_1")

    result = await executor._client_revenue_analysis(state)

    assert result["success"] is False
    assert "could not find any usable invoices" in result["response"].lower()


def test_analyzer_and_handler_agree_on_totals():
    from datetime import date

    analysis = analyze_client_revenue(
        INVOICES, period_hint="current_quarter", top_n=5, as_of=date(2026, 11, 15)
    )
    assert analysis["totals"]["current_revenue"] == 230000
    assert analysis["totals"]["previous_revenue"] == 190000
    assert analysis["totals"]["delta"] == 40000
