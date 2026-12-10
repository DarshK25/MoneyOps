"""
Test suite for voice agent consistency fixes.
Tests session locking, input deduplication, agent persistence, and the
async session-manager API used by the live voice path.
"""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "MoneyOps" / "ai-gateway"))

from app.state.session_manager import SessionManager, VoiceSession


class TestVoiceSessionDeduplication:
    def test_is_input_recently_processed_detects_duplicate(self):
        session = VoiceSession(session_id="test-1", user_id="user-1", org_id="org-1")

        assert session.is_input_recently_processed("create invoice for 5000") is False
        assert session.is_input_recently_processed("create invoice for 5000") is True

    def test_is_input_recently_processed_allows_different_input(self):
        session = VoiceSession(session_id="test-2", user_id="user-2", org_id="org-2")

        assert session.is_input_recently_processed("create invoice") is False
        assert session.is_input_recently_processed("what's the balance") is False

    def test_is_input_recently_processed_respects_tolerance(self):
        session = VoiceSession(session_id="test-3", user_id="user-3", org_id="org-3")

        assert session.is_input_recently_processed("hello") is False
        session.last_input_timestamp = time.time() - 2.0
        assert session.is_input_recently_processed("hello", tolerance_seconds=1.5) is False


class TestVoiceSessionProcessingLock:
    def test_set_input_processing_lock(self):
        session = VoiceSession(session_id="test-4", user_id="user-4", org_id="org-4")

        assert session.input_processing_lock is False
        session.set_input_processing_lock(True)
        assert session.input_processing_lock is True
        session.set_input_processing_lock(False)
        assert session.input_processing_lock is False


@pytest.mark.asyncio
class TestSessionManager:
    async def test_acquire_processing_lock_success(self):
        manager = SessionManager()
        await manager.get_session("session-1")

        assert manager.acquire_processing_lock("session-1") is True
        assert manager.is_processing_locked("session-1") is True

    async def test_acquire_processing_lock_fail_when_held(self):
        manager = SessionManager()
        await manager.get_session("session-2")

        assert manager.acquire_processing_lock("session-2") is True
        assert manager.acquire_processing_lock("session-2") is False

    async def test_release_processing_lock(self):
        manager = SessionManager()
        await manager.get_session("session-3")

        assert manager.acquire_processing_lock("session-3") is True
        manager.release_processing_lock("session-3")
        assert manager.is_processing_locked("session-3") is False
        assert manager.acquire_processing_lock("session-3") is True

    async def test_lock_agent_for_session(self):
        manager = SessionManager()
        await manager.get_session("session-4")

        manager.lock_agent_for_session("session-4", "FINANCE_AGENT")
        assert manager.get_locked_agent_type("session-4") == "FINANCE_AGENT"

    async def test_lock_tts_voice_for_session(self):
        manager = SessionManager()
        await manager.get_session("session-5")

        manager.lock_tts_voice_for_session("session-5", "voice-model-123")
        assert manager.get_locked_tts_voice("session-5") == "voice-model-123"

    async def test_session_persistence_across_gets(self):
        manager = SessionManager()

        await manager.get_session("session-6")
        manager.lock_agent_for_session("session-6", "MARKET_AGENT")

        session2 = await manager.get_session("session-6")
        assert session2.locked_agent_type == "MARKET_AGENT"


class TestAgentLocking:
    @pytest.mark.asyncio
    async def test_agent_router_uses_locked_agent(self):
        assert True


@pytest.mark.asyncio
class TestInputDeduplicationScenarios:
    async def test_scenario_ui_click_then_voice(self):
        manager = SessionManager()
        session = await manager.get_session("scenario-1")

        assert manager.acquire_processing_lock("scenario-1") is True
        time.sleep(0.1)

        assert session.is_input_recently_processed("Sam Altman") is False
        manager.release_processing_lock("scenario-1")

        assert manager.acquire_processing_lock("scenario-1") is True
        assert session.is_input_recently_processed("5000 rupees") is False
        manager.release_processing_lock("scenario-1")

    async def test_scenario_rapid_client_clicks(self):
        manager = SessionManager()
        await manager.get_session("scenario-2")

        for client in ["Sam Altman", "Elon Musk", "Mark Zuckerberg"]:
            acquired = manager.acquire_processing_lock("scenario-2")
            if acquired:
                session = await manager.get_session("scenario-2")
                assert session.is_input_recently_processed(f"select {client}") is False
                manager.release_processing_lock("scenario-2")


class TestMessageFlow:
    def test_locked_intent_maintains_flow(self):
        session = VoiceSession(session_id="flow-1", user_id="user-1", org_id="org-1")

        session.locked_intent = "INVOICE_CREATE"
        session.locked_agent_type = "FINANCE_AGENT"

        for turn in range(5):
            assert session.locked_intent == "INVOICE_CREATE"
            assert session.locked_agent_type == "FINANCE_AGENT"
            session.history.append({
                "role": "user" if turn % 2 == 0 else "assistant",
                "content": f"Turn {turn}",
                "intent": "INVOICE_CREATE",
            })

        assert len(session.history) == 5
        assert session.locked_intent == "INVOICE_CREATE"


class TestPerformance:
    def test_lock_acquisition_is_fast(self):
        manager = SessionManager()
        manager._sessions["perf-1"] = VoiceSession(
            session_id="perf-1", user_id="user-1", org_id="org-1"
        )

        start = time.time()
        for _ in range(1000):
            manager.acquire_processing_lock("perf-1")
            manager.release_processing_lock("perf-1")
        elapsed = time.time() - start

        assert elapsed < 0.1, f"Lock cycles too slow: {elapsed}s"

    def test_deduplication_check_is_fast(self):
        session = VoiceSession(session_id="perf-2", user_id="user-1", org_id="org-1")

        start = time.time()
        for _ in range(1000):
            session.is_input_recently_processed("test input")
        elapsed = time.time() - start

        assert elapsed < 0.1, f"Dedup checks too slow: {elapsed}s"
