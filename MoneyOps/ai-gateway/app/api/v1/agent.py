"""
True Multi-Agent Orchestration API - Main brain endpoint
Provides unified access to all collaborative executor agents.
"""
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
import asyncio

from app.agents.master_orchestrator import master_orchestrator
from app.agents.heartbeat import heartbeat_scheduler
from app.agents.activity_stream import activity_stream
from app.agents.base_executor import FinanceExecutor, ComplianceExecutor, CollectionsExecutor, TReDSExecutor
from app.agents.growth import GrowthExecutor
from app.quality import trace_store
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/agent", tags=["True Multi-Agent"])


class AgentRequest(BaseModel):
    message: str = Field(..., description="User message")
    session_id: str = Field(
        default="default", description="Session ID for conversation continuity"
    )
    org_id: str = Field(..., description="Organization ID")
    user_id: Optional[str] = Field(None, description="User ID")
    business_id: Optional[str] = Field("1", description="Business ID")
    context: Optional[Dict[str, Any]] = Field(None, description="Additional context")


class AgentResponseModel(BaseModel):
    message: str
    success: bool
    agent_type: str = "executor_orchestrator"
    executors_used: Optional[List[str]] = None
    iterations: Optional[int] = None
    duration_ms: Optional[int] = None
    execution_time_ms: Optional[int] = None
    trace_id: Optional[str] = None
    trace_events: Optional[List[Dict[str, Any]]] = None
    reasoning: Optional[str] = None
    ui_event: Optional[Dict[str, Any]] = None
    errors: Optional[List[str]] = None
    agents_involved: Optional[List[str]] = None
    delegation_chain: Optional[List[str]] = None
    business_goals: Optional[List[Dict[str, Any]]] = None
    goal_aligned: Optional[bool] = None
    goal_progress_pct: Optional[float] = None
    cross_agent_data: Optional[Dict[str, Any]] = None
    quality: Optional[Dict[str, Any]] = None
    visuals: Optional[List[Dict[str, Any]]] = None
    trace_summary: Optional[List[Dict[str, Any]]] = None


@router.post("/chat", response_model=AgentResponseModel)
async def chat_with_agent(request: AgentRequest, fastapi_request: Request):
    """
    True agent-native execution endpoint.
    Executors make REAL API calls to complete financial operations.
    """
    auth_user_id = getattr(fastapi_request.state, "authenticated_user_id", None)
    auth_org_id = getattr(fastapi_request.state, "authenticated_org_id", None)
    if not auth_user_id or not auth_org_id:
        return AgentResponseModel(
            message="Your workspace is still being set up. Please finish onboarding and try again.",
            success=False,
            agent_type="auth_context_missing",
        )

    if request.user_id and request.user_id != auth_user_id:
        logger.warning(
            "agent_chat_user_mismatch",
            requested_user_id=request.user_id,
            authenticated_user_id=auth_user_id,
        )
    if request.org_id and request.org_id != auth_org_id:
        logger.warning(
            "agent_chat_org_mismatch",
            requested_org_id=request.org_id,
            authenticated_org_id=auth_org_id,
        )

    context = {
        **(request.context or {}),
        "org_id": auth_org_id,
        "user_id": auth_user_id,
        "business_id": request.business_id or "1",
        "session_id": request.session_id,
        "channel": (request.context or {}).get("channel", "chat"),
    }
    conversation_history = context.get("conversation_history")
    if not isinstance(conversation_history, list):
        conversation_history = None

    try:
        result = await asyncio.wait_for(
            master_orchestrator.process(
                user_message=request.message,
                context=context,
                conversation_history=conversation_history,
            ),
            timeout=30.0,  # 30 second timeout
        )
    except asyncio.TimeoutError:
        logger.error("agent_chat_timeout", session_id=request.session_id)
        return AgentResponseModel(
            message="The request timed out. Please try a simpler query or check your connection.",
            success=False,
            agent_type="timeout",
            errors=["Request timed out after 30 seconds"],
        )
    except Exception as e:
        logger.error("agent_chat_error", error=str(e), session_id=request.session_id, exc_info=True)
        return AgentResponseModel(
            message="I hit a problem while handling that request. Please try again.",
            success=False,
            agent_type="error",
        )

    trace = trace_store.get(result.get("trace_id")) if result.get("trace_id") else None
    trace_events = trace.to_dict().get("events", [])[-20:] if trace else []

    return AgentResponseModel(
        message=result["message"],
        success=result["success"],
        agent_type=result.get("agent_type") or "executor_orchestrator",
        executors_used=result.get("agents_involved") or ([result.get("executor")] if result.get("executor") else []),
        agents_involved=result.get("agents_involved"),
        delegation_chain=result.get("delegation_chain"),
        iterations=result.get("iterations", 0),
        duration_ms=result.get("execution_time_ms"),
        execution_time_ms=result.get("execution_time_ms"),
        trace_id=result.get("trace_id"),
        trace_events=trace_events,
        reasoning=result.get("reasoning"),
        business_goals=result.get("business_goals"),
        goal_aligned=result.get("goal_aligned"),
        goal_progress_pct=result.get("goal_progress_pct"),
        cross_agent_data=result.get("cross_agent_data"),
        quality=result.get("quality"),
        visuals=result.get("visuals"),
        trace_summary=result.get("trace_summary"),
        errors=result.get("errors", []),
        ui_event={
            "type": "execution_result",
            "operation": result.get("data", {}).get("operation") if isinstance(result.get("data"), dict) else None,
            "data": result.get("data"),
        },
    )


class CsvTransactionRow(BaseModel):
    description: str
    amount: float
    type: Optional[str] = "EXPENSE"
    transactionDate: Optional[str] = None
    vendor: Optional[str] = None


class CategorizeTransactionsRequest(BaseModel):
    rows: List[CsvTransactionRow]


def _rule_categorize(desc: str, txn_type: str) -> Dict[str, Any]:
    text = (desc or "").lower()
    if txn_type == "INCOME" or any(w in text for w in ("neft cr", "rtgs cr", "payment received", "invoice", "settlement", "razorpay", "stripe")):
        return {"category": "payment_received" if txn_type == "INCOME" else "uncategorized", "itcEligible": False, "confidence": 0.9}
    rules = [
        ("salaries", ("salary", "payroll", "wages", "stipend", "epf", "esic", "tds on salary")),
        ("rent", ("rent", "lease", "coworking", "wework", "awfis", "office space")),
        ("software", ("aws", "amazon web", "gcp", "google cloud", "azure", "vercel", "render", "github", "zoho", "notion", "slack", "figma", "saas", "openai", "groq", "subscription")),
        ("fuel", ("hpcl", "bpcl", "iocl", "indian oil", "bharat petroleum", "petrol", "diesel", "fuel", "fastag", "toll")),
        ("travel", ("uber", "ola", "rapido", "indigo", "air india", "vistara", "irctc", "makemytrip", "hotel", "flight", "cab")),
        ("utilities", ("electricity", "msedcl", "bescom", "tata power", "adani electricity", "airtel", "jio", "vodafone", "broadband", "fiber", "internet", "water")),
        ("marketing", ("google ads", "meta ads", "facebook", "linkedin", "expo", "event", "marketing", "promotion", "branding")),
        ("hardware", ("schneider", "delta power", "polycab", "siemens", "abb", "cable", "charger", "rectifier", "switchgear", "hardware", "equipment", "components", "parts")),
    ]
    for cat, keywords in rules:
        if any(kw in text for kw in keywords):
            itc = cat in {"software", "hardware", "marketing", "rent"}
            return {"category": cat, "itcEligible": itc, "confidence": 0.88}
    return {"category": "uncategorized", "itcEligible": False, "confidence": 0.4}


@router.post("/categorize-transactions")
async def categorize_transactions(request: CategorizeTransactionsRequest, fastapi_request: Request):
    """AI-assisted categorization for imported bank statement CSV transactions."""
    auth_user_id = getattr(fastapi_request.state, "authenticated_user_id", None)
    if not auth_user_id:
        raise HTTPException(status_code=401, detail="Authentication required")

    rows = request.rows[:150]
    categorized = []
    ambiguous_indices = []

    for idx, row in enumerate(rows):
        t_type = (row.type or "EXPENSE").upper()
        guess = _rule_categorize(row.description, t_type)
        vendor = (row.vendor or "").strip()
        if not vendor and row.description:
            parts = [p.strip() for p in row.description.replace("/", " ").replace("-", " ").split() if len(p.strip()) > 2]
            vendor = " ".join(parts[:3])[:40]
        item = {
            "index": idx,
            "description": row.description,
            "amount": abs(float(row.amount or 0)),
            "type": t_type,
            "transactionDate": row.transactionDate,
            "vendor": vendor or "Unknown Vendor",
            "category": guess["category"],
            "itcEligible": guess["itcEligible"],
            "confidence": guess["confidence"],
        }
        categorized.append(item)
        if guess["category"] == "uncategorized" and t_type == "EXPENSE":
            ambiguous_indices.append(idx)

    # Use LLM in one batched call for ambiguous rows when available
    if ambiguous_indices:
        try:
            import json as _json
            from app.llm.multi_provider import llm_client

            sample_lines = "\n".join(
                f"{idx}: {categorized[idx]['description']} (Rs.{categorized[idx]['amount']:.0f})"
                for idx in ambiguous_indices[:25]
            )
            prompt = (
                "Categorize these Indian business bank transactions into ONE of: "
                "hardware, salaries, fuel, rent, software, utilities, marketing, travel, uncategorized.\n"
                "Return ONLY valid JSON array of objects: "
                "[{\"index\": number, \"category\": string, \"vendor\": string, \"itcEligible\": boolean}]\n\n"
                f"{sample_lines}"
            )
            raw = await asyncio.wait_for(
                llm_client.simple_completion(prompt=prompt, task_type="simple", max_tokens=600),
                timeout=8.0,
            )
            cleaned = (raw or "").strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            parsed = _json.loads(cleaned)
            allowed = {"hardware", "salaries", "fuel", "rent", "software", "utilities", "marketing", "travel", "uncategorized"}
            if isinstance(parsed, list):
                for entry in parsed:
                    i = entry.get("index")
                    if isinstance(i, int) and 0 <= i < len(categorized):
                        cat = str(entry.get("category", "")).lower()
                        if cat in allowed:
                            categorized[i]["category"] = cat
                            categorized[i]["confidence"] = 0.82
                        if entry.get("vendor"):
                            categorized[i]["vendor"] = str(entry["vendor"])[:40]
                        if isinstance(entry.get("itcEligible"), bool):
                            categorized[i]["itcEligible"] = entry["itcEligible"]
        except Exception as exc:
            logger.warning("csv_llm_categorize_fallback", error=str(exc))

    return {"success": True, "items": categorized}


@router.get("/health")
async def health_check():
    """Check orchestrator health and list available executors"""
    return {
        "status": "healthy",
        "orchestrator": "executor_orchestrator",
        "executors": [role.value for role in master_orchestrator.executors.keys()],
        "llm_providers": ["groq", "cerebras", "gemini"],
    }


@router.post("/heartbeat/run")
async def run_heartbeat_now(org_id: str = Query(...), user_id: Optional[str] = Query(None)):
    """Run autonomous agent cycles for one organization on demand."""
    if not heartbeat_scheduler.executors:
        heartbeat_scheduler.register_executor("finance_executor", FinanceExecutor())
        heartbeat_scheduler.register_executor("compliance_executor", ComplianceExecutor())
        heartbeat_scheduler.register_executor("collections_executor", CollectionsExecutor())
        heartbeat_scheduler.register_executor("treds_executor", TReDSExecutor())
        heartbeat_scheduler.register_executor("growth_executor", GrowthExecutor())

    results = {}
    for name, executor in heartbeat_scheduler.executors.items():
        result = await executor.run_autonomous_cycle(org_id=org_id, user_id=user_id)
        results[name] = result.to_dict() if hasattr(result, "to_dict") else result

    return {"success": True, "org_id": org_id, "results": results}


@router.post("/briefing/morning")
async def generate_morning_briefing(org_id: str = Query(...), user_id: Optional[str] = Query(None)):
    """Generate CEO morning briefing for one organization."""
    return await master_orchestrator.generate_morning_briefing(org_id=org_id, user_id=user_id)


@router.post("/briefing/evening")
async def generate_evening_summary(org_id: str = Query(...), user_id: Optional[str] = Query(None)):
    """Generate CEO evening summary for one organization."""
    return await master_orchestrator.generate_evening_summary(org_id=org_id, user_id=user_id)


@router.get("/trace/{task_id}")
async def get_quality_trace(task_id: str):
    """Inspect the full execution trace for a request (intent -> ... -> response)."""
    trace = trace_store.get(task_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace.to_dict()


@router.get("/traces")
async def get_recent_traces(
    org_id: Optional[str] = None, limit: int = Query(default=20, ge=1, le=100)
):
    """Recent execution traces for observability dashboards."""
    return {"traces": trace_store.recent(org_id=org_id, limit=limit)}


@router.get("/activity")
async def get_activity(org_id: Optional[str] = None, limit: int = 50):
    """Recent live agent activity for dashboard polling."""
    return {
        "events": await activity_stream.get_events(org_id=org_id, limit=limit),
        "summary": await activity_stream.get_summary(org_id=org_id),
    }


@router.websocket("/activity/ws")
async def activity_websocket(websocket: WebSocket, org_id: Optional[str] = None):
    """WebSocket stream for live agent activity."""
    await websocket.accept()
    await activity_stream.subscribe(websocket, org_id=org_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await activity_stream.unsubscribe(websocket, org_id=org_id)


@router.get("/activity/sse")
async def activity_sse(org_id: Optional[str] = None):
    """Server-sent events fallback for live agent activity."""

    async def stream():
        last_seen = 0
        while True:
            events = await activity_stream.get_events(org_id=org_id, limit=100)
            for event in events[last_seen:]:
                yield f"event: activity\ndata: {event}\n\n"
            last_seen = len(events)
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream")
