import time
import json
import hashlib
import asyncio
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from app.models.draft import InvoiceDraft
from app.config import settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

try:
    from app.integrations.redis_client import get_redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning("Redis not available for session manager")


class VoiceSession(BaseModel):
    session_id: str
    user_id: str
    org_id: str
    business_id: Optional[int] = 1
    invoice_draft: Optional[InvoiceDraft] = None
    invoice_draft_data: Optional[Dict[str, Any]] = None
    client_draft: Optional[Dict[str, Any]] = None
    expense_draft: Optional[Dict[str, Any]] = None
    payment_draft: Optional[Dict[str, Any]] = None
    locked_intent: Optional[str] = None
    locked_agent_type: Optional[str] = None
    locked_tts_voice: Optional[str] = None
    last_processed_input_hash: Optional[str] = None
    last_input_timestamp: float = 0.0
    input_processing_lock: bool = False
    orchestrator_conversation_started: bool = False
    focused_client_id: Optional[str] = None
    focused_client_name: Optional[str] = None
    history: List[Dict[str, Any]] = Field(default_factory=list)
    last_active: float = Field(default_factory=time.time)
    onboarding_verified: bool = False
    dialog_pending: bool = False
    dialog_id: Optional[str] = None
    last_tool: Optional[str] = None
    last_business_profile: Optional[Dict[str, Any]] = None
    last_market_query: Optional[str] = None
    last_market_results: List[str] = Field(default_factory=list)
    last_invoice_results: List[Dict[str, Any]] = Field(default_factory=list)
    last_client_results: List[Dict[str, Any]] = Field(default_factory=list)
    verified_team_code: Optional[str] = None
    team_code_attempts: int = 0
    client_cache: List[Dict[str, Any]] = Field(default_factory=list)
    last_client_mentioned: Optional[str] = None
    last_invoice_mentioned: Optional[str] = None
    last_response_context: Optional[str] = None

    def mark_active(self):
        self.last_active = time.time()

    def set_input_processing_lock(self, locked: bool):
        """Acquire or release the input processing lock."""
        self.input_processing_lock = bool(locked)

    def is_input_recently_processed(self, raw_text: str, tolerance_seconds: float = 1.5) -> bool:
        """Return True when the same input was seen inside the tolerance window."""
        current_time = time.time()
        input_hash = hashlib.sha256(raw_text.strip().encode()).hexdigest()

        if (
            self.last_processed_input_hash == input_hash
            and current_time - self.last_input_timestamp < tolerance_seconds
        ):
            return True

        self.last_processed_input_hash = input_hash
        self.last_input_timestamp = current_time
        return False


class SessionManager:
    def __init__(self):
        self._use_redis = REDIS_AVAILABLE and bool(settings.REDIS_HOST)
        self._sessions: Dict[str, VoiceSession] = {}
        self._ttl = 600

    async def _get_redis_key(self, session_id: str) -> str:
        return f"session:{session_id}"

    async def get_session(
        self,
        session_id: str,
        user_id: str = "unknown",
        org_id: str = "unknown",
        business_id: Optional[int] = None,
    ) -> VoiceSession:
        if session_id in self._sessions:
            session = self._sessions[session_id]
            if user_id and user_id != "unknown":
                session.user_id = user_id
            if org_id and org_id != "unknown":
                session.org_id = org_id
            if business_id is not None:
                session.business_id = business_id
            session.mark_active()
            return session

        session = VoiceSession(
            session_id=session_id,
            user_id=user_id,
            org_id=org_id,
            business_id=business_id if business_id is not None else 1,
        )
        self._sessions[session_id] = session
        self._schedule_conversation_start(session)
        return session

    async def save_session(self, session: VoiceSession):
        session.mark_active()
        self._sessions[session.session_id] = session
        self._schedule_conversation_start(session)

    async def add_turn(self, session_id: str, role: str, content: str, intent: str = None):
        session = self._sessions.get(session_id)
        if session is None:
            return
        session.history.append({
            "role": role,
            "content": content,
            "intent": intent,
            "timestamp": time.time(),
        })
        session.mark_active()
        self._schedule_conversation_message(session, role, content, intent)

    def lock_agent_for_session(self, session_id: str, agent_type: str) -> None:
        if session_id in self._sessions:
            self._sessions[session_id].locked_agent_type = agent_type

    def lock_tts_voice_for_session(self, session_id: str, voice_id: str) -> None:
        if session_id in self._sessions:
            self._sessions[session_id].locked_tts_voice = voice_id

    def get_locked_agent_type(self, session_id: str) -> Optional[str]:
        if session_id in self._sessions:
            return self._sessions[session_id].locked_agent_type
        return None

    def get_locked_tts_voice(self, session_id: str) -> Optional[str]:
        if session_id in self._sessions:
            return self._sessions[session_id].locked_tts_voice
        return None

    def is_processing_locked(self, session_id: str) -> bool:
        if session_id in self._sessions:
            return self._sessions[session_id].input_processing_lock
        return False

    def acquire_processing_lock(self, session_id: str) -> bool:
        if session_id not in self._sessions:
            return False
        session = self._sessions[session_id]
        if not session.input_processing_lock:
            session.input_processing_lock = True
            return True
        return False

    def release_processing_lock(self, session_id: str) -> None:
        if session_id in self._sessions:
            self._sessions[session_id].input_processing_lock = False

    def _should_sync_orchestrator(self, session: VoiceSession) -> bool:
        return bool(
            session.org_id
            and session.org_id != "unknown"
            and not session.org_id.startswith("org_")
        )

    def _schedule_conversation_start(self, session: VoiceSession) -> None:
        if not self._should_sync_orchestrator(session) or session.orchestrator_conversation_started:
            return
        try:
            from app.adapters.orchestrator_adapter import orchestrator_adapter

            async def _start() -> None:
                started = await orchestrator_adapter.start_conversation(
                    org_id=session.org_id,
                    user_id=session.user_id,
                    session_id=session.session_id,
                )
                if started and session.session_id in self._sessions:
                    self._sessions[session.session_id].orchestrator_conversation_started = True

            asyncio.create_task(_start())
        except Exception:
            pass

    def _schedule_conversation_message(
        self, session: VoiceSession, role: str, content: str, intent: Optional[str]
    ) -> None:
        if not self._should_sync_orchestrator(session):
            return
        try:
            from app.adapters.orchestrator_adapter import orchestrator_adapter

            async def _sync_message() -> None:
                current = self._sessions.get(session.session_id, session)
                if not current.orchestrator_conversation_started:
                    started = await orchestrator_adapter.start_conversation(
                        org_id=current.org_id,
                        user_id=current.user_id,
                        session_id=current.session_id,
                    )
                    if started and current.session_id in self._sessions:
                        self._sessions[current.session_id].orchestrator_conversation_started = True

                await orchestrator_adapter.add_message(
                    org_id=current.org_id,
                    user_id=current.user_id,
                    session_id=current.session_id,
                    role=role,
                    content=content,
                    intent=intent,
                )

            asyncio.create_task(_sync_message())
        except Exception:
            pass

    async def cleanup(self):
        now = time.time()
        expired = [k for k, v in self._sessions.items() if now - v.last_active > self._ttl]
        for k in expired:
            self._sessions.pop(k, None)


session_manager = SessionManager()