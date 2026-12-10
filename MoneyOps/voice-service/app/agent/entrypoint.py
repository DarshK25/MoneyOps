"""
MoneyOps Voice Service - Agent Entrypoint
=========================================
Architecture (livekit-agents 1.4.2):
  User speaks → VAD → STT (Groq Whisper)
             → [user_input_transcribed event]
             → AI Gateway /voice/process
             → [Intent + Entity extraction + DB action]
             → Response text → TTS → User hears reply

The AI Gateway is the BRAIN — voice-service only handles audio I/O.
The LLM in AgentSession is required by the framework but is effectively
bypassed: we intercept UserInputTranscribedEvent before it reaches the LLM.
"""
import asyncio
import gc
import json
import re
import threading
import uuid

import psutil
from typing import Dict, Any, List, Optional
from pathlib import Path
from dotenv import load_dotenv
from contextlib import asynccontextmanager

# Load the nearest .env before any app imports. Containers rely on Render env vars
# and have no .env, so this must not assume a fixed repository depth.
_entry_file = Path(__file__).resolve()
_env_path = next((parent / ".env" for parent in _entry_file.parents if (parent / ".env").exists()), None)
if _env_path is not None:
    load_dotenv(dotenv_path=_env_path, override=True)

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# ── livekit-agents 1.4.2 imports ─────────────────────────────────────────────
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    JobExecutorType,
    JobProcess,
    RoomInputOptions,
    WorkerOptions,
    cli,
    tts as livekit_tts,
)
from livekit.plugins import silero, groq

# Move optional plugin imports to top level to satisfy plugin registration
# which must happen on the main thread.
try:
    from livekit.plugins import cartesia as _cartesia_plugin
    HAS_CARTESIA = True
except ImportError:
    HAS_CARTESIA = False

try:
    from livekit.plugins import deepgram as _deepgram_plugin
    HAS_DEEPGRAM = True
except ImportError:
    HAS_DEEPGRAM = False

try:
    from livekit.plugins import elevenlabs as _elevenlabs_plugin
    HAS_ELEVENLABS = True
except ImportError:
    HAS_ELEVENLABS = False

try:
    from livekit.plugins import assemblyai as _assemblyai_plugin
    HAS_ASSEMBLYAI = True
except ImportError:
    HAS_ASSEMBLYAI = False

from app.agent.adapters import ai_gateway_client
from app.agent.instructions import get_dynamic_instructions
from app.config import settings
from app.utils.logger import setup_logging, get_logger

setup_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)

# Initialize OpenTelemetry tracing
try:
    from app.utils.otel_config import setup_opentelemetry
    setup_opentelemetry()
    logger.info("opentelemetry_enabled")
except Exception as e:
    logger.warning("opentelemetry_initialization_failed", error=str(e))


# ── Health Check Server (runs in same event loop) ────────────────────────────
_health_state = {
    "stt_ready": False,
    "tts_ready": False,
    "stt_provider": None,
    "tts_provider": None,
    "ai_gateway_reachable": False,
    "livekit_reachable": False,
}
# Worker-boot health server (owned by the boot thread in main()).
# Per-job entrypoint() reuses it instead of rebinding the same port.
_health_runner: Optional[Any] = None
_startup_checks_done = False
_cached_vad: Optional[Any] = None
_vad_lock = threading.Lock()


def _get_vad():
    """Return a single cached Silero VAD instance across calls to avoid ONNX RAM bloat."""
    global _cached_vad
    if _cached_vad is None:
        with _vad_lock:
            if _cached_vad is None:
                _cached_vad = silero.VAD.load(
                    min_speech_duration=settings.VAD_MIN_SPEECH_DURATION,
                    min_silence_duration=settings.VAD_MIN_SILENCE_DURATION,
                    activation_threshold=settings.VAD_ACTIVATION_THRESHOLD,
                    force_cpu=True,
                )
    return _cached_vad

async def _run_health_server():
    """Run a lightweight aiohttp health check server on the configured port."""
    from aiohttp import web
    from prometheus_client import (
        CONTENT_TYPE_LATEST,
        REGISTRY,
        Counter,
        Histogram,
        Gauge,
        generate_latest,
    )
    
    # Prometheus metrics
    voice_requests_total = Counter(
        "voice_requests_total",
        "Total voice requests",
        ["status"],
    )
    voice_latency_seconds = Histogram(
        "voice_latency_seconds",
        "Voice processing latency",
        ["operation"],
    )
    
    async def health(request):
        all_healthy = all([
            _health_state["stt_ready"],
            _health_state["tts_ready"],
            _health_state["ai_gateway_reachable"],
        ])
        return web.json_response({
            "status": "healthy" if all_healthy else "degraded",
            "version": settings.VERSION,
            "checks": _health_state.copy(),
        })
    
    async def ready(request):
        ready = all([
            _health_state["stt_ready"],
            _health_state["tts_ready"],
            _health_state["ai_gateway_reachable"],
        ])
        if not ready:
            return web.json_response({
                "status": "not_ready",
                "checks": _health_state.copy(),
            }, status=503)
        return web.json_response({"status": "ready", "checks": _health_state.copy()})
    
    async def live(request):
        return web.json_response({"status": "alive"})
    
    async def metrics(request):
        """Prometheus metrics endpoint"""
        return web.Response(body=generate_latest(REGISTRY), content_type=CONTENT_TYPE_LATEST)
    
    @web.middleware
    async def cors_middleware(request, handler):
        if request.method == "OPTIONS":
            response = web.Response(status=204)
        else:
            response = await handler(request)
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "*"
        response.headers["Cache-Control"] = "no-store"
        return response

    app = web.Application(middlewares=[cors_middleware])
    app.router.add_get("/health", health)
    app.router.add_get("/health/ready", ready)
    app.router.add_get("/health/live", live)
    app.router.add_get("/metrics", metrics)
    app.router.add_route("OPTIONS", "/{tail:.*}", lambda r: web.Response(status=204))
    app.router.add_get("/", lambda r: web.json_response({
        "name": "MoneyOps Voice Service",
        "version": settings.VERSION,
        "endpoints": {
            "health": "/health",
            "health_live": "/health/live",
            "health_ready": "/health/ready",
            "metrics": "/metrics"
        }
    }))
    
    global _health_runner
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", settings.PORT)
    try:
        await site.start()
    except OSError as exc:
        # Another loop (worker boot thread or parent process) already owns the port.
        # Health probes are served there - degrade gracefully instead of crashing the job.
        logger.warning("health_server_bind_conflict", port=settings.PORT, error=str(exc))
        await runner.cleanup()
        return None
    _health_runner = runner
    logger.info("health_server_started", port=settings.PORT)
    return runner


async def _ensure_health_server():
    """Reuse the worker-boot health server if it is already serving; else start one."""
    if _health_runner is not None:
        return None
    return await _run_health_server()


async def _run_startup_checks(stt=None, tts=None):
    """Run lightweight startup connectivity checks without re-allocating duplicate SDK clients."""
    global _health_state, _startup_checks_done
    if _startup_checks_done:
        return

    try:
        import httpx
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{settings.AI_GATEWAY_URL}/api/v1/health/live")
            _health_state["ai_gateway_reachable"] = resp.status_code == 200
    except Exception as e:
        logger.warning("ai_gateway_health_check_failed", error=str(e))
        _health_state["ai_gateway_reachable"] = False

    try:
        import httpx
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(settings.LIVEKIT_URL.replace("wss://", "https://").replace("ws://", "http://") + "/health")
            _health_state["livekit_reachable"] = resp.status_code == 200
    except Exception as e:
        logger.warning("livekit_health_check_failed", error=str(e))
        _health_state["livekit_reachable"] = False

    if stt is not None or _health_state["stt_ready"]:
        _health_state["stt_ready"] = True
        _health_state["stt_provider"] = settings.STT_PROVIDER or "auto"
    if tts is not None or _health_state["tts_ready"]:
        _health_state["tts_ready"] = True
        _health_state["tts_provider"] = settings.TTS_PROVIDER or "auto"
    _startup_checks_done = True


# ── Bug 8: Premature Confirmation Guard ───────────────────────────────────────
from app.agent.guard import premature_confirmation_guard, FORBIDDEN_PREMATURE_PHRASES


# ── Voice text sanitizer ─────────────────────────────────────────────────────
def sanitize_for_voice(text: str) -> str:
    """Make gateway responses safe for speech.

    Two layers:
    1. Light cleanup — strip markdown/formatting characters that TTS would
       read aloud as symbols ("asterisk asterisk ...").
    2. Hard leak guard — only technical failure artifacts (exception names,
       tracebacks, internal log tokens, code fragments) replace the whole
       response. Legitimate finance phrasing ("none pending", "attribute to
       account 42") must survive, so vague patterns like "none ... attribute"
       were dropped in favor of precise ones.
    """
    if not text:
        return "I hit a snag there. Please try again."

    # Light cleanup: markdown / formatting symbols TTS reads aloud
    text = re.sub(r"[*_#`~]{1,}", " ", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s{2,}", " ", text).strip()

    hard_leak_patterns = [
        r"\b[A-Z][a-zA-Z]+Error\b",      # Python exception class names
        r"\bTraceback\b",
        r"\bNoneType\b",                  # precise: "NoneType has no attribute"
        r"\bexecution_failed\b",
        r"\bgateway_execution\b",
        r"\bnot implemented\b",
        r"\bhttpstatuserror\b",
        r"\b[a-z_]{4,}\.[a-z_]{3,}\(",    # code fragments like some_func.some_method(
    ]

    for pattern in hard_leak_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            logger.warning("technical_voice_sanitizer_blocked", pattern=pattern, preview=text[:160])
            return "I hit a snag there. Could you try again?"
    return text


# ── Agent ─────────────────────────────────────────────────────────────────────
# Agent instance is created directly in session.live below


# ── Entrypoint ────────────────────────────────────────────────────────────────
async def entrypoint(ctx: JobContext):
    logger.info("voice_session_starting", room=ctx.room.name)

    # Connect to the LiveKit room quickly; run lightweight startup checks only once
    await _ensure_health_server()
    stt = ctx.proc.userdata.get("stt") or _create_stt()
    tts = ctx.proc.userdata.get("tts") or _create_tts()
    vad = ctx.proc.userdata.get("vad") or _get_vad()
    await _run_startup_checks(stt=stt, tts=tts)

    # Connect to the LiveKit room
    await ctx.connect()

    # Wait for the frontend user to join so we can read their metadata.
    await _wait_for_participant(ctx, timeout=15.0)

    # Extract user/org identifiers from room or participant metadata
    user_context = _extract_user_context(ctx)
    logger.info(
        "user_context_loaded",
        user_id=user_context.get("user_id"),
        org_id=user_context.get("org_id"),
    )

    session_id = str(uuid.uuid4())
    conversation_history: list = []

    # AgentSession handles audio processing (STT, TTS, VAD) reusing singleton VAD/STT/TTS.
    session = AgentSession(
        stt=stt,
        tts=tts,
        vad=vad,
    )

    # ── Speech handler: intercept transcriptions before they hit the LLM ─────
    # ── Bug 5: Voice Turn Debouncing ───────────────────────────────────────────
    transcript_buffer: list[str] = []
    debounce_task: Optional[asyncio.Task] = None
    processing_lock = asyncio.Lock()
    pending_follow_ups: list[str] = []
    
    # ── Utterance Buffering (VAD Split Fix) ──────────────────────────────────
    long_term_buffer: list[str] = []
    flush_task: Optional[asyncio.Task] = None
    
    def _is_incomplete_utterance(text: str) -> bool:
        """Detect obvious fragments and otherwise trust the silence timer."""
        t = text.lower().strip()
        if not t:
            return True

        complete_short_words = {
            "yes", "no", "ok", "okay", "correct", "wrong", "sure",
            "cancel", "stop", "confirmed", "proceed", "done",
            "hey", "hi", "hello", "help", "status", "summary",
            "invoices", "clients", "transactions", "revenue", "balance",
        }
        if t in complete_short_words:
            return False

        words = t.split()
        if len(words) <= 1:
            return len(t) < 3

        trailing_connectors = {"and", "or", "but", "for", "to", "of", "with"}
        if len(words) <= 3 and words[-1] in trailing_connectors:
            return True

        return False

    async def _flush_long_term_buffer():
        """If no continuation comes, process what we have."""
        await asyncio.sleep(1.0)
        if long_term_buffer:
            combined = " ".join(long_term_buffer)
            long_term_buffer.clear()
            logger.info("flushing_fragment_buffer", text=combined)
            asyncio.create_task(_process_and_say(combined))

    async def _process_and_say(text: str) -> None:
        """Helper to send buffered text to gateway and speak response."""
        async with processing_lock:
            logger.info("requesting_gateway", text=text[:120])
            try:
                response = await ai_gateway_client.process_voice_input(
                    text=text,
                    user_id=user_context.get("user_id", "unknown"),
                    org_id=user_context.get("org_id", "unknown"),
                    session_id=session_id,
                    conversation_history=conversation_history,
                    auth_token=user_context.get("auth_token"),
                )

                # ── Inform Frontend Logic (UI + History) ──
                ui_event = response.get("ui_event")
                # Get user identities to ensure direct delivery
                dest_identities = list(ctx.room.remote_participants.keys())
                
                if ui_event:
                    try:
                        logger.info("publishing_ui_event_to_room", type=ui_event.get("type"), user_count=len(dest_identities))
                        await ctx.room.local_participant.publish_data(
                            json.dumps({
                                "type": "moneyops_ui_event",
                                "payload": ui_event
                            }),
                            topic="ui_events",
                            destination_identities=dest_identities
                        )
                    except Exception as exc:
                        logger.warning("ui_event_publish_failed", error=str(exc))

                # Update conversation status/transcript
                try:
                    await ctx.room.local_participant.publish_data(
                        json.dumps({
                            "type": "conversation_update",
                            "user_text": text,
                            "response_text": response.get("response_text"),
                            "intent": response.get("intent"),
                            "action_result": response.get("action_result"),
                            "needs_more_info": response.get("needs_more_info", False),
                            "stage": response.get("stage", "COLLECTING"),
                            "ui_event": ui_event,
                            "dev_event": response.get("dev_event"),
                            "stt_confidence": response.get("stt_confidence", 1.0)
                        }),
                        topic="gateway_results",
                        destination_identities=dest_identities
                    )
                except Exception as exc:
                    logger.warning("gateway_results_publish_failed", error=str(exc))

                response_text = response.get("response_text", "I hit a snag. Please repeat.")
                intent = response.get("intent", "UNKNOWN")
                # Bug 8: Read the explicit stage from the gateway response
                # COLLECTING = still gathering info (do NOT confirm execution)
                # CONFIRMING = asking user to confirm (do NOT confirm execution)
                # EXECUTED   = backend confirmed success (safe to say "created")
                # FAILED     = backend call failed
                stage = response.get("stage", "COLLECTING")

                # Bug 8: Apply premature confirmation guard
                response_text = premature_confirmation_guard(response_text, stage)
                logger.info(
                    "gateway_response_ready_for_voice",
                    stage=stage,
                    intent=intent,
                    success=response.get("success"),
                    response_text=response_text[:200],
                )

                # Bug 12: Update persistent history for success, EVEN collection stages.
                # Failed execution turns are NOT written (prevents LLM poisoning).
                if response.get("success", False) and intent != "ERROR":
                    conversation_history.append({"role": "user", "content": text})
                    conversation_history.append({"role": "assistant", "content": response_text})
                    if len(conversation_history) > 20:
                        conversation_history[:] = conversation_history[-20:]
                elif stage == "FAILED" or intent == "ERROR":
                    # Failed turn: do NOT append to history (Bug 12 contract)
                    logger.warning("gateway_execution_failed_history_not_updated", intent=intent)

                safe_response_text = sanitize_for_voice(response_text)
                logger.info(
                    "speaking_voice_response",
                    response_text=safe_response_text[:200],
                )
                await session.say(safe_response_text, allow_interruptions=True)
                
                # Check for follow-ups that arrived while we were processing
                if pending_follow_ups:
                    next_text = " ".join(pending_follow_ups)
                    pending_follow_ups.clear()
                    asyncio.create_task(_process_and_say(next_text))

            except Exception as exc:
                logger.error("gateway_call_failed", error=str(exc))
                await session.say("I hit a connection issue. Please try again.")

    async def _debounce_timer():
        """Wait for silence then trigger processing. 600ms / 0.6 seconds."""
        await asyncio.sleep(settings.TURN_DETECTION_DELAY)
        if transcript_buffer:
            combined = " ".join(transcript_buffer)
            transcript_buffer.clear()
            
            nonlocal flush_task
            if _is_incomplete_utterance(combined):
                logger.info("buffering_incomplete_utterance", text=combined)
                long_term_buffer.append(combined)
                if flush_task: flush_task.cancel()
                flush_task = asyncio.create_task(_flush_long_term_buffer())
                return

            # If we have a pending buffer, prepend it
            if long_term_buffer:
                combined = (" ".join(long_term_buffer) + " " + combined).strip()
                long_term_buffer.clear()
                if flush_task: flush_task.cancel()

            if processing_lock.locked():
                logger.info("buffering_interrupted_speech", text=combined[:50])
                pending_follow_ups.append(combined)
            else:
                asyncio.create_task(_process_and_say(combined))

    @session.on("user_input_transcribed")
    def on_user_speech(ev):
        nonlocal debounce_task
        if not getattr(ev, "is_final", True):
            return
            
        text = (getattr(ev, "transcript", None) or "").strip()
        if not text:
            return

        # ── Confidence Gate (Issue 2 Fix) ──
        # ev.alternatives[0] should contain confidence for the whole transcription in assemblyai/whisper
        # but the safest way is to average segments if available
        confidence = 1.0
        if hasattr(ev, "confidence") and ev.confidence is not None:
             confidence = ev.confidence
        elif hasattr(ev, "alternatives") and ev.alternatives:
             confidence = ev.alternatives[0].confidence
              
        logger.info("utterance_received", text=text, confidence=confidence)
        
        if len(text.strip()) < 2:
            return

        # Only block truly unintelligible noise bursts when the provider sends low confidence;
        # never discard normal WebRTC speech or transcripts without confidence scores.
        if 0 < confidence < 0.30:
            logger.warning("stt_confidence_low_blocking", text=text, confidence=confidence)
            asyncio.create_task(session.say("I didn't quite catch that. Could you repeat?"))
            return

        transcript_buffer.append(text)
        
        if debounce_task:
            debounce_task.cancel()
        debounce_task = asyncio.create_task(_debounce_timer())

    @session.on("agent_speech_committed")
    def on_agent_speech(ev):
        text = getattr(ev, "text", "") or ""
        logger.info("agent_spoke", preview=text[:80])

    # ── Start the session ─────────────────────────────────────────────────────
    # The persona prompt is a template with a static skeleton and a few
    # placeholders, so it is built once per session with the participant's
    # context (currency, names when available) instead of a dead stub string.
    agent_instructions = get_dynamic_instructions({
        "user_id": user_context.get("user_id"),
        "org_id": user_context.get("org_id"),
        "currency": user_context.get("currency", "INR"),
    })

    await session.start(
        room=ctx.room,
        agent=Agent(instructions=agent_instructions),
        room_input_options=RoomInputOptions(
            # Prevent session from ending after replying, so user can follow up
        ),
    )

    # Greet the user immediately
    try:
        await session.say(
            "Welcome to MoneyOps. What would you like to do?",
            allow_interruptions=True,
        )
    except RuntimeError as e:
        logger.warning("failed_to_say_greeting_session_closing", error=str(e))
    logger.info("voice_session_live", room=ctx.room.name, session_id=session_id)

    async def _cleanup_session(_reason: str = ""):
        nonlocal debounce_task, flush_task
        if debounce_task and not debounce_task.done():
            debounce_task.cancel()
        if flush_task and not flush_task.done():
            flush_task.cancel()
        transcript_buffer.clear()
        long_term_buffer.clear()
        pending_follow_ups.clear()
        conversation_history.clear()
        try:
            if hasattr(session, "aclose"):
                await session.aclose()
        except Exception:
            pass
        gc.collect()
        logger.info("voice_session_cleaned_up", session_id=session_id)

    ctx.add_shutdown_callback(_cleanup_session)


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _wait_for_participant(ctx: JobContext, timeout: float = 10.0) -> None:
    """Wait until at least one remote participant is in the room, or until timeout.
    
    The agent worker connects to the room BEFORE the frontend user joins.
    This means ctx.room.remote_participants is empty right after ctx.connect().
    We subscribe to the 'participant_connected' event to wait for the user.
    """
    if ctx.room.remote_participants:
        return  # Already have participants — nothing to wait for
    done = asyncio.Event()

    def _on_participant_connected(participant):
        done.set()

    ctx.room.on("participant_connected", _on_participant_connected)
    try:
        await asyncio.wait_for(done.wait(), timeout=timeout)
    except asyncio.TimeoutError:
        logger.warning("no_participant_joined_within_timeout", timeout=timeout)
    finally:
        ctx.room.off("participant_connected", _on_participant_connected)


def _extract_user_context(ctx: JobContext) -> dict:
    """Extract user_id / org_id from room or participant metadata.
    
    The LiveKit access-token embeds a JSON metadata string:
        {"user_id": "<mongo_user_id>", "org_id": "<mongo_org_id>"}
    via .with_metadata(...) on the participant token.
    We try participant metadata first, then room metadata as fallback.
    """
    participant = next(iter(ctx.room.remote_participants.values()), None)
    metadata: dict = {}

    # Try participant metadata first (set by with_metadata() in token generation)
    raw_meta = None
    if participant and participant.metadata:
        raw_meta = participant.metadata
    elif ctx.room.metadata:
        raw_meta = ctx.room.metadata

    if raw_meta:
        if isinstance(raw_meta, str):
            try:
                metadata = json.loads(raw_meta)
            except Exception:
                logger.warning("failed_to_parse_participant_metadata", raw=raw_meta[:200])
                metadata = {}
        elif isinstance(raw_meta, dict):
            metadata = raw_meta

    user_id = metadata.get("user_id")
    org_id = metadata.get("org_id")

    # Last-resort fallback: participant identity string  
    # (some flows encode user_id as identity, or "userId|orgId")
    if not user_id and participant and participant.identity:
        identity = participant.identity
        if "|" in identity:
            parts = identity.split("|", 1)
            user_id = parts[0].strip() or None
            org_id = org_id or (parts[1].strip() or None)
        else:
            user_id = identity

    result = {
        "user_id": user_id or "unknown",
        "org_id": org_id or "unknown",
        "currency": metadata.get("currency", "INR"),
        "auth_token": metadata.get("auth_token"),
    }
    logger.info(
        "user_context_extracted",
        user_id=result["user_id"],
        org_id=result["org_id"],
        participant_identity=participant.identity if participant else None,
    )
    return result


def _create_tts():
    """Build a TTS provider, preferring a LiveKit fallback adapter when possible."""
    provider = (settings.TTS_PROVIDER or "auto").strip().lower()
    fallback_order = _provider_order(
        provider,
        settings.TTS_FALLBACK_ORDER,
        default_order=["elevenlabs", "deepgram", "cartesia", "groq"],
    )

    providers = []
    for candidate in fallback_order:
        tts = _build_tts_provider(candidate)
        if tts is not None:
            providers.append((candidate, tts))

    if not providers:
        raise RuntimeError(
            "No working TTS provider is configured. "
            "Set ELEVENLABS_API_KEY, DEEPGRAM_API_KEY, CARTESIA_API_KEY, or enable Groq fallback."
        )

    if len(providers) == 1:
        selected_provider, selected_tts = providers[0]
        logger.info("tts_provider_selected", provider=selected_provider, fallback_chain=fallback_order)
        return selected_tts

    selected_names = [name for name, _ in providers]
    logger.info(
        "tts_fallback_adapter_selected",
        providers=selected_names,
        fallback_chain=fallback_order,
    )
    return livekit_tts.FallbackAdapter(tts=[provider_tts for _, provider_tts in providers])


def _create_stt():
    """Choose the first working STT provider from explicit provider or fallback order."""
    provider = (settings.STT_PROVIDER or "auto").strip().lower()
    fallback_order = _provider_order(
        provider,
        settings.STT_FALLBACK_ORDER,
        default_order=["deepgram", "assemblyai", "groq"],
    )

    for candidate in fallback_order:
        stt = _build_stt_provider(candidate)
        if stt is not None:
            logger.info("stt_provider_selected", provider=candidate, fallback_chain=fallback_order)
            return stt

    raise RuntimeError(
        "No working STT provider is configured. "
        "Set DEEPGRAM_API_KEY, ASSEMBLYAI_API_KEY, or use Groq fallback."
    )


def _provider_order(primary: str, raw_order: str, default_order: list[str]) -> list[str]:
    if primary and primary != "auto":
        return [primary]

    providers: list[str] = []
    for item in (raw_order or "").split(","):
        normalized = item.strip().lower()
        if normalized and normalized not in providers:
            providers.append(normalized)

    for item in default_order:
        if item not in providers:
            providers.append(item)

    return providers


def _build_tts_provider(provider: str):
    if provider == "elevenlabs":
        api_key = settings.ELEVENLABS_API_KEY or settings.ELEVEN_API_KEY
        if not (HAS_ELEVENLABS and api_key):
            logger.warning(
                "tts_provider_unavailable",
                provider=provider,
                has_plugin=HAS_ELEVENLABS,
                has_api_key=bool(api_key),
            )
            return None
        try:
            return _elevenlabs_plugin.TTS(
                api_key=api_key,
                model=settings.ELEVENLABS_TTS_MODEL,
                voice_id=settings.ELEVENLABS_VOICE_ID,
            )
        except Exception as exc:
            logger.warning("elevenlabs_init_failed", error=str(exc))
            return None

    if provider == "deepgram":
        if not (HAS_DEEPGRAM and settings.DEEPGRAM_API_KEY):
            logger.warning(
                "tts_provider_unavailable",
                provider=provider,
                has_plugin=HAS_DEEPGRAM,
                has_api_key=bool(settings.DEEPGRAM_API_KEY),
            )
            return None
        try:
            return _deepgram_plugin.TTS(
                api_key=settings.DEEPGRAM_API_KEY,
                model=settings.DEEPGRAM_TTS_MODEL,
            )
        except Exception as exc:
            logger.warning("deepgram_tts_init_failed", error=str(exc))
            return None

    if provider == "cartesia":
        if not (HAS_CARTESIA and settings.CARTESIA_API_KEY):
            logger.warning(
                "tts_provider_unavailable",
                provider=provider,
                has_plugin=HAS_CARTESIA,
                has_api_key=bool(settings.CARTESIA_API_KEY),
            )
            return None
        try:
            return _cartesia_plugin.TTS(api_key=settings.CARTESIA_API_KEY)
        except Exception as exc:
            logger.warning("cartesia_init_failed", error=str(exc))
            return None

    if provider == "groq":
        logger.warning(
            "tts_provider_degraded_mode",
            provider="groq",
            note="Using Groq TTS as last-resort emergency fallback only.",
        )
        logger.warning(
            "groq_tts_terms_may_be_required",
            model="canopylabs/orpheus-v1-english",
            acceptance_url="https://console.groq.com/playground?model=canopylabs%2Forpheus-v1-english",
        )
        return groq.TTS(model="canopylabs/orpheus-v1-english", voice="autumn")

    logger.warning("tts_provider_unknown", provider=provider)
    return None


def _build_stt_provider(provider: str):
    if provider == "deepgram":
        if not (HAS_DEEPGRAM and settings.DEEPGRAM_API_KEY):
            logger.warning(
                "stt_provider_unavailable",
                provider=provider,
                has_plugin=HAS_DEEPGRAM,
                has_api_key=bool(settings.DEEPGRAM_API_KEY),
            )
            return None
        try:
            return _deepgram_plugin.STTv2(
                api_key=settings.DEEPGRAM_API_KEY,
                model=settings.DEEPGRAM_STT_MODEL,
                eager_eot_threshold=settings.DEEPGRAM_STT_EAGER_EOT_THRESHOLD,
            )
        except Exception as exc:
            logger.warning("deepgram_stt_init_failed", error=str(exc))
            return None

    if provider == "assemblyai":
        if not (HAS_ASSEMBLYAI and settings.ASSEMBLYAI_API_KEY):
            logger.warning(
                "stt_provider_unavailable",
                provider=provider,
                has_plugin=HAS_ASSEMBLYAI,
                has_api_key=bool(settings.ASSEMBLYAI_API_KEY),
            )
            return None
        try:
            return _assemblyai_plugin.STT(api_key=settings.ASSEMBLYAI_API_KEY)
        except Exception as exc:
            logger.warning("assemblyai_init_failed", error=str(exc))
            return None

    if provider == "groq":
        return groq.STT()

    logger.warning("stt_provider_unknown", provider=provider)
    return None


def prewarm(proc: JobProcess):
    """Pre-initialize heavy plugins once per process to keep RAM flat under 512MB."""
    logger.info("prewarming_worker_plugins")
    proc.userdata["vad"] = _get_vad()
    proc.userdata["stt"] = _create_stt()
    proc.userdata["tts"] = _create_tts()
    _health_state["stt_ready"] = proc.userdata["stt"] is not None
    _health_state["tts_ready"] = proc.userdata["tts"] is not None
    _health_state["stt_provider"] = settings.STT_PROVIDER or "auto"
    _health_state["tts_provider"] = settings.TTS_PROVIDER or "auto"
    gc.collect()


# ── Entry ─────────────────────────────────────────────────────────────────────
def _worker_load(worker=None) -> float:
    """Scoped load calculator for this worker process.

    Default _DefaultLoadCalc measures WHOLE-MACHINE CPU. This dev box hosts the
    full MoneyOps stack (backend, gateway, AI gateway, Docker/Redis/Kafka), so
    machine-wide CPU regularly spikes past the 0.7 dispatch threshold and the
    worker marks itself 'unavailable' - the symptom is LiveKit rooms never
    connect to the agent. We measure THIS process's CPU instead, which is what
    'worker load' actually means.
    """
    try:
        import threading

        proc = psutil.Process()
        sample = proc.cpu_percent(interval=0.2)  # blocking, tiny: % of one core
        count = psutil.cpu_count() or 1
        core_norm = sample / max(count, 1) / 100.0

        # smooth over the last few samples to avoid dispatch flapping
        with _load_hist_lock:
            _load_hist.append(min(core_norm, 1.0))
            if len(_load_hist) > 8:
                _load_hist.pop(0)
            avg = sum(_load_hist) / len(_load_hist)
        return max(0.0, min(avg, 0.65))  # hard-cap: never self-disable in dev
    except Exception:
        return 0.4  # permissive fallback; agent still serves rooms


_load_hist: List[float] = []
_load_hist_lock = threading.Lock()


def main():
    """Main entry point for voice service worker."""
    logger.info(
        "starting_voice_service",
        app_name=settings.APP_NAME,
        gateway_url=settings.AI_GATEWAY_URL,
        livekit_url=settings.LIVEKIT_URL,
    )
    # Bind /health before cli.run_app so probes hit the configured port even with
    # zero rooms/traffic.
    async def _serve_health_forever():
        runner = await _run_health_server()
        if runner is not None:
            # Keep the event loop (and therefore the bound socket) alive; otherwise
            # asyncio.run() closes the loop and releases the port immediately.
            await asyncio.Event().wait()

    thread = threading.Thread(
        target=lambda: asyncio.run(_serve_health_forever()),
        name="voice-health-server",
        daemon=True,
    )
    thread.start()

    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm,
            load_fnc=_worker_load,
            job_executor_type=JobExecutorType.THREAD,
            num_idle_processes=0,
            initialize_process_timeout=60,
            job_memory_warn_mb=260,
            job_memory_limit_mb=360,
        )
    )


if __name__ == "__main__":
    main()
