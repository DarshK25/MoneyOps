"""Master orchestrator integration: every response carries verification quality."""
import sys

import pytest
from prometheus_client import REGISTRY

from app.agents.base_executor import AgentRole
from app.agents.master_orchestrator import master_orchestrator
from app.quality import trace_store

master_module = sys.modules["app.agents.master_orchestrator"]


class FakeFinanceExecutor:
    name = "finance_executor"
    role = AgentRole.FINANCE_OPS

    async def execute(self, state):
        state.agent_outputs[self.name] = {
            "success": True,
            "operation": "balance_check",
            "response": "Revenue this month is Rs.2,50,000.",
            "revenue": 250000,
            "expenses": 100000,
            "netProfit": 150000,
        }
        return state


def _install_finance_path(monkeypatch, synthesized_message):
    async def fake_route(user_message, conversation_history=None):
        return [AgentRole.FINANCE_OPS], None

    async def fake_synthesize(**kwargs):
        return {
            "message": synthesized_message,
            "used_llm": True,
            "fallback_reason": None,
        }

    monkeypatch.setattr(master_orchestrator, "_route_via_classifier", fake_route)
    monkeypatch.setitem(
        master_orchestrator.executors, AgentRole.FINANCE_OPS, FakeFinanceExecutor()
    )
    monkeypatch.setattr(master_module.response_synthesizer, "synthesize", fake_synthesize)


def _context():
    return {
        "org_id": "org_quality",
        "user_id": "user_quality",
        "business_id": "1",
        "session_id": "sess_quality",
    }


@pytest.mark.asyncio
async def test_greeting_is_traced_and_verified():
    response = await master_orchestrator.process(
        "hello",
        {"org_id": "org_quality", "user_id": "user_quality", "session_id": "sess_quality"},
    )

    assert response["success"] is True
    assert response["agent_type"] == "greeting"
    quality = response["quality"]
    assert quality["verification_status"] == "verified"
    assert quality["evaluation"]["blocking_issues"] == []
    trace = trace_store.get(quality["task_id"])
    assert trace is not None
    assert [event.stage for event in trace.events][:1] == ["intent"]


@pytest.mark.asyncio
async def test_grounded_llm_answer_is_returned_and_attributed(monkeypatch):
    _install_finance_path(
        monkeypatch,
        "Revenue this month is Rs.2,50,000, with Rs.1,50,000 net profit after "
        "Rs.1,00,000 of expenses. Cash collections look healthy.",
    )

    response = await master_orchestrator.process(
        "How is my revenue looking this month?", _context()
    )

    assert response["success"] is True
    assert response["message"].startswith("Revenue this month is Rs.2,50,000")
    assert response["quality"]["synthesis"]["used_llm"] is True
    trace = trace_store.get(response["quality"]["task_id"])
    synthesis_event = next(e for e in trace.events if e.stage == "synthesis")
    assert synthesis_event.status == "llm"


@pytest.mark.asyncio
async def test_agent_execution_metrics_are_recorded(monkeypatch):
    _install_finance_path(monkeypatch, "Revenue this month is Rs.2,50,000.")

    labels = {"agent_type": "finance_executor", "status": "success"}
    before = REGISTRY.get_sample_value("agent_execution_total", labels) or 0.0

    await master_orchestrator.process("How is my revenue looking this month?", _context())

    after = REGISTRY.get_sample_value("agent_execution_total", labels) or 0.0
    assert after == before + 1


@pytest.mark.asyncio
async def test_ungrounded_llm_answer_falls_back_to_deterministic_renderer(monkeypatch):
    _install_finance_path(
        monkeypatch,
        "Revenue this month is Rs.9,99,999, a massive increase over last month.",
    )

    response = await master_orchestrator.process(
        "How is my revenue looking this month?", _context()
    )

    assert "9,99,999" not in response["message"]
    assert "2,50,000" in response["message"]
    assert response["quality"]["synthesis"]["used_llm"] is False
    assert response["quality"]["synthesis"]["fallback_reason"] == "ungrounded_figures"
    trace = trace_store.get(response["quality"]["task_id"])
    synthesis_event = next(e for e in trace.events if e.stage == "synthesis")
    assert synthesis_event.status == "fallback"
