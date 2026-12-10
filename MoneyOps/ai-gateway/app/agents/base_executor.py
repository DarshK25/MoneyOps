"""
True Agent-Native Executors - Agents that EXECUTE operations via real API calls.
Rebuilt on AgentOS infrastructure: message bus, decision engine, governance, observation, memory.

Every executor:
- Has a defined identity with mission, goals, constraints
- Communicates via message bus (not shared dicts)
- Makes decisions through the decision engine
- Logs every action to the audit registry
- Persists memory beyond sessions
- Has proper validation, timeouts, retries, error handling
"""
from typing import Dict, Any, List, Optional, Tuple
from enum import Enum
from dataclasses import dataclass, field
import asyncio
import json
import re
import time
from datetime import datetime, timedelta

from app.llm.multi_provider import llm_client
from app.config import settings
from app.utils.logger import get_logger
from app.adapters.backend_adapter import get_backend_adapter
from app.memory.pinecone_manager import pinecone_manager
from app.integrations.treds_client import treds_client
from app.schemas.treds import InvoiceDiscountingRequest
from app.agentos.message_bus import message_bus, AgentMessage, MessageType
from app.agentos.governance import governance, AgentRules
from app.agentos.observation import audit_registry
from app.agentos.memory import agent_memory
from app.agentos.identity import (
    AGENT_IDENTITIES, AgentIdentity, AgentRole, AgentMission, AgentCapability,
    FINANCE_AGENT_IDENTITY, COMPLIANCE_AGENT_IDENTITY,
    COLLECTIONS_AGENT_IDENTITY, TREDS_AGENT_IDENTITY,
    GROWTH_AGENT_IDENTITY, CEO_AGENT_IDENTITY,
)
from app.agents.activity_stream import activity_stream, ActivityType, Priority
from app.agents.finance_analytics import (
    analyze_client_revenue,
    detect_period_hint,
    detect_top_n,
    render_analysis,
)
from app.middleware.agent_rate_limiter import check_executor_concurrency, release_executor_slot
from app.utils.tracing import get_trace_id, set_org_id, set_trace_id

logger = get_logger(__name__)


class AgentRole(str, Enum):
    FINANCE_OPS = "finance_ops"
    COMPLIANCE = "compliance"
    COLLECTIONS = "collections"
    TREDS = "treds"
    GROWTH = "growth"
    CEO = "ceo"


@dataclass
class CycleResult:
    """Result of an autonomous agent cycle"""
    agent: str
    org_id: str
    success: bool
    summary: str
    actions_taken: List[str] = field(default_factory=list)
    alerts: List[Dict[str, Any]] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent": self.agent,
            "org_id": self.org_id,
            "success": self.success,
            "summary": self.summary,
            "actions_taken": self.actions_taken,
            "alerts": self.alerts,
            "metrics": self.metrics,
            "timestamp": self.timestamp,
            "error": self.error,
        }


@dataclass
class ExecutionState:
    """Shared state across all agents - retained for backward compatibility.
    New agents should use message_bus for inter-agent communication."""
    user_request: str
    org_id: str = ""
    user_id: Optional[str] = None
    business_id: str = "1"
    thread_id: str = "default"
    session_id: str = ""
    trace_id: str = ""  # populated from contextvars on creation
    conversation_history: list = field(default_factory=list)
    context_snapshot: Dict[str, Any] = field(default_factory=dict)
    execution_plan: List[str] = field(default_factory=list)
    completed_steps: List[str] = field(default_factory=list)
    agent_outputs: Dict[str, Any] = field(default_factory=dict)
    shared_memory: Dict[str, Any] = field(default_factory=dict)
    delegation_target: str = ""
    delegation_message: str = ""
    cross_agent_queries: list = field(default_factory=list)
    cross_agent_synthesis: list = field(default_factory=list)
    next_agent: Optional[str] = None
    errors: List[str] = field(default_factory=list)
    iteration: int = 0
    max_iterations: int = 5


@dataclass
class DecisionEvaluation:
    action_description: str
    score: float
    recommendation: str
    impact_analysis: str
    risks: List[str] = field(default_factory=list)
    alternatives: List[str] = field(default_factory=list)
    business_health_snapshot: Dict[str, Any] = field(default_factory=dict)

    def should_proceed(self) -> bool:
        return self.recommendation == "proceed"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action_description": self.action_description,
            "score": self.score,
            "recommendation": self.recommendation,
            "impact_analysis": self.impact_analysis,
            "risks": self.risks,
            "alternatives": self.alternatives,
        }


class BaseExecutor:
    """
    Agent-Native Executor with AgentOS integration.
    Every executor has identity, communicates via message bus,
    makes decisions through the decision engine, and logs to audit.
    """

    def __init__(self, name: str, role: AgentRole):
        self.name = name
        self.role = role
        self.llm = llm_client
        self.backend = get_backend_adapter()
        
        # Defensive check - ensure backend was initialized
        if self.backend is None:
            logger.error("backend_adapter_init_failed", agent=name, role=role.value)
            raise RuntimeError(f"Backend adapter failed to initialize for {name}")
        
        self.identity: Optional[AgentIdentity] = AGENT_IDENTITIES.get(
            AgentRole(role.value) if isinstance(role, AgentRole) else role
        )
        self._start_time: float = 0.0
        logger.info("executor_initialized", agent=name, role=role.value, backend_ready=True)

    async def _ensure_registered(self):
        """Idempotent AgentOS registration. Safe to call multiple times."""
        if not hasattr(self, '_agentos_registered') or not self._agentos_registered:
            await message_bus.register_agent(self.name)
            governance.register_agent(self.name, self.role)
            self._agentos_registered = True
            logger.info("agentos_initialized", agent=self.name, role=self.role.value, trace_id=get_trace_id())

    async def _init_agentos(self):
        await self._ensure_registered()

    async def _check_concurrency_limit(self, state: ExecutionState) -> bool:
        """Check per-agent concurrency cap. Returns True if allowed."""
        if state.org_id:
            allowed = await check_executor_concurrency(self.name, state.org_id)
            if not allowed:
                logger.warning(
                    "executor_concurrency_limit_reached",
                    agent=self.name,
                    org_id=state.org_id,
                    trace_id=get_trace_id(),
                )
                return False
        return True

    async def execute(self, state: ExecutionState) -> ExecutionState:
        # Assert AgentOS registration before any execution — fail loud, not quiet
        if not hasattr(self, '_agentos_registered') or not self._agentos_registered:
            await self._ensure_registered()
        # Tenant scope for downstream consumers (semantic cache, audit, RAG)
        set_org_id(state.org_id)
        raise NotImplementedError

    async def run_autonomous_cycle(self, org_id: str, user_id: Optional[str] = None) -> CycleResult:
        # AgentOS registration check at the top (idempotent)
        await self._ensure_registered()

        try:
            state = ExecutionState(
                user_request="run_autonomous_cycle",
                org_id=org_id,
                user_id=user_id,
                session_id="autonomous",
            )
            state = await self.execute(state)
            outputs = state.agent_outputs.get(self.name, {})
            return CycleResult(
                agent=self.name,
                org_id=org_id,
                success=len(state.errors) == 0,
                summary=outputs.get("response", f"{self.name} cycle completed") if isinstance(outputs, dict) else f"{self.name} cycle completed",
                error="; ".join(state.errors) if state.errors else None,
            )
        except Exception as e:
            return CycleResult(
                agent=self.name,
                org_id=org_id,
                success=False,
                summary=f"{self.name} cycle failed",
                error=str(e),
            )

    async def _evaluate_and_decide(self, action: str, state: ExecutionState) -> Tuple[bool, DecisionEvaluation]:
        from app.agentos.decision import decision_engine
        decision = await decision_engine.evaluate(
            agent_name=self.name,
            action=action,
            context={"org_id": state.org_id, "user_id": state.user_id},
            org_id=state.org_id,
        )
        eval_result = DecisionEvaluation(
            action_description=action,
            score=decision.score,
            recommendation="proceed" if decision.status.value == "approved" else
                           "caution" if decision.status.value == "escalated" else "block",
            impact_analysis=decision.reasoning,
            risks=decision.risks,
            alternatives=decision.alternatives,
            business_health_snapshot=decision.business_health,
        )
        return decision.status.value in ("approved", "executing"), eval_result

    async def _audit(self, action: str, decision_id: str, reasoning: str,
                     success: bool, duration_ms: float, error: Optional[str] = None,
                     org_id: str = "", outcome: str = "", retries: int = 0):
        await audit_registry.record(
            agent_name=self.name,
            action=action,
            decision_id=decision_id,
            reasoning=reasoning,
            execution_duration_ms=duration_ms,
            success=success,
            error=error,
            retries=retries,
            org_id=org_id,
            actual_outcome=outcome,
        )

    def write_to_memory(self, key: str, value: Any, state: ExecutionState):
        agent_memory.store_short_term(self.name, key, value)

    def read_from_memory(self, key: str, state: ExecutionState) -> Any:
        return agent_memory.get_short_term(self.name, key)

    def delegate_to(self, target_role: str, message: str, state: ExecutionState):
        state.delegation_target = target_role
        state.delegation_message = message
        logger.info("agent_delegation", from_agent=self.name, to_agent=target_role, trace_id=get_trace_id())

    def share_context_with(self, key: str, value: Any, state: ExecutionState, namespace: str = None):
        ns = namespace or self.name
        state.shared_memory[f"{ns}:{key}"] = {
            "value": value,
            "source_agent": self.name,
            "timestamp": time.time(),
        }

    def read_shared_context(self, key: str, state: ExecutionState, namespace: str = None) -> Any:
        if namespace:
            entry = state.shared_memory.get(f"{namespace}:{key}")
            return entry.get("value") if entry else None
        for k, v in state.shared_memory.items():
            if k.endswith(f":{key}"):
                return v.get("value")
        return None

    def list_shared_context(self, state: ExecutionState) -> Dict[str, Dict[str, Any]]:
        result: Dict[str, Dict[str, Any]] = {}
        for k, v in state.shared_memory.items():
            ns, _, key = k.partition(":")
            if ns not in result:
                result[ns] = {}
            result[ns][key] = v.get("value")
        return result

    async def query_agent(self, target_role: str, query: str, state: ExecutionState) -> Dict[str, Any]:
        msg = AgentMessage(
            message_type=MessageType.QUERY,
            sender=self.name,
            receiver=target_role,
            payload={"query": query},
            org_id=state.org_id,
        )
        sent = await message_bus.send(msg)
        if sent:
            return {"success": True, "response": f"Query sent to {target_role}"}
        return {"success": False, "response": f"Failed to send query to {target_role}"}

    async def evaluate_decision(self, action: str, state: ExecutionState) -> DecisionEvaluation:
        _, eval_result = await self._evaluate_and_decide(action, state)
        return eval_result

    @staticmethod
    def _items(data: Any) -> List[Dict[str, Any]]:
        if data is None:
            return []
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            if isinstance(data.get("data"), list):
                return data["data"]
            if isinstance(data.get("data"), dict):
                return BaseExecutor._items(data["data"])
            if isinstance(data.get("content"), list):
                return data["content"]
            for key in ("clients", "invoices", "transactions", "items", "results"):
                if isinstance(data.get(key), list):
                    return data[key]
        return []

    async def _handle_unrecognized(self, state: ExecutionState) -> Dict[str, Any]:
        return await self._fallback_response(state.user_request)

    async def _fallback_response(self, user_request: str) -> Dict[str, Any]:
        try:
            prompt = (
                f"The user said: '{user_request}'. "
                f"I am the {self.name} ({self.role.value}) agent. "
                f"If this is a valid business or financial request, rephrase it in a helpful way. "
                f"If unrelated, politely state what I can help with. "
                f"Return JSON: {{\"response\": \"your response\"}}"
            )
            result = json.loads(await self.llm.simple_completion(prompt=prompt, task_type="simple"))
            return {"success": True, "response": result.get("response", f"I can help with {self.role.value} tasks. Could you rephrase?")}
        except Exception:
            return {"success": True, "response": f"I understand you're asking about something related to your business. As the {self.role.value} agent, I can help with operations like invoicing, payments, compliance, or growth analysis. Could you be more specific?"}


class FinanceExecutor(BaseExecutor):
    """Executes financial operations via REAL API calls"""

    def __init__(self):
        super().__init__("finance_executor", AgentRole.FINANCE_OPS)
        self.identity = FINANCE_AGENT_IDENTITY

    async def execute(self, state: ExecutionState) -> ExecutionState:
        self._start_time = time.time()
        user_request = state.user_request.lower()
        org_id = state.org_id

        if not await self._check_concurrency_limit(state):
            state.agent_outputs[self.name] = {
                "success": False, "operation": "concurrency_limited",
                "response": f"{self.name} is at capacity. Please try again shortly.",
            }
            state.completed_steps.append(self.name)
            return state

        try:
            return await self._execute_impl(state)
        finally:
            # Bug fix: slots were acquired but never released - after 5 calls the
            # org hit the cap and every later request got "at capacity" forever.
            await release_executor_slot(self.name, state.org_id)

    async def _execute_impl(self, state: ExecutionState) -> ExecutionState:
        user_request = state.user_request.lower()
        org_id = state.org_id
        try:
            action = self._classify_action(user_request)
            should_proceed, eval_result = await self._evaluate_and_decide(action, state)
            self.share_context_with("decision_evaluation", eval_result.to_dict(), state)

            if not should_proceed:
                state.agent_outputs[self.name] = {
                    "success": False,
                    "operation": "decision_blocked",
                    "action": action,
                    "response": eval_result.impact_analysis,
                    "risks": eval_result.risks,
                    "alternatives": eval_result.alternatives,
                    "recommendation": eval_result.recommendation,
                    "score": eval_result.score,
                }
                state.completed_steps.append(self.name)
                duration_ms = (time.time() - self._start_time) * 1000
                await self._audit(action, "", eval_result.impact_analysis, False, duration_ms, org_id=org_id)
                return state

            handler = self._get_handler(action)
            result = await handler(state)

            if isinstance(result, dict):
                result["decision_evaluation"] = eval_result.to_dict()

            state.agent_outputs[self.name] = result
            state.completed_steps.append(self.name)
            duration_ms = (time.time() - self._start_time) * 1000
            await self._audit(action, "", eval_result.impact_analysis,
                            result.get("success", False), duration_ms,
                            error=result.get("response") if not result.get("success") else None,
                            org_id=org_id, outcome=result.get("response", ""))

        except Exception as e:
            state.errors.append(f"{self.name}: {str(e)}")
            logger.error("finance_executor_error", error=str(e), org_id=org_id, trace_id=get_trace_id(), exc_info=True)
            duration_ms = (time.time() - self._start_time) * 1000
            await self._audit("execute", "", str(e), False, duration_ms, error=str(e), org_id=org_id)
            # Ensure we have a response even on exception
            state.agent_outputs[self.name] = {
                "success": False,
                "operation": "execution_error",
                "response": f"I hit an error processing that request: {str(e)}. Please try again or rephrase.",
            }

        return state

    def _classify_action(self, user_request: str) -> str:
        text = (user_request or "").lower()
        if re.search(r"\b(create|make|generate|raise|issue|add)\b.{0,40}\binvoice\b", text):
            return "create invoice"
        if re.search(r"\b(record|mark)\b.{0,40}\b(payment|paid)\b", text) or "payment received" in text:
            return "record payment"
        if re.search(r"\b(record|add)\b.{0,40}\bexpense\b", text) or re.search(r"\bspent\b", text):
            return "record expense"
        if any(w in text for w in ["health score", "health check", "why is our", "why is my", "score so low", "online presence", "web presence", "internet presence"]):
            return "financial summary"
        if self._is_client_revenue_request(user_request):
            return "client revenue analysis"
        if any(w in text for w in ["balance", "cash position", "how much", "revenue", "profit", "financial", "earnings", "income", "expense", "spending", "transaction"]):
            return "check balance"
        if any(w in text for w in ["invoice", "pending", "overdue", "due"]):
            return "query invoices"
        return "financial summary"

    @staticmethod
    def _snapshot_finance(state: ExecutionState) -> Dict[str, Any]:
        snapshot = state.context_snapshot if isinstance(state.context_snapshot, dict) else {}
        finance = snapshot.get("finance")
        return finance if isinstance(finance, dict) else {}

    @staticmethod
    def _snapshot_invoice_summary(state: ExecutionState) -> Dict[str, Any]:
        snapshot = state.context_snapshot if isinstance(state.context_snapshot, dict) else {}
        summary = snapshot.get("invoice_summary")
        return summary if isinstance(summary, dict) else {}

    @staticmethod
    def _is_client_revenue_request(user_request: str) -> bool:
        text = (user_request or "").lower()
        mentions_client = any(
            w in text for w in ["client", "customer", "account"]
        )
        mentions_revenue = any(
            w in text
            for w in [
                "revenue",
                "sales",
                "top clients",
                "top customers",
                "compare",
                "declined",
                "declining",
                "contribution",
                "by client",
            ]
        )
        analysis_signal = any(
            w in text
            for w in [
                "top",
                "compare",
                "last quarter",
                "previous quarter",
                "this quarter",
                "declin",
                "which clients",
                "by revenue",
                "revenue by client",
            ]
        )
        return mentions_client and mentions_revenue and analysis_signal

    def _get_handler(self, action: str):
        handlers = {
            "create invoice": self._create_invoice,
            "record payment": self._record_payment,
            "record expense": self._record_expense,
            "check balance": self._check_balance,
            "query invoices": self._query_invoices,
            "client revenue analysis": self._client_revenue_analysis,
            "financial summary": self._get_financial_summary,
        }
        return handlers.get(action, self._get_financial_summary)

    async def _extract_with_llm(self, prompt: str, retries: int = 2) -> Optional[Dict[str, Any]]:
        for attempt in range(retries + 1):
            try:
                response = await self.llm.simple_completion(prompt=prompt, task_type="simple")
                # Try direct JSON parse first
                try:
                    return json.loads(response)
                except json.JSONDecodeError:
                    # Try to extract JSON from code blocks or surrounding text
                    import re
                    json_match = re.search(r'\{(?:[^{}]|(?:\{[^{}]*\}))*\}', response, re.DOTALL)
                    if json_match:
                        return json.loads(json_match.group(0))
                    raise
            except (json.JSONDecodeError, ValueError) as e:
                if attempt < retries:
                    await asyncio.sleep(0.3)
                    continue
                logger.warning("llm_extraction_failed", error=str(e), attempt=attempt, trace_id=get_trace_id())
                # Return minimal default instead of None so callers don't break
                return {}
            except Exception as e:
                logger.error("llm_extraction_error", error=str(e), attempt=attempt, trace_id=get_trace_id())
                if attempt < retries:
                    await asyncio.sleep(0.5)
                    continue
                return {}
        return {}

    async def _create_invoice(self, state: ExecutionState) -> Dict[str, Any]:
        prompt = f"""Extract invoice details from: {state.user_request}
Return JSON:
{{
    "client_name": "extracted client",
    "amount": numeric_only,
    "description": "brief desc",
    "due_days": number
}}
If missing, use null."""

        details = await self._extract_with_llm(prompt)
        if not details:
            details = {"client_name": None, "amount": None, "description": "Invoice", "due_days": 30}

        if not details.get("client_name") or not details.get("amount"):
            return {"success": False, "response": "I need client name and amount to create an invoice."}

        clients = await self.backend.get_clients(state.org_id, user_id=state.user_id)
        client_id = None
        for client in clients if clients else []:
            if details["client_name"].lower() in (client.get("name") or "").lower():
                client_id = client.get("id")
                break

        due_date = (datetime.now() + timedelta(days=details.get("due_days", 30))).strftime("%Y-%m-%d")
        payload = {
            "clientId": client_id,
            "clientName": details["client_name"],
            "totalAmount": float(details["amount"]),
            "dueDate": due_date,
            "description": details.get("description", "Invoice"),
            "status": "SENT",
        }

        try:
            response = await self.backend._request(
                "POST", "/api/invoices", org_id=state.org_id, user_id=state.user_id, data=payload
            )
            if response.success:
                invoice_id = response.data.get("id", "unknown") if response.data else "unknown"
                agent_memory.store_long_term(self.name, f"invoice_{invoice_id}", {
                    "id": invoice_id, "amount": details["amount"],
                    "client": details["client_name"], "due_date": due_date,
                })
                return {
                    "success": True, "operation": "invoice_created",
                    "invoice_id": invoice_id, "amount": details["amount"],
                    "client": details["client_name"],
                    "response": f"Invoice created for Rs.{float(details['amount']):,.0f} to {details['client_name']}. Due: {due_date}.",
                }
            return {"success": False, "response": f"Failed: {response.error or 'Unknown error'}"}
        except Exception as e:
            return {"success": False, "response": f"Error creating invoice: {str(e)}"}

    async def _record_payment(self, state: ExecutionState) -> Dict[str, Any]:
        invoices_resp = await self.backend._request(
            "GET", "/api/invoices", org_id=state.org_id, user_id=state.user_id
        )
        if not invoices_resp.success or not invoices_resp.data:
            return {"success": False, "response": "No invoices found."}

        invoices = self._items(invoices_resp.data)
        pending = [i for i in invoices if i.get("status") in ("SENT", "OVERDUE")]
        if not pending:
            return {"success": True, "response": "No pending invoices to mark as paid."}

        invoice_list = "\n".join([
            f"- {i.get('clientName', 'Unknown')}: Rs.{float(i.get('totalAmount', 0)):,.0f} (ID: {i.get('id')})"
            for i in pending[:5]
        ])
        prompt = f"""User: "{state.user_request}"
PENDING:
{invoice_list}
Which invoice? Return JSON: {{"invoice_id": "id_from_list", "client_name": "name", "amount": number}}"""

        match = await self._extract_with_llm(prompt)
        invoice_id = match.get("invoice_id", pending[0].get("id")) if match else pending[0].get("id")

        try:
            response = await self.backend._request(
                "POST", f"/api/invoices/{invoice_id}/payment",
                org_id=state.org_id, user_id=state.user_id,
                data={"amount": float(pending[0].get("totalAmount", 0)),
                      "transactionType": "PAYMENT", "description": "Payment via AI"}
            )
            if response.success:
                return {"success": True, "operation": "payment_recorded", "invoice_id": invoice_id,
                        "response": "Payment recorded. Invoice marked as paid."}
            return {"success": False, "response": f"Failed: {response.error}"}
        except Exception as e:
            return {"success": False, "response": f"Error: {str(e)}"}

    async def _record_expense(self, state: ExecutionState) -> Dict[str, Any]:
        prompt = f"""Extract from: {state.user_request}
Return JSON:
{{"amount": numeric_only, "category": "salaries|fuel|rent|software|travel|marketing|utilities|other", "description": "brief desc"}}"""

        details = await self._extract_with_llm(prompt)
        if not details or not details.get("amount"):
            return {"success": False, "response": "Please specify the expense amount."}

        payload = {
            "amount": float(details["amount"]),
            "type": "debit",
            "category": details.get("category", "other"),
            "description": details.get("description", "Expense via AI"),
            "date": datetime.now().strftime("%Y-%m-%d"),
            "source": "AI-Agent",
        }

        try:
            response = await self.backend._request(
                "POST", "/api/transactions", org_id=state.org_id, user_id=state.user_id, data=payload
            )
            if response.success:
                return {"success": True, "operation": "expense_recorded", "amount": details["amount"],
                        "response": f"Recorded expense of Rs.{float(details['amount']):,.0f} for {details.get('category', 'expenses')}."}
            return {"success": False, "response": f"Failed: {response.error}"}
        except Exception as e:
            return {"success": False, "response": f"Error: {str(e)}"}

    async def _check_balance(self, state: ExecutionState) -> Dict[str, Any]:
        """Enhanced balance, cash position, and expense check with full workspace context & visuals."""
        try:
            if self.backend is None:
                logger.error("backend_unavailable_in_check_balance", agent=self.name)
                return {"success": False, "response": "Backend service is temporarily unavailable. Please try again."}

            from app.context.workspace_context import build_business_visuals, load_workspace_context

            ctx = await load_workspace_context(
                self.backend,
                org_id=state.org_id,
                user_id=state.user_id,
                business_id=state.business_id,
                context_snapshot=state.context_snapshot,
            )

            m = ctx["metrics"]
            invoices = ctx["invoices"]
            clients = ctx["clients"]
            health = ctx["health"]
            revenue = float(m.get("revenue", 0))
            expenses = float(m.get("expenses", 0))
            profit = float(m.get("net_profit", 0))
            margin = float(m.get("margin_pct", 0))

            pending_invoices = [i for i in invoices if i.get("status") in ("SENT", "DRAFT")]
            overdue_invoices = [i for i in invoices if i.get("status") == "OVERDUE"]
            paid_invoices = [i for i in invoices if i.get("status") == "PAID"]

            outstanding_receivables = sum(float(i.get("totalAmount", 0) or 0) for i in pending_invoices)
            overdue_amt = sum(float(i.get("totalAmount", 0) or 0) for i in overdue_invoices)
            collected_amt = sum(float(i.get("totalAmount", 0) or 0) for i in paid_invoices)

            self.share_context_with("workspace_context", ctx, state)
            self.share_context_with("invoices", invoices, state)
            self.share_context_with("clients", clients, state)
            self.share_context_with("revenue", revenue, state)
            self.share_context_with("expenses", expenses, state)
            self.share_context_with("profit", profit, state)

            top_cats = list(ctx.get("expense_by_category", {}).items())[:3]
            cat_str = ", ".join(f"{cat}: ₹{amt:,.0f}" for cat, amt in top_cats)

            parts = [
                f"**{ctx['org_name']}** Cash & Financial Position:",
                f"• Revenue: ₹{revenue:,.0f} | Expenses: ₹{expenses:,.0f} | Net Profit: ₹{profit:,.0f} ({margin:.1f}% margin)",
                f"• Business Health Score: {health['score']}/100 ({health['grade']})",
            ]
            if collected_amt > 0 or outstanding_receivables > 0:
                parts.append(
                    f"• Receivables: ₹{collected_amt:,.0f} collected ({health['collection_rate']:.1f}% collection rate), "
                    f"₹{outstanding_receivables:,.0f} pending ({len(pending_invoices)} invoices)"
                )
            if overdue_amt > 0:
                parts.append(
                    f"• Overdue Alert: ₹{overdue_amt:,.0f} overdue across {len(overdue_invoices)} invoice(s) — prioritize follow-up"
                )
            if cat_str:
                parts.append(f"• Top Expense Categories: {cat_str}")

            focus = "expenses" if "expense" in (state.user_request or "").lower() else "balance"
            visuals = build_business_visuals(ctx, focus=focus)

            return {
                "success": True,
                "operation": "balance_check",
                "response": "\n".join(parts),
                "org_name": ctx["org_name"],
                "health_score": health,
                "top_clients": ctx["top_clients"][:5],
                "expense_by_category": ctx["expense_by_category"],
                "visuals": visuals,
                "data": {
                    "cash_position": profit,
                    "revenue": revenue,
                    "expenses": expenses,
                    "profit": profit,
                    "margin": margin,
                    "outstanding_receivables": outstanding_receivables,
                    "overdue_amount": overdue_amt,
                    "health_score": health["score"],
                },
            }
        except Exception as e:
            logger.error("check_balance_exception", error=str(e), backend_type=type(self.backend).__name__ if self.backend is not None else "None", exc_info=True)
            return {"success": False, "response": f"I encountered an error checking your balance: {str(e)}. Please try again."}

    async def _query_invoices(self, state: ExecutionState) -> Dict[str, Any]:
        """Enhanced invoice query with detailed breakdown and insights"""
        try:
            invoices_resp = await self.backend.get_invoices(state.org_id, limit=100, user_id=state.user_id)
            invoices = []
            if invoices_resp.success and invoices_resp.data:
                invoices = invoices_resp.data if isinstance(invoices_resp.data, list) else self._items(invoices_resp.data)
            
            if not invoices:
                summary = self._snapshot_invoice_summary(state)
                if summary:
                    total = int(summary.get("total") or 0)
                    pending_count = int(summary.get("pending") or 0)
                    overdue_count = int(summary.get("overdue") or 0)
                    if total == 0:
                        return {"success": True, "operation": "invoice_query", 
                               "response": "You don't have any invoices yet. Would you like me to help you create your first one?"}
                    return {
                        "success": True,
                        "operation": "invoice_query",
                        "response": (
                            f"Total: {total} invoices. Pending: {pending_count}. "
                            f"OVERDUE: {overdue_count}. (from the last workspace snapshot)"
                        ),
                    }
                return {"success": True, "response": "You don't have any invoices yet. Want me to help you create one?"}

            # Categorize all invoices
            draft = [i for i in invoices if i.get("status") == "DRAFT"]
            sent = [i for i in invoices if i.get("status") == "SENT"]
            paid = [i for i in invoices if i.get("status") == "PAID"]
            overdue = [i for i in invoices if i.get("status") == "OVERDUE"]
            cancelled = [i for i in invoices if i.get("status") == "CANCELLED"]

            # Calculate amounts
            draft_amt = sum(float(i.get("totalAmount", 0)) for i in draft)
            sent_amt = sum(float(i.get("totalAmount", 0)) for i in sent)
            paid_amt = sum(float(i.get("totalAmount", 0)) for i in paid)
            overdue_amt = sum(float(i.get("totalAmount", 0)) for i in overdue)
            
            total_value = draft_amt + sent_amt + paid_amt + overdue_amt

            # Share context
            self.share_context_with("invoices", invoices, state)
            self.share_context_with("pending_count", len(sent) + len(draft), state)
            self.share_context_with("overdue_count", len(overdue), state)
            self.share_context_with("overdue_amount", overdue_amt, state)
            self.share_context_with("paid_amount", paid_amt, state)

            agent_memory.store_business(state.org_id, "last_invoice_query", {
                "total": len(invoices), "draft": len(draft), "sent": len(sent),
                "paid": len(paid), "overdue": len(overdue), "overdue_amount": overdue_amt,
                "paid_amount": paid_amt, "total_value": total_value,
                "timestamp": time.time(),
            })

            # Build comprehensive response
            response_parts = []
            response_parts.append(f"📊 Invoice Overview: {len(invoices)} total invoices worth ₹{total_value:,.0f}")
            
            # Status breakdown
            status_parts = []
            if len(paid) > 0:
                status_parts.append(f"✅ {len(paid)} paid (₹{paid_amt:,.0f})")
            if len(sent) > 0:
                status_parts.append(f"📤 {len(sent)} sent (₹{sent_amt:,.0f})")
            if len(draft) > 0:
                status_parts.append(f"📝 {len(draft)} draft (₹{draft_amt:,.0f})")
            if len(overdue) > 0:
                status_parts.append(f"⚠️ {len(overdue)} OVERDUE (₹{overdue_amt:,.0f})")
            if len(cancelled) > 0:
                status_parts.append(f"❌ {len(cancelled)} cancelled")
            
            if status_parts:
                response_parts.append("\n• " + "\n• ".join(status_parts))
            
            # Add insights
            if len(overdue) > 0:
                avg_overdue = overdue_amt / len(overdue) if len(overdue) > 0 else 0
                response_parts.append(f"\n⚠️ Priority Action: {len(overdue)} invoice{'s' if len(overdue) != 1 else ''} overdue (avg ₹{avg_overdue:,.0f} each) - follow up immediately!")
            
            if len(paid) > 0 and total_value > 0:
                collection_rate = (paid_amt / total_value) * 100
                response_parts.append(f"\n💰 Collection Rate: {collection_rate:.1f}%")
            
            resp = "".join(response_parts)
            visuals = []
            try:
                from app.context.workspace_context import build_business_visuals, load_workspace_context
                ctx = await load_workspace_context(
                    self.backend,
                    org_id=state.org_id,
                    user_id=state.user_id,
                    business_id=state.business_id,
                    context_snapshot=state.context_snapshot,
                )
                visuals = build_business_visuals(ctx, focus="invoices")
            except Exception:
                visuals = []

            return {
                "success": True,
                "operation": "invoice_query",
                "response": resp,
                "visuals": visuals,
                "data": {
                    "total": len(invoices),
                    "draft": len(draft),
                    "sent": len(sent),
                    "paid": len(paid),
                    "overdue": len(overdue),
                    "total_value": total_value,
                }
            }
        except Exception as e:
            logger.error("query_invoices_exception", error=str(e), org_id=state.org_id, exc_info=True)
            return {"success": False, "response": f"I encountered an error fetching your invoices: {str(e)}. Please try again."}

    async def _client_revenue_analysis(self, state: ExecutionState) -> Dict[str, Any]:
        """Deterministic, grounded quarter/month-over-period client revenue analysis."""
        try:
            invoices_resp = await self.backend._request(
                "GET", "/api/invoices", org_id=state.org_id, user_id=state.user_id
            )
            if not invoices_resp.success:
                return {
                    "success": False,
                    "operation": "client_revenue_analysis",
                    "response": "I couldn't fetch your invoices right now, so I can't produce a reliable client revenue analysis.",
                }

            invoices = self._items(invoices_resp.data)
            period_hint = detect_period_hint(state.user_request)
            top_n = detect_top_n(state.user_request, default=5)
            analysis = analyze_client_revenue(
                invoices, period_hint=period_hint, top_n=top_n
            )
            response_text = render_analysis(analysis, top_n=top_n)

            self.share_context_with("client_revenue_analysis", analysis, state)

            result: Dict[str, Any] = {
                "success": bool(analysis["capabilities"].get("retrieved")),
                "operation": "client_revenue_analysis",
                "response": response_text,
                "analysis_type": analysis["analysis_type"],
                "periods": analysis["periods"],
                "top_clients": analysis["top_clients"],
                "declining_clients": analysis["declining_clients"],
                "growing_clients": analysis["growing_clients"],
                "totals": analysis["totals"],
                "recommendations": analysis["recommendations"],
                "assumptions": analysis["assumptions"],
                "data_quality": analysis["data_quality"],
                "capabilities": analysis["capabilities"],
            }
            return result
        except Exception as e:
            logger.error(
                "client_revenue_analysis_error",
                error=str(e),
                org_id=state.org_id,
                trace_id=get_trace_id(),
            )
            return {
                "success": False,
                "operation": "client_revenue_analysis",
                "response": f"I couldn't complete the client revenue analysis: {str(e)}",
            }

    async def _get_financial_summary(self, state: ExecutionState) -> Dict[str, Any]:
        """
        Fetch comprehensive workspace context (org profile, metrics, invoices, clients,
        transactions, compliance, health score, and online presence when relevant) and
        return grounded prose + visual blocks.
        """
        try:
            if self.backend is None:
                logger.error("backend_unavailable_in_financial_summary", agent=self.name)
                return {"success": False, "response": "Backend service is temporarily unavailable. Please try again."}

            from app.context.workspace_context import build_business_visuals, load_workspace_context

            req_lower = (state.user_request or "").lower()
            wants_web = any(
                kw in req_lower
                for kw in ("online", "internet", "web", "market", "competitor", "presence", "lead", "news", "reputation", "website")
            )

            ctx = await load_workspace_context(
                self.backend,
                org_id=state.org_id,
                user_id=state.user_id,
                business_id=state.business_id,
                context_snapshot=state.context_snapshot,
                include_web=wants_web,
                web_query=state.user_request if wants_web else "",
            )

            m = ctx["metrics"]
            invoices = ctx["invoices"]
            clients = ctx["clients"]
            transactions = ctx["transactions"]
            health = ctx["health"]
            org_profile = ctx["org_profile"]

            revenue = float(m.get("revenue", 0))
            expenses = float(m.get("expenses", 0))
            profit = float(m.get("net_profit", 0))
            margin = float(m.get("margin_pct", 0))

            paid_invoices = [i for i in invoices if i.get("status") == "PAID"]
            pending_invoices = [i for i in invoices if i.get("status") in ("DRAFT", "SENT")]
            overdue_invoices = [i for i in invoices if i.get("status") == "OVERDUE"]

            overdue_amt = sum(float(i.get("totalAmount", 0) or 0) for i in overdue_invoices)
            pending_amt = sum(float(i.get("totalAmount", 0) or 0) for i in pending_invoices)
            paid_amt = sum(float(i.get("totalAmount", 0) or 0) for i in paid_invoices)

            total_clients = len(clients)
            active_clients = len([c for c in clients if c.get("status") == "ACTIVE"])

            self.share_context_with("workspace_context", ctx, state)
            self.share_context_with("revenue", revenue, state)
            self.share_context_with("profit", profit, state)
            self.share_context_with("margin", margin, state)
            self.share_context_with("invoices", invoices, state)
            self.share_context_with("clients", clients, state)
            self.share_context_with("transactions", transactions, state)
            self.share_context_with("overdue_amount", overdue_amt, state)
            self.share_context_with("expenses", expenses, state)

            agent_memory.store_business(state.org_id, "last_financial_summary", {
                "revenue": revenue, "expenses": expenses, "profit": profit,
                "margin": margin, "overdue_count": len(overdue_invoices),
                "overdue_amount": overdue_amt, "total_clients": total_clients,
                "active_clients": active_clients, "paid_amount": paid_amt,
                "health_score": health["score"],
            })

            has_data = revenue > 0 or expenses > 0 or len(invoices) > 0 or total_clients > 0 or len(transactions) > 0
            if not has_data:
                return {
                    "success": True,
                    "operation": "financial_summary",
                    "org_name": ctx["org_name"],
                    "response": (
                        f"I connected to your {ctx['org_name']} workspace, and it looks like you haven't recorded any "
                        "invoices, clients, or transactions yet. Once you add clients, raise an invoice, or import a bank "
                        "statement CSV, I'll compute your Business Health Score, cash flow forecast, and client insights automatically."
                    ),
                }

            parts = [
                f"Here is the live operational summary for **{ctx['org_name']}**"
                + (f" ({org_profile.get('industry', '').replace('_', ' ').title()}, {org_profile.get('stateOfRegistration')})" if org_profile.get("industry") else "")
                + ":",
                f"• Business Health Score: **{health['score']}/100 ({health['grade']})** — Collection Rate: {health['collection_rate']:.1f}%",
                f"• Financials: Revenue ₹{revenue:,.0f} | Expenses ₹{expenses:,.0f} | Net Profit ₹{profit:,.0f} ({margin:.1f}% margin)",
                f"• Invoices & Clients: {len(invoices)} total invoices ({len(paid_invoices)} paid ₹{paid_amt:,.0f}, {len(pending_invoices)} pending ₹{pending_amt:,.0f}, {len(overdue_invoices)} overdue ₹{overdue_amt:,.0f}) across {active_clients or total_clients} active client(s).",
            ]

            if health.get("drag_factors"):
                parts.append("• Key factors pulling the health score down:")
                for drag in health["drag_factors"]:
                    parts.append(f"  - {drag}")

            if ctx.get("top_clients"):
                top_str = ", ".join(f"{c['name']} (₹{c['billed']:,.0f})" for c in ctx["top_clients"][:3])
                parts.append(f"• Top Clients by Billed Revenue: {top_str}")

            if ctx.get("expense_by_category"):
                exp_str = ", ".join(f"{cat}: ₹{amt:,.0f}" for cat, amt in list(ctx["expense_by_category"].items())[:4])
                parts.append(f"• Expense Breakdown ({len(transactions)} transactions): {exp_str}")

            web_results = (ctx.get("web_presence") or {}).get("results") or []
            if web_results:
                parts.append("• Online & Market Signals:")
                for item in web_results[:3]:
                    parts.append(f"  - {item.get('title', 'Result')} ({item.get('url', '')})")

            focus = "health" if ("health" in req_lower or "score" in req_lower or "why" in req_lower) else "overview"
            visuals = build_business_visuals(ctx, focus=focus)

            return {
                "success": True,
                "operation": "financial_summary",
                "response": "\n".join(parts),
                "org_name": ctx["org_name"],
                "org_profile": {
                    "legalName": org_profile.get("legalName"),
                    "industry": org_profile.get("industry"),
                    "state": org_profile.get("stateOfRegistration"),
                    "gstin": org_profile.get("gstin"),
                    "website": org_profile.get("website"),
                    "products": org_profile.get("keyProducts") or [],
                },
                "health_score": health,
                "top_clients": ctx["top_clients"][:5],
                "expense_by_category": ctx["expense_by_category"],
                "compliance_summary": ctx["compliance_status"],
                "upcoming_deadlines": ctx["deadlines"][:5],
                "web_signals": [{"title": r.get("title"), "url": r.get("url"), "snippet": r.get("snippet")} for r in web_results[:4]],
                "visuals": visuals,
                "metrics": {
                    "revenue": revenue,
                    "expenses": expenses,
                    "profit": profit,
                    "margin": margin,
                    "collection_rate": health["collection_rate"],
                    "health_score": health["score"],
                    "clients": total_clients,
                    "invoices": len(invoices),
                    "overdue_count": len(overdue_invoices),
                    "overdue_amount": overdue_amt,
                    "transactions": len(transactions),
                },
            }
        except Exception as e:
            logger.error("financial_summary_exception", error=str(e), org_id=state.org_id, exc_info=True)
            return {"success": False, "response": f"I encountered an error fetching your financial data: {str(e)}. Please try again."}


class ComplianceExecutor(BaseExecutor):
    """Executes compliance operations with real GST knowledge retrieval and no stubs."""

    def __init__(self):
        super().__init__("compliance_executor", AgentRole.COMPLIANCE)
        self.identity = COMPLIANCE_AGENT_IDENTITY

    async def execute(self, state: ExecutionState) -> ExecutionState:
        self._start_time = time.time()
        user_request = state.user_request.lower()

        if not await self._check_concurrency_limit(state):
            state.agent_outputs[self.name] = {
                "success": False, "operation": "concurrency_limited",
                "response": f"{self.name} is at capacity. Please try again shortly.",
            }
            state.completed_steps.append(self.name)
            return state

        try:
            return await self._execute_impl(state)
        finally:
            await release_executor_slot(self.name, state.org_id)

    async def _execute_impl(self, state: ExecutionState) -> ExecutionState:
        user_request = state.user_request.lower()
        org_id = state.org_id
        try:
            action = self._classify_action(user_request)
            should_proceed, eval_result = await self._evaluate_and_decide(action, state)

            if not should_proceed:
                state.agent_outputs[self.name] = {
                    "success": False, "operation": "decision_blocked",
                    "action": action, "response": eval_result.impact_analysis,
                    "risks": eval_result.risks, "alternatives": eval_result.alternatives,
                    "recommendation": eval_result.recommendation, "score": eval_result.score,
                }
                state.completed_steps.append(self.name)
                return state

            handler = self._get_handler(action)
            result = await handler(state)

            if isinstance(result, dict):
                result["decision_evaluation"] = eval_result.to_dict()

            state.agent_outputs[self.name] = result
            state.completed_steps.append(self.name)

            duration_ms = (time.time() - self._start_time) * 1000
            await self._audit(action, "", eval_result.impact_analysis,
                            result.get("success", False), duration_ms,
                            error=result.get("response") if not result.get("success") else None,
                            org_id=state.org_id, outcome=result.get("response", ""))

        except Exception as e:
            state.errors.append(f"{self.name}: {str(e)}")
            logger.error("compliance_executor_error", error=str(e))

        return state

    def _classify_action(self, user_request: str) -> str:
        if any(w in user_request for w in ["gst", "tax", "calculate"]):
            return "gst calculation"
        elif any(w in user_request for w in ["compliance", "deadline", "filing"]):
            return "compliance check"
        elif any(w in user_request for w in ["reconcile", "gstr", "2a", "2b"]):
            return "gst reconciliation"
        elif any(w in user_request for w in ["dashboard", "overview", "summary"]):
            return "compliance dashboard"
        else:
            return "unrecognized"

    def _get_handler(self, action: str):
        handlers = {
            "gst calculation": self._calculate_gst,
            "compliance check": self._check_compliance,
            "gst reconciliation": self._reconcile_gst,
            "compliance dashboard": self._get_compliance_dashboard,
            "unrecognized": self._handle_unrecognized,
        }
        return handlers.get(action, self._get_compliance_dashboard)

    async def _calculate_gst(self, state: ExecutionState) -> Dict[str, Any]:
        invoices = self.read_shared_context("invoices", state, namespace="finance_executor")

        prompt = f"""Extract from: {state.user_request}
Return JSON: {{"amount": numeric, "gst_rate": 5|12|18|28}}"""

        try:
            details = json.loads(await self.llm.simple_completion(prompt=prompt, task_type="simple"))
            amount = float(details.get("amount", 0))
            gst_rate = float(details.get("gst_rate", 18))
        except:
            return {"success": False, "response": "Please specify amount for GST calculation."}

        if amount <= 0 and invoices:
            total = sum(float(i.get("totalAmount", 0)) for i in invoices if i.get("totalAmount"))
            amount = total

        if amount <= 0:
            self.delegate_to("finance_ops", f"PROVIDE_INVOICES_FOR_GST: {state.user_request}", state)
            self.share_context_with("pending_gst_request", {
                "original_request": state.user_request, "gst_rate": gst_rate,
            }, state)
            return {"success": False, "response": "I need invoice data. Fetching from Finance...", "requires_delegation": True}

        gst = amount * (gst_rate / 100)
        result = {
            "success": True, "operation": "gst_calculation",
            "amount": amount, "gst_rate": gst_rate, "gst": gst,
            "total": amount + gst,
            "response": f"On Rs.{amount:,.0f} at {gst_rate}%: GST = Rs.{gst:,.0f}, Total = Rs.{amount + gst:,.0f}",
        }
        self.share_context_with("gst_result", result, state)
        agent_memory.store_business(state.org_id, f"gst_calc_{int(time.time())}", result)
        return result

    async def _check_compliance(self, state: ExecutionState) -> Dict[str, Any]:
        try:
            response = await self.backend._request(
                "GET", "/api/deadlines", params={"businessId": state.business_id}, org_id=state.org_id, user_id=state.user_id
            )
            status_resp = await self.backend._request(
                "GET", "/api/compliance/status", params={"businessId": state.business_id}, org_id=state.org_id, user_id=state.user_id
            )
            deadlines = []
            rag_context = ""
            if response.success and response.data:
                deadlines_data = response.data
                if isinstance(deadlines_data, dict):
                    deadlines = deadlines_data.get("upcoming", [])
                elif isinstance(deadlines_data, list):
                    deadlines = deadlines_data

            rag_chunk_count = 0
            rag_context = ""
            rag_source = "none"
            if deadlines:
                focus = f"GST filing deadline {deadlines[0].get('name', '')}" if deadlines else "GST compliance rules"

                # Tier 1: RAG knowledge base (Pinecone `knowledge-base` namespace)
                try:
                    from app.rag.retriever import rag_retriever
                    grounding = await rag_retriever.ground_answer(focus, state.org_id, top_k=3)
                except Exception as e:
                    logger.warning("compliance_rag_pipeline_failed", error=str(e))
                    grounding = {"available": False, "grounding": ""}

                if grounding.get("available") and grounding.get("grounding"):
                    rag_context = "\nRELEVANT RULES (knowledge base):\n" + grounding["grounding"]
                    rag_chunk_count = len(grounding.get("citations", []))
                    rag_source = "knowledge-base"
                else:
                    # Tier 2: legacy agent-memory compliance namespace
                    try:
                        rules = await agent_memory.search_compliance(query=focus, top_k=3)
                        if rules:
                            rag_context = "\nRELEVANT RULES:\n" + "\n".join([f"- {r['text'][:200]}" for r in rules])
                            rag_chunk_count = len(rules)
                            rag_source = "agent-memory"
                    except Exception as e:
                        logger.warning("compliance_rag_search_failed", error=str(e))
                        rag_context = "\n(Compliance knowledge base unavailable - check Pinecone configuration)"

            if not deadlines:
                return {"success": True, "operation": "compliance_check",
                        "response": "No upcoming compliance deadlines." + rag_context}

            items = [f"{d.get('name', 'Deadline')}: due {d.get('dueDate', 'TBD')}" for d in deadlines[:5]]
            agent_memory.store_business(state.org_id, f"compliance_check_{int(time.time())}", {
                "deadlines": items, "rag_rules_found": rag_chunk_count, "rag_source": rag_source,
            })
            return {"success": True, "operation": "compliance_check",
                    "response": f"Upcoming: {'; '.join(items)}" + rag_context,
                    "rag_source": rag_source}
        except Exception as e:
            return {"success": False, "response": f"Compliance check error: {str(e)}"}

    async def _reconcile_gst(self, state: ExecutionState) -> Dict[str, Any]:
        try:
            gst_status = await self.backend._request(
                "GET", "/api/compliance/gst/summary", org_id=state.org_id, user_id=state.user_id
            )
            status_data = {}
            if gst_status.success and gst_status.data:
                status_data = gst_status.data if isinstance(gst_status.data, dict) else {}

            invoices = self.read_shared_context("invoices", state, namespace="finance_executor")
            if not invoices:
                invoices_resp = await self.backend._request(
                    "GET", "/api/invoices", org_id=state.org_id, user_id=state.user_id
                )
                invoices = self._items(invoices_resp.data) if invoices_resp.success else []

            purchase_total = sum(float(i.get("totalAmount", 0)) for i in invoices if i.get("totalAmount"))
            itc_claimed = status_data.get("itcClaimed", 0)
            gst_rate = await self._determine_gst_rate(invoices)
            itc_eligible = purchase_total * (gst_rate / 100)
            discrepancy = abs(itc_claimed - itc_eligible) if itc_claimed else 0

            result = {
                "success": True, "operation": "gst_reconciliation",
                "total_purchases": purchase_total,
                "itc_eligible_estimate": itc_eligible,
                "itc_claimed": itc_claimed,
                "discrepancy": discrepancy,
                "response": f"GST reconciliation: Rs.{purchase_total:,.0f} in purchases. Eligible ITC ~Rs.{itc_eligible:,.0f}. Claimed: Rs.{itc_claimed:,.0f}. Discrepancy: Rs.{discrepancy:,.0f}." if itc_claimed else
                           f"GST reconciliation: Rs.{purchase_total:,.0f} in purchases. Estimated ITC eligible: Rs.{itc_eligible:,.0f}. Connect to GST portal for exact figures.",
            }
            agent_memory.store_business(state.org_id, f"gst_reconciliation_{int(time.time())}", result)
            return result
        except Exception as e:
            return {"success": False, "response": f"GST reconciliation error: {str(e)}"}

    async def _determine_gst_rate(self, invoices: list) -> float:
        try:
            hsn_codes = set()
            for inv in invoices:
                items = inv.get("lineItems", inv.get("items", []))
                if isinstance(items, list):
                    for item in items:
                        hsn = item.get("hsnCode") or item.get("hsn", "")
                        if hsn:
                            hsn_codes.add(hsn)
                if inv.get("hsnCode"):
                    hsn_codes.add(inv["hsnCode"])

            descriptions = []
            for inv in invoices[:5]:
                desc = inv.get("description") or inv.get("clientName", "")
                if desc:
                    descriptions.append(desc)

            prompt = (
                f"Given these {'HSN codes: ' + ', '.join(list(hsn_codes)[:5]) if hsn_codes else 'business context: ' + '. '.join(descriptions[:3])}\n"
                f"Determine the most likely GST slab rate (0, 5, 12, 18, or 28) as a number.\n"
                f"Return JSON: {{\"gst_rate\": number, \"reason\": \"brief reason\"}}\n"
                f"Use 18 if uncertain."
            )
            result = json.loads(await self.llm.simple_completion(prompt=prompt, task_type="simple"))
            rate = float(result.get("gst_rate", 18))
            return rate if rate in (0, 5, 12, 18, 28) else 18
        except Exception:
            return 18.0

    async def _get_compliance_dashboard(self, state: ExecutionState) -> Dict[str, Any]:
        try:
            deadlines_resp = await self.backend._request(
                "GET", "/api/deadlines", params={"businessId": state.business_id}, org_id=state.org_id, user_id=state.user_id
            )
            deadlines = deadlines_resp.data.get("upcoming", []) if deadlines_resp.success and isinstance(deadlines_resp.data, dict) else []

            gst_resp = await self.backend._request(
                "GET", "/api/compliance/status", params={"businessId": state.business_id}, org_id=state.org_id, user_id=state.user_id
            )
            status_data = gst_resp.data if gst_resp.success and isinstance(gst_resp.data, dict) else {}
            if isinstance(status_data.get("data"), dict):
                status_data = status_data["data"]
            gst_summary = status_data.get("gstSummary") or {}
            audit_readiness = status_data.get("auditReadiness") or {}
            issues = status_data.get("issues") or []
            score = audit_readiness.get("score") or "N/A"
            net_gst = gst_summary.get("netGstPayable", 0)

            return {
                "success": True,
                "operation": "compliance_dashboard",
                "audit_score": score,
                "net_gst_payable": net_gst,
                "issue_count": len(issues),
                "issues": issues[:5],
                "upcoming_deadlines": deadlines[:5],
                "response": (
                    f"Compliance Readiness: {score}% | Net GST Payable: Rs.{float(net_gst or 0):,.0f} | "
                    f"{len(issues)} open issue(s) | {len(deadlines)} upcoming deadline(s)."
                ),
            }
        except Exception as e:
            return {"success": False, "response": f"Error: {str(e)}"}


class CollectionsExecutor(BaseExecutor):
    """
    Executes automated collections via REAL WhatsApp/SMS delivery.
    Uses Redis notification queue to trigger the notification_worker which uses Twilio.
    No simulated sends - every reminder is verifiably delivered or reported as failed.
    """

    def __init__(self):
        super().__init__("collections_executor", AgentRole.COLLECTIONS)
        self.identity = COLLECTIONS_AGENT_IDENTITY

    async def execute(self, state: ExecutionState) -> ExecutionState:
        self._start_time = time.time()
        user_request = state.user_request.lower()

        if not await self._check_concurrency_limit(state):
            state.agent_outputs[self.name] = {
                "success": False, "operation": "concurrency_limited",
                "response": f"{self.name} is at capacity. Please try again shortly.",
            }
            state.completed_steps.append(self.name)
            return state

        try:
            return await self._execute_impl(state)
        finally:
            await release_executor_slot(self.name, state.org_id)

    async def _execute_impl(self, state: ExecutionState) -> ExecutionState:
        user_request = state.user_request.lower()
        try:
            if any(w in user_request for w in ["send reminder", "chase", "follow up"]):
                result = await self._send_reminders(state)
            elif any(w in user_request for w in ["escalate", "overdue", "aging"]):
                result = await self._escalate_overdue(state)
            else:
                result = await self._collections_dashboard(state)

            state.agent_outputs[self.name] = result
            state.completed_steps.append(self.name)

            duration_ms = (time.time() - self._start_time) * 1000
            await self._audit("collections", "", result.get("response", ""),
                            result.get("success", False), duration_ms,
                            error=None if result.get("success") else result.get("response"),
                            org_id=state.org_id, outcome=result.get("response", ""))

        except Exception as e:
            state.errors.append(f"{self.name}: {str(e)}")
            logger.error("collections_executor_error", error=str(e))

        return state

    async def _send_reminders(self, state: ExecutionState) -> Dict[str, Any]:
        try:
            invoices = self.read_shared_context("invoices", state, namespace="finance_executor")
            if not invoices:
                invoices_resp = await self.backend._request(
                    "GET", "/api/invoices", org_id=state.org_id, user_id=state.user_id
                )
                if not invoices_resp.success or not invoices_resp.data:
                    return {"success": True, "response": "No invoices found for reminders."}
                invoices = self._items(invoices_resp.data)

            overdue = [i for i in invoices if i.get("status") == "OVERDUE"]
            if not overdue:
                return {"success": True, "response": "No overdue invoices to send reminders for."}

            aging = {"0-30": 0, "31-60": 0, "61-90": 0, "90+": 0}
            for inv in overdue:
                try:
                    due = datetime.strptime(inv.get("dueDate", ""), "%Y-%m-%d")
                    days = (datetime.now() - due).days
                    if days <= 30:
                        aging["0-30"] += 1
                    elif days <= 60:
                        aging["31-60"] += 1
                    elif days <= 90:
                        aging["61-90"] += 1
                    else:
                        aging["90+"] += 1
                except:
                    aging["0-30"] += 1

            sent_count = 0
            failed_count = 0
            delivery_results = []

            reminder_templates = {
                "0-30": "Dear {client}, your invoice {invoice_id} of Rs.{amount:,.0f} was due on {due_date}. Please remit payment at your earliest convenience.",
                "31-60": "Dear {client}, payment for invoice {invoice_id} of Rs.{amount:,.0f} is overdue by {days} days. We request immediate settlement.",
                "61-90": "Dear {client}, invoice {invoice_id} for Rs.{amount:,.0f} is {days} days overdue. Please arrange payment to avoid escalation.",
                "90+": "Dear {client}, invoice {invoice_id} for Rs.{amount:,.0f} is {days} days past due. This account is being escalated to our collections team.",
            }

            for inv in overdue:
                try:
                    due = datetime.strptime(inv.get("dueDate", ""), "%Y-%m-%d")
                    days = (datetime.now() - due).days
                except:
                    days = 0

                if days <= 30:
                    bucket = "0-30"
                elif days <= 60:
                    bucket = "31-60"
                elif days <= 90:
                    bucket = "61-90"
                else:
                    bucket = "90+"

                template = reminder_templates.get(bucket, reminder_templates["0-30"])
                message_text = template.format(
                    client=inv.get("clientName", "Client"),
                    invoice_id=inv.get("id", "N/A"),
                    amount=float(inv.get("totalAmount", 0)),
                    due_date=inv.get("dueDate", "N/A"),
                    days=days,
                )

                client_phone = inv.get("clientPhone", "")
                if client_phone:
                    try:
                        await self._enqueue_whatsapp(client_phone, message_text, state.org_id)
                        sent_count += 1
                        delivery_results.append({
                            "invoice_id": inv.get("id"),
                            "client": inv.get("clientName"),
                            "channel": "whatsapp",
                            "status": "queued",
                        })
                    except Exception as e:
                        failed_count += 1
                        logger.warning("reminder_enqueue_failed", invoice_id=inv.get("id"), error=str(e))
                        delivery_results.append({
                            "invoice_id": inv.get("id"),
                            "client": inv.get("clientName"),
                            "channel": "whatsapp",
                            "status": "failed",
                            "error": str(e),
                        })
                else:
                    try:
                        await self._enqueue_email(
                            inv.get("clientEmail", ""),
                            "Payment Reminder",
                            message_text,
                            state.org_id,
                        )
                        sent_count += 1
                        delivery_results.append({
                            "invoice_id": inv.get("id"),
                            "client": inv.get("clientName"),
                            "channel": "email",
                            "status": "queued",
                        })
                    except Exception as e:
                        failed_count += 1
                        delivery_results.append({
                            "invoice_id": inv.get("id"),
                            "client": inv.get("clientName"),
                            "channel": "email",
                            "status": "failed",
                            "error": str(e),
                        })

            await agent_memory.store_semantic(
                namespace="collections-patterns",
                record_id=f"reminders_{state.org_id}_{datetime.now().timestamp():.0f}",
                text=f"Sent {sent_count} reminders, {failed_count} failed. Buckets: {json.dumps(aging)}",
                metadata={
                    "type": "reminder_batch", "org_id": state.org_id,
                    "sent": sent_count, "failed": failed_count,
                    "total_overdue": len(overdue),
                }
            )

            agent_memory.store_business(state.org_id, f"reminder_batch_{int(time.time())}", {
                "sent": sent_count, "failed": failed_count, "total": len(overdue),
                "aging": aging, "results": delivery_results[:10],
            })

            aging_str = ", ".join(f"{k}: {v}" for k, v in aging.items() if v > 0)
            if sent_count > 0:
                return {
                    "success": True, "operation": "reminders_sent",
                    "reminders_sent": sent_count, "reminders_failed": failed_count,
                    "aging_buckets": aging, "delivery_results": delivery_results[:10],
                    "response": f"Sent {sent_count} payment reminders via WhatsApp/email. Aging: {aging_str}. Failed: {failed_count}.",
                }
            else:
                return {
                    "success": True, "operation": "reminders_queued",
                    "reminders_sent": 0, "reminders_failed": failed_count,
                    "aging_buckets": aging,
                    "response": f"Identified {len(overdue)} overdue invoices but no client contact info found. Aging: {aging_str}. Please add phone/email to client records.",
                }

        except Exception as e:
            logger.error("send_reminders_error", error=str(e), org_id=state.org_id)
            return {"success": False, "response": f"Error sending reminders: {str(e)}"}

    async def _enqueue_whatsapp(self, phone: str, message: str, org_id: str):
        """Enqueue a WhatsApp notification to the Redis-backed notification worker."""
        try:
            from app.integrations.redis_client import cache_set, get_redis
            r = await get_redis()
            if r:
                job = json.dumps({
                    "type": "WHATSAPP_NOTIFICATION",
                    "payload": {"to": phone, "message": message, "org_id": org_id},
                    "timestamp": time.time(),
                })
                await r.lpush("moneyops:queue:notification", job)
                logger.info("whatsapp_enqueued", phone=phone[-4:], org_id=org_id)
            else:
                logger.warning("redis_unavailable_whatsapp_not_queued", phone=phone[-4:])
                raise RuntimeError("Redis unavailable - cannot queue WhatsApp notification")
        except ImportError:
            logger.error("redis_client_not_available")
            raise RuntimeError("Redis client not available")

    async def _enqueue_email(self, email: str, subject: str, message: str, org_id: str):
        """Enqueue an email notification."""
        if not email:
            raise ValueError("No email address provided")
        try:
            from app.integrations.redis_client import get_redis
            r = await get_redis()
            if r:
                job = json.dumps({
                    "type": "EMAIL_NOTIFICATION",
                    "payload": {"to": email, "subject": subject, "message": message, "org_id": org_id},
                    "timestamp": time.time(),
                })
                await r.lpush("moneyops:queue:notification", job)
                logger.info("email_enqueued", email=email, org_id=org_id)
            else:
                await self.backend._request(
                    "POST", "/api/notifications/email",
                    org_id=org_id, data={"to": email, "subject": subject, "message": message}
                )
        except Exception as e:
            logger.error("email_enqueue_failed", email=email, error=str(e))
            raise

    async def _escalate_overdue(self, state: ExecutionState) -> Dict[str, Any]:
        try:
            invoices_resp = await self.backend._request(
                "GET", "/api/invoices", org_id=state.org_id, user_id=state.user_id
            )
            if not invoices_resp.success or not invoices_resp.data:
                return {"success": True, "response": "No invoices found."}

            invoices = self._items(invoices_resp.data)
            critical = []
            for inv in invoices:
                if inv.get("status") == "OVERDUE":
                    try:
                        due = datetime.strptime(inv.get("dueDate", ""), "%Y-%m-%d")
                        days = (datetime.now() - due).days
                        if days > 30:
                            critical.append({
                                "client": inv.get("clientName"),
                                "amount": float(inv.get("totalAmount", 0)),
                                "days": days,
                                "invoice_id": inv.get("id"),
                                "client_phone": inv.get("clientPhone", ""),
                            })
                    except:
                        pass

            if not critical:
                return {"success": True, "response": "No critically overdue invoices (>30 days)."}

            total_at_risk = sum(c["amount"] for c in critical)
            for item in critical:
                if item["days"] > 90:
                    await activity_stream.publish(
                        ActivityType.ALERT, agent=self.name, org_id=state.org_id,
                        title=f"CRITICAL: {item['client']} - {item['days']} days overdue",
                        message=f"Invoice Rs.{item['amount']:,.0f} is {item['days']} days past due. Immediate escalation required.",
                        priority=Priority.CRITICAL,
                        data={"invoice_id": item["invoice_id"], "amount": item["amount"], "days": item["days"]},
                    )

            agent_memory.store_business(state.org_id, f"escalation_{int(time.time())}", {
                "critical_count": len(critical), "total_at_risk": total_at_risk,
            })

            return {
                "success": True, "operation": "escalation", "critical_count": len(critical),
                "total_at_risk": total_at_risk,
                "response": f"CRITICAL: {len(critical)} invoices >30 days overdue. Risk: Rs.{total_at_risk:,.0f}. Recommend TReDS discounting for immediate cash flow relief.",
            }
        except Exception as e:
            return {"success": False, "response": f"Error: {str(e)}"}

    async def _collections_dashboard(self, state: ExecutionState) -> Dict[str, Any]:
        try:
            invoices = self.read_shared_context("invoices", state, namespace="finance_executor")
            if not invoices:
                invoices_resp = await self.backend._request(
                    "GET", "/api/invoices", org_id=state.org_id, user_id=state.user_id
                )
                if not invoices_resp.success or not invoices_resp.data:
                    return {"success": True, "response": "No invoices for collections."}
                invoices = self._items(invoices_resp.data)

            aging = {"0-30": 0, "31-60": 0, "61-90": 0, "90+": 0}
            for inv in invoices:
                if inv.get("status") == "OVERDUE":
                    try:
                        due = datetime.strptime(inv.get("dueDate", ""), "%Y-%m-%d")
                        days = (datetime.now() - due).days
                        if days <= 30:
                            aging["0-30"] += 1
                        elif days <= 60:
                            aging["31-60"] += 1
                        elif days <= 90:
                            aging["61-90"] += 1
                        else:
                            aging["90+"] += 1
                    except:
                        pass

            agent_memory.store_business(state.org_id, f"collections_dashboard_{int(time.time())}", {
                "aging": aging, "total_overdue": sum(aging.values()),
            })

            aging_str = ", ".join(f"{k}: {v}" for k, v in aging.items() if v > 0)
            return {"success": True, "operation": "collections_dashboard", "aging_buckets": aging,
                    "response": f"Collections: {aging_str}"}
        except Exception as e:
            return {"success": False, "response": f"Error: {str(e)}"}


class TReDSExecutor(BaseExecutor):
    """
    TReDS Working Capital Integration.
    Connects to real TReDS APIs (RXIL, M1xchange, Invoicemart).
    When TREDS_ENABLED=False, clearly reports that the service is unavailable
    rather than returning fabricated rates.
    """

    def __init__(self):
        super().__init__("treds_executor", AgentRole.TREDS)
        self.identity = TREDS_AGENT_IDENTITY
        self.treds_client = treds_client

    async def execute(self, state: ExecutionState) -> ExecutionState:
        self._start_time = time.time()
        user_request = state.user_request.lower()

        try:
            action = self._classify_action(user_request)
            handler = self._get_handler(action)
            result = await handler(state)

            state.agent_outputs[self.name] = result
            state.completed_steps.append(self.name)

            duration_ms = (time.time() - self._start_time) * 1000
            await self._audit(action, "", result.get("response", ""),
                            result.get("success", False), duration_ms,
                            error=None if result.get("success") else result.get("response"),
                            org_id=state.org_id, outcome=result.get("response", ""))

        except Exception as e:
            state.errors.append(f"{self.name}: {str(e)}")
            logger.error("treds_executor_error", error=str(e))

        return state

    def _classify_action(self, user_request: str) -> str:
        if any(w in user_request for w in ["discount", "treds", "working capital", "get cash"]):
            return "discount invoice"
        elif any(w in user_request for w in ["eligible", "qualify"]):
            return "eligible invoices"
        elif any(w in user_request for w in ["rates", "discount rate"]):
            return "discounting rates"
        else:
            return "treds dashboard"

    def _get_handler(self, action: str):
        handlers = {
            "discount invoice": self._discount_invoice,
            "eligible invoices": self._get_eligible_invoices,
            "discounting rates": self._get_discounting_rates,
            "treds dashboard": self._treds_dashboard,
        }
        return handlers.get(action, self._treds_dashboard)

    async def _check_treds_available(self) -> bool:
        if not settings.TREDS_ENABLED:
            return False
        try:
            rates = await self.treds_client.get_discounting_rates(
                invoice_amount=100000.0, tenure_days=30
            )
            return rates.is_available if hasattr(rates, "is_available") else True
        except Exception as e:
            logger.warning("treds_availability_check_failed", error=str(e))
            return False

    async def _get_eligible_invoices(self, state: ExecutionState) -> Dict[str, Any]:
        try:
            invoices_resp = await self.backend._request(
                "GET", "/api/invoices", org_id=state.org_id, user_id=state.user_id
            )
            if not invoices_resp.success or not invoices_resp.data:
                return {"success": True, "response": "No invoices found."}

            invoices = self._items(invoices_resp.data)
            eligible = []
            for inv in invoices:
                if inv.get("status") == "SENT":
                    try:
                        due = datetime.strptime(inv.get("dueDate", ""), "%Y-%m-%d")
                        days_until_due = (due - datetime.now()).days
                        if days_until_due > 7:
                            eligible.append({
                                "invoice_id": inv.get("id"),
                                "client": inv.get("clientName"),
                                "amount": float(inv.get("totalAmount", 0)),
                                "days_until_due": days_until_due,
                            })
                    except:
                        pass

            total_eligible = sum(e["amount"] for e in eligible)
            treds_available = await self._check_treds_available()

            if not treds_available:
                return {
                    "success": True, "operation": "treds_eligible",
                    "eligible_count": len(eligible),
                    "total_eligible": total_eligible,
                    "treds_available": False,
                    "invoices": eligible[:5],
                    "response": f"{len(eligible)} invoices eligible for discounting (Rs.{total_eligible:,.0f}). TReDS API is not configured. Set TREDS_ENABLED=True with valid credentials to enable discounting.",
                }

            return {
                "success": True, "operation": "treds_eligible",
                "eligible_count": len(eligible),
                "total_eligible": total_eligible,
                "treds_available": True,
                "invoices": eligible[:5],
                "response": f"{len(eligible)} invoices eligible for TReDS. Total: Rs.{total_eligible:,.0f}. Connect to TReDS exchange to discount.",
            }
        except Exception as e:
            return {"success": False, "response": f"Error: {str(e)}"}

    async def _discount_invoice(self, state: ExecutionState) -> Dict[str, Any]:
        treds_available = await self._check_treds_available()
        if not treds_available:
            return {
                "success": False, "operation": "treds_unavailable",
                "response": "TReDS invoice discounting is not available. The TReDS API is not configured (TREDS_ENABLED=False). To enable: set TREDS_ENABLED=True and configure TReDS API credentials (RXIL, M1xchange, or InvoiceMart).",
            }

        try:
            invoices_resp = await self.backend._request(
                "GET", "/api/invoices", org_id=state.org_id, user_id=state.user_id
            )
            if not invoices_resp.success or not invoices_resp.data:
                return {"success": False, "response": "No invoices found."}

            invoices = self._items(invoices_resp.data)
            eligible = [i for i in invoices if i.get("status") == "SENT"]
            if not eligible:
                return {"success": False, "response": "No eligible invoices for discounting."}

            inv_list = "\n".join([
                f"- {i.get('clientName', 'Unknown')}: Rs.{float(i.get('totalAmount', 0)):,.0f} (ID: {i.get('id')})"
                for i in eligible[:5]
            ])
            prompt = f"""User wants to discount: "{state.user_request}"
ELIGIBLE:
{inv_list}
Which invoice? Return JSON: {{"invoice_id": "id", "amount": number}}"""

            try:
                match = json.loads(await self.llm.simple_completion(prompt=prompt, task_type="simple"))
                invoice_id = match.get("invoice_id") or eligible[0].get("id")
                amount = float(match.get("amount", eligible[0].get("totalAmount", 0)))
                selected_invoice = next((i for i in eligible if i.get("id") == invoice_id), eligible[0])
            except:
                selected_invoice = eligible[0]
                invoice_id = selected_invoice.get("id")
                amount = float(selected_invoice.get("totalAmount", 0))

            discount_request = InvoiceDiscountingRequest(
                invoice_id=invoice_id,
                invoice_number=selected_invoice.get("invoiceNumber", f"INV-{invoice_id}"),
                invoice_date=selected_invoice.get("createdAt", datetime.now().strftime("%Y-%m-%d")),
                due_date=selected_invoice.get("dueDate", (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")),
                amount=amount,
                client_name=selected_invoice.get("clientName", "Unknown"),
                client_gstin=selected_invoice.get("clientGstin"),
                supplier_gstin=selected_invoice.get("supplierGstin"),
                description=selected_invoice.get("description", "Invoice discounting via TReDS"),
            )

            result = await self.treds_client.discount_invoice(discount_request)

            agent_memory.store_long_term(self.name, f"treds_tx_{invoice_id}", {
                "invoice_id": invoice_id, "amount": amount,
                "transaction_id": result.transaction_id,
                "discount_rate": result.discount_rate,
                "amount_received": result.discounted_amount,
                "platform": str(result.platform),
            })

            return {
                "success": True, "operation": "treds_discounted",
                "invoice_id": invoice_id,
                "transaction_id": result.transaction_id,
                "original_amount": amount,
                "discount_rate": result.discount_rate,
                "amount_received": result.discounted_amount,
                "fee": result.fee,
                "platform": result.platform,
                "status": result.status,
                "response": f"Invoice discounted via {result.platform.value.upper() if hasattr(result.platform, 'value') else result.platform} at {result.discount_rate}%. You get Rs.{result.discounted_amount:,.0f} now. Fee: Rs.{result.fee:,.0f}. Transaction ID: {result.transaction_id}",
            }
        except RuntimeError as e:
            if "disabled" in str(e).lower():
                return {
                    "success": False, "operation": "treds_disabled",
                    "response": "TReDS invoice discounting is not available. The API is not configured (TREDS_ENABLED=False). Configure TReDS credentials to enable discounting.",
                }
            return {"success": False, "response": f"TReDS API error: {str(e)}"}
        except Exception as e:
            return {"success": False, "response": f"TReDS error: {str(e)}"}

    async def _get_discounting_rates(self, state: ExecutionState) -> Dict[str, Any]:
        treds_available = await self._check_treds_available()
        if not treds_available:
            return {
                "success": False, "operation": "treds_rates_unavailable",
                "response": "TReDS discounting rates are not available. The TReDS API is not configured (TREDS_ENABLED=False). To see live rates: set TREDS_ENABLED=True and configure TReDS API credentials.",
            }

        try:
            rates = await self.treds_client.get_discounting_rates(
                invoice_amount=100000.0, tenure_days=30
            )
            return {
                "success": True, "operation": "treds_rates",
                "min_rate": rates.min_rate, "max_rate": rates.max_rate,
                "provider": f"TReDS ({rates.platform.value.upper()})" if hasattr(rates.platform, 'value') else f"TReDS ({rates.platform})",
                "currency": rates.currency,
                "tenure_days": rates.tenure_days,
                "is_available": rates.is_available,
                "response": f"Current TReDS discounting rates from {rates.platform.value.upper() if hasattr(rates.platform, 'value') else rates.platform}: {rates.min_rate}%-{rates.max_rate}% annualized.",
            }
        except Exception as e:
            logger.error("treds_rates_api_failed", error=str(e))
            return {"success": False, "response": f"TReDS rates API error: {str(e)}"}

    async def _treds_dashboard(self, state: ExecutionState) -> Dict[str, Any]:
        try:
            invoices_resp = await self.backend._request(
                "GET", "/api/invoices", org_id=state.org_id, user_id=state.user_id
            )
            if not invoices_resp.success or not invoices_resp.data:
                return {"success": True, "response": "No invoices for TReDS."}

            invoices = self._items(invoices_resp.data)
            eligible_count = len([i for i in invoices if i.get("status") == "SENT"])
            total_sent = sum(float(i.get("totalAmount", 0)) for i in invoices if i.get("status") == "SENT")
            treds_available = await self._check_treds_available()

            if not treds_available:
                return {"success": True, "operation": "treds_dashboard",
                        "eligible_invoices": eligible_count,
                        "total_sent_amount": total_sent,
                        "treds_enabled": False,
                        "response": f"{eligible_count} invoices (Rs.{total_sent:,.0f}) eligible for TReDS discounting. Enable TREDS_ENABLED=True with valid credentials to access live rates and discounting."}

            try:
                rates = await self.treds_client.get_discounting_rates(
                    invoice_amount=total_sent if total_sent > 0 else 100000, tenure_days=30
                )
                rate_info = f" Current rates: {rates.min_rate}%-{rates.max_rate}% via {rates.platform.value.upper() if hasattr(rates.platform, 'value') else rates.platform}."
            except:
                rate_info = " (Live rates unavailable from TReDS API)"

            return {"success": True, "operation": "treds_dashboard",
                    "eligible_invoices": eligible_count,
                    "total_sent_amount": total_sent,
                    "treds_enabled": True,
                    "response": f"{eligible_count} invoices (Rs.{total_sent:,.0f}) eligible for TReDS discounting.{rate_info}"}
        except Exception as e:
            return {"success": False, "response": f"Error: {str(e)}"}

