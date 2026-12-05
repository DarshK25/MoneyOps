"""Enhanced finance agent: real, grounded finance handlers (no placeholders)."""
from types import SimpleNamespace

import pytest

from app.agents.enhanced_finance_agent import AgentResult, EnhancedFinanceAgent
from app.schemas.intents import AgentType


class FakeResponse:
    def __init__(self, data=None, success=True):
        self.data = data
        self.success = success


class FakeBackend:
    def __init__(self, invoices=None, metrics=None):
        self.invoices = invoices or []
        self.metrics = metrics or {"revenue": 0, "expenses": 0, "netProfit": 0}

    async def _request(self, method, path, org_id=None, user_id=None, **kwargs):
        if path == "/api/invoices":
            return FakeResponse(self.invoices)
        return FakeResponse(None, success=False)

    async def get_finance_metrics(self, business_id, org_id, user_id=None):
        return FakeResponse(self.metrics)


class FakeContextProvider:
    def __init__(self, health=None):
        self.health = health

    async def get_health(self, org_id):
        return self.health


INVOICES = [
    {"clientName": "ABC", "totalAmount": 100000, "createdAt": "2026-08-10", "status": "PAID"},
    {"clientName": "Beta", "totalAmount": 120000, "createdAt": "2026-09-12", "status": "PAID"},
    {
        "clientName": "ABC",
        "totalAmount": 70000,
        "createdAt": "2026-09-20",
        "status": "OVERDUE",
        "dueDate": "2026-10-20",
    },
    {
        "clientName": "Gamma",
        "totalAmount": 30000,
        "createdAt": "2026-09-25",
        "status": "OVERDUE",
        "dueDate": "2026-11-25",
    },
    {"clientName": "Delta", "totalAmount": 50000, "createdAt": "2026-09-28", "status": "SENT"},
]


def _agent(invoices=None, metrics=None, health=None):
    agent = EnhancedFinanceAgent()
    agent._backend = FakeBackend(invoices, metrics)
    agent._context_provider = FakeContextProvider(health)
    return agent


def _context(org_id="org_1"):
    return SimpleNamespace(org_uuid=org_id, user_id="user_1")


@pytest.mark.asyncio
async def test_agent_result_shape_is_compatible_with_orchestrators():
    result = AgentResult(success=True, message="ok")
    assert result.agent_type == AgentType.FINANCE_AGENT
    assert result.ui_event is None
    assert result.data is None


@pytest.mark.asyncio
async def test_balance_check_uses_backend_metrics_and_overdue_invoices():
    agent = _agent(
        INVOICES, {"revenue": 250000, "expenses": 100000, "netProfit": 150000}
    )
    result = await agent.handle_balance_check(_context())

    assert result.success is True
    assert "Rs.2,50,000" in result.message
    assert "Rs.1,50,000" in result.message
    assert result.data["overdue_count"] == 2
    assert result.data["overdue_amount"] == 100000


@pytest.mark.asyncio
async def test_missing_org_is_refused_not_invented():
    agent = _agent()
    result = await agent.handle_balance_check(_context(org_id=""))
    assert result.success is False
    assert result.error == "missing_org_id"


@pytest.mark.asyncio
async def test_cash_flow_forecast_is_transparent_about_method():
    agent = _agent(INVOICES)
    result = await agent.handle_cash_flow_forecast(_context())

    assert result.success is True
    assert result.data["forecast_next_month"] == pytest.approx(499500, rel=1e-3)
    assert result.data["confidence"] == 0.6
    assert "not a guarantee" in result.message


@pytest.mark.asyncio
async def test_cash_flow_forecast_refuses_without_enough_history():
    one_month = [{"totalAmount": 50000, "createdAt": "2026-09-01", "status": "PAID"}]
    agent = _agent(one_month)
    result = await agent.handle_cash_flow_forecast(_context())

    assert result.success is True
    assert result.data["confidence"] == "insufficient_data"
    assert "fabricated" in result.message


@pytest.mark.asyncio
async def test_payment_analysis_ranks_overdue_clients():
    agent = _agent(INVOICES)
    result = await agent.handle_payment_analysis(_context())

    assert result.success is True
    assert result.data["overdue_count"] == 2
    assert result.data["overdue_amount"] == 100000
    assert result.data["by_client"][0]["client"] == "ABC"
    assert "Recommended action" in result.message


@pytest.mark.asyncio
async def test_invoice_query_reports_status_counts():
    agent = _agent(INVOICES)
    result = await agent.handle_invoice_query(_context())

    assert result.success is True
    assert result.data["total"] == 5
    assert result.data["by_status"]["OVERDUE"] == 2
    assert result.data["by_status"]["PAID"] == 2


@pytest.mark.asyncio
async def test_health_check_uses_context_provider():
    health = SimpleNamespace(
        health_score=78.0,
        revenue=250000,
        profit=150000,
        profit_margin=60.0,
        overdue_invoices=2,
        overdue_amount=100000,
        overdue_rate=40.0,
        risks=["Collections risk"],
        opportunities=["Follow up on overdue invoices"],
        to_dict=lambda: {"health_score": 78.0},
    )
    agent = _agent(INVOICES, health=health)
    result = await agent.handle_health_check(_context())

    assert result.success is True
    assert "78/100" in result.message
    assert "Collections risk" in result.message
    assert result.data == {"health_score": 78.0}


def test_agent_has_no_placeholder_strings():
    import inspect

    source = inspect.getsource(EnhancedFinanceAgent)
    assert "summary for" not in source
    assert "placeholder" not in source.lower()
