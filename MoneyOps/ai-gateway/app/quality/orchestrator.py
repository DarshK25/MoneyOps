"""
Quality pipeline: task contract -> execution records -> verification ->
evaluation -> honest response synthesis.

This is the seam that turns "the agent produced text" into "the system knows
what was promised, what was executed, what was verified, and what is still
missing".
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from app.quality.evaluator import ResponseEvaluator
from app.quality.models import (
    EvaluationResult,
    RequirementKind,
    TaskContract,
    ToolExecutionRecord,
    ToolStatus,
    VerificationResult,
)
from app.quality.redaction import redact
from app.quality.task_understanding import build_contract
from app.quality.trace import trace_store
from app.quality.verifier import ExecutionVerifier, classify_operation, extract_record_ids
from app.utils.logger import get_logger

logger = get_logger(__name__)

_MUTATING_OPERATION_MARKERS = (
    "created",
    "recorded",
    "sent",
    "deleted",
    "updated",
    "discounted",
    "reminded",
)


class QualityPipeline:
    def __init__(self):
        self.verifier = ExecutionVerifier()
        self.evaluator = ResponseEvaluator()

    # ------------------------------------------------------------------
    def start(
        self,
        user_message: str,
        intent: Any,
        org_id: str,
        user_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TaskContract:
        contract = build_contract(
            user_message=user_message,
            intent=intent,
            org_id=org_id,
            user_id=user_id,
        )
        if metadata:
            contract.metadata.update(metadata)
        trace = trace_store.create(contract.task_id, org_id)
        trace_store.record_event(
            trace,
            stage="intent",
            name="contract_built",
            data={
                "intent": contract.intent,
                "requirements": [r.to_dict() for r in contract.requirements],
                "expected_analysis": contract.metadata.get("expected_analysis"),
            },
        )
        return contract

    def record_from_output(
        self,
        contract: TaskContract,
        executor_name: str,
        output: Dict[str, Any],
        duration_ms: int = 0,
    ) -> ToolExecutionRecord:
        output = output if isinstance(output, dict) else {}
        action = str(output.get("operation") or output.get("action") or "execute")
        success = bool(output.get("success", False))
        request_is_mutating = bool(contract.metadata.get("mutating"))
        read_only = classify_operation(action) and not (
            request_is_mutating and "execute" == action
        )
        record_ids = extract_record_ids(output)
        record = ToolExecutionRecord(
            tool=executor_name,
            action=action,
            status=ToolStatus.SUCCEEDED if success else ToolStatus.FAILED,
            read_only=read_only,
            parameters=redact(
                {
                    "request": contract.raw_request,
                    "intent": contract.intent,
                }
            ),
            result_summary=str(output.get("response") or output.get("message") or "")[:500],
            error=None if success else str(output.get("response") or "execution failed"),
            record_ids=record_ids,
            finished_at=time.time(),
            started_at=time.time() - (duration_ms / 1000.0 if duration_ms else 0),
            duration_ms=int(duration_ms),
        )
        trace = trace_store.get(contract.task_id)
        if trace:
            trace_store.record_event(
                trace,
                stage="execution",
                name=f"executor:{executor_name}",
                status="ok" if success else "error",
                duration_ms=int(duration_ms),
                data={
                    "action": action,
                    "read_only": read_only,
                    "record_ids": record_ids,
                    "summary": record.result_summary[:200],
                },
            )
        return record

    # ------------------------------------------------------------------
    def assess(
        self,
        contract: TaskContract,
        records: List[ToolExecutionRecord],
        primary_output: Dict[str, Any],
        outputs_by_agent: Optional[Dict[str, Dict[str, Any]]] = None,
        message: Optional[str] = None,
    ):
        assessed_message = (
            message
            if message is not None
            else str(primary_output.get("response") or primary_output.get("message") or "")
        )
        verification = self.verifier.verify(
            contract=contract,
            records=records,
            primary_output=primary_output,
            outputs_by_agent=outputs_by_agent,
            message=assessed_message,
        )
        evaluation = self.evaluator.evaluate(
            contract=contract,
            verification=verification,
            message=assessed_message,
            records=records,
            primary_output=primary_output,
        )
        return verification, evaluation

    def should_recover(
        self,
        contract: TaskContract,
        records: List[ToolExecutionRecord],
        primary_output: Dict[str, Any],
    ) -> bool:
        """Only transient, read-only failures are eligible for one bounded retry."""
        if contract.metadata.get("mutating"):
            return False
        if any(not r.read_only for r in records):
            return False
        output = primary_output if isinstance(primary_output, dict) else {}
        if output.get("success", True):
            return False
        action = str(output.get("operation") or "")
        return action in {"execution_error", "concurrency_limited", ""}

    # ------------------------------------------------------------------
    def finalize(
        self,
        contract: TaskContract,
        records: List[ToolExecutionRecord],
        message: str,
        primary_output: Dict[str, Any],
        outputs_by_agent: Optional[Dict[str, Dict[str, Any]]] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        verification = self.verifier.verify(
            contract=contract,
            records=records,
            primary_output=primary_output,
            outputs_by_agent=outputs_by_agent,
            message=message,
        )
        evaluation = self.evaluator.evaluate(
            contract=contract,
            verification=verification,
            message=message,
            records=records,
            primary_output=primary_output,
        )
        final_message = self.synthesize(message, contract, verification, evaluation, primary_output)

        trace = trace_store.get(contract.task_id)
        if trace:
            trace_store.record_event(
                trace,
                stage="verification",
                name="requirements_verified",
                status=verification.status.value,
                data={
                    "requirements": [r.to_dict() for r in contract.requirements],
                    "failures": verification.failures,
                },
            )
            trace_store.record_event(
                trace,
                stage="evaluation",
                name="response_evaluated",
                status="pass" if evaluation.passed else "fail",
                data={
                    "score": round(evaluation.score, 4),
                    "blocking_issues": evaluation.blocking_issues,
                    "findings": [f.to_dict() for f in evaluation.findings],
                },
            )
            trace_store.record_event(
                trace,
                stage="response",
                name="final_response",
                data={"chars": len(final_message)},
            )

        quality = {
            "task_id": contract.task_id,
            "execution_status": contract.execution_status.value,
            "verification_status": verification.status.value,
            "requirements": [r.to_dict() for r in contract.requirements],
            "completeness": round(contract.completion_ratio, 4),
            "verified_tools": verification.verified_tool_count,
            "total_tools": verification.total_tool_count,
            "evaluation": evaluation.to_dict(),
            "trace_id": contract.task_id,
            "recovery_attempts": int(contract.metadata.get("recovery_attempts", 0)),
            "response_rewritten": final_message != message,
        }
        if extra:
            quality.update(extra)

        contract.refresh_status()
        return {"message": final_message, "quality": quality}

    # ------------------------------------------------------------------
    def synthesize(
        self,
        message: str,
        contract: TaskContract,
        verification: VerificationResult,
        evaluation: EvaluationResult,
        primary_output: Dict[str, Any],
    ) -> str:
        message = (message or "").strip()
        output = primary_output if isinstance(primary_output, dict) else {}
        response_text = str(output.get("response") or output.get("message") or "")
        asked_for_info = any(
            phrase in response_text.lower()
            for phrase in ("please provide", "i need", "which invoice", "could you")
        )

        false_success = any(
            f.dimension == "no_false_success_claim" and not f.passed
            for f in evaluation.findings
        )
        overstated = any(
            f.dimension == "internal_consistency" and not f.passed
            for f in evaluation.findings
        )

        if false_success and not asked_for_info:
            failed_exec = [
                r for r in contract.requirements if r.kind == RequirementKind.EXECUTE
            ]
            if failed_exec:
                message = (
                    "I was not able to verify that the requested operation completed, "
                    "so I won't report it as successful. "
                    + (
                        "The system reported: "
                        + (failed_exec[0].error or "no persisted result was returned")
                        + ". "
                        if failed_exec[0].error
                        else ""
                    )
                    + "Please retry, or check whether the operation was applied."
                )

        if overstated:
            message = (
                "I could not complete every part of this request. "
                + message
            )

        unmet = contract.unmet_required
        if unmet and not asked_for_info:
            if "couldn't complete" not in message.lower() and "could not complete" not in message.lower():
                bullets = "\n".join(f"- {r.description}" for r in unmet)
                message = (
                    f"{message}\n\nWhat I could not complete (and did not invent):\n{bullets}".strip()
                )
            for req in unmet:
                if req.error:
                    message += f"\n  - {req.error}"
                    break

        if verification.blocked:
            message = message.strip()
            if not message.lower().startswith("i couldn't") and "could not" not in message.lower()[:80]:
                message = (
                    "I couldn't fully verify this request, so here is what I can state honestly: "
                    + message
                )

        return message.strip() or "I wasn't able to complete that request."


quality_pipeline = QualityPipeline()
