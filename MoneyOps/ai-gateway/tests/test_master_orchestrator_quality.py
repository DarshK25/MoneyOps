"""Master orchestrator integration: every response carries verification quality."""
import pytest

from app.agents.master_orchestrator import master_orchestrator
from app.quality import trace_store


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
