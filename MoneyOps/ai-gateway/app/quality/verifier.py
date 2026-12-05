"""
Independent execution verification.

The verifier does not trust the agent's prose. It inspects the actual tool /
executor outputs and checks whether each requirement in the contract was truly
fulfilled. A success flag alone is not enough for side-effecting operations:
there must be evidence that a record was persisted.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.quality.models import (
    RequirementKind,
    Severity,
    TaskContract,
    ToolExecutionRecord,
    VerificationCheck,
    VerificationResult,
    VerificationStatus,
)

MUTATING_OPERATIONS = {
    "invoice_created",
    "payment_recorded",
    "expense_recorded",
    "client_created",
    "invoice_sent",
    "reminder_sent",
    "invoice_discounted",
    "create invoice",
    "record payment",
    "record expense",
}

READ_ONLY_OPERATIONS = {
    "financial_summary",
    "invoice_query",
    "balance_check",
    "client_revenue_analysis",
    "compliance_check",
    "compliance_dashboard",
    "collections_dashboard",
    "growth_dashboard",
    "treds_dashboard",
    "gst_calculation",
    "sentiment",
}

_PERSISTED_ID_KEYS = (
    "invoice_id",
    "payment_id",
    "transaction_id",
    "client_id",
    "reminder_id",
    "record_id",
    "id",
)


def classify_operation(operation: str) -> bool:
    """Return True when the operation is read-only (safe to retry)."""
    op = (operation or "").strip().lower()
    if op in MUTATING_OPERATIONS:
        return False
    if op in READ_ONLY_OPERATIONS:
        return True
    for prefix in (
        "create",
        "record",
        "payment",
        "expense",
        "send",
        "delete",
        "update",
        "remind",
        "discount",
        "mark",
    ):
        if op.startswith(prefix):
            return False
    return True


def extract_record_ids(output: Dict[str, Any]) -> List[str]:
    ids: List[str] = []
    if not isinstance(output, dict):
        return ids
    for key in _PERSISTED_ID_KEYS:
        value = output.get(key)
        if value and str(value).lower() not in ("unknown", "none", "null"):
            ids.append(str(value))
    for key, value in output.items():
        if key.endswith("_id") and key not in _PERSISTED_ID_KEYS and value:
            ids.append(str(value))
    # de-duplicate, preserve order
    seen = set()
    unique = []
    for item in ids:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _get_capability(primary_output: Dict[str, Any], key: str) -> Optional[bool]:
    if not isinstance(primary_output, dict):
        return None
    caps = primary_output.get("capabilities")
    if isinstance(caps, dict) and key in caps:
        return bool(caps[key])
    analysis = primary_output.get("analysis")
    if isinstance(analysis, dict):
        caps = analysis.get("capabilities")
        if isinstance(caps, dict) and key in caps:
            return bool(caps[key])
    nested = primary_output.get("data")
    if isinstance(nested, dict):
        return _get_capability(nested, key)
    return None


def _has_data(primary_output: Dict[str, Any]) -> bool:
    if not isinstance(primary_output, dict):
        return False
    if primary_output.get("success") is False:
        return False
    response = primary_output.get("response") or primary_output.get("message") or ""
    if response:
        return True
    return bool(primary_output.get("data"))


def _contains_any(text: str, tokens: List[str]) -> bool:
    lowered = (text or "").lower()
    return any(token in lowered for token in tokens)


class ExecutionVerifier:
    """Verify contract requirements against real execution evidence."""

    def verify(
        self,
        contract: TaskContract,
        records: List[ToolExecutionRecord],
        primary_output: Dict[str, Any],
        outputs_by_agent: Optional[Dict[str, Dict[str, Any]]] = None,
        message: str = "",
    ) -> VerificationResult:
        checks: List[VerificationCheck] = []
        failures: List[str] = []
        outputs_by_agent = outputs_by_agent or {}
        primary_output = primary_output if isinstance(primary_output, dict) else {}
        message_text = (message or "").strip()

        expected_analysis = (contract.metadata or {}).get("expected_analysis")
        response_text = str(
            primary_output.get("response") or primary_output.get("message") or ""
        )

        # --- security / scope -------------------------------------------
        needs_org = any(
            r.kind in (RequirementKind.RETRIEVE, RequirementKind.EXECUTE, RequirementKind.ANALYZE)
            for r in contract.requirements
        )
        if needs_org and not contract.org_id:
            checks.append(
                VerificationCheck(
                    "organization_scope",
                    False,
                    "The request requires business data but no organization scope was provided.",
                    Severity.BLOCKING,
                )
            )
            failures.append("Missing organization scope")
        else:
            checks.append(
                VerificationCheck(
                    "organization_scope",
                    True,
                    f"All execution scoped to organization '{contract.org_id or 'n/a'}'.",
                )
            )

        # --- tool-level verification ------------------------------------
        verified_tools = 0
        for record in records:
            if not record.succeeded:
                record.verified = False
                record.verification_detail = record.error or "Tool execution failed"
                continue
            if record.read_only or record.record_ids:
                record.verified = True
                record.verification_detail = (
                    "Read-only result returned"
                    if record.read_only
                    else f"Persisted record(s): {', '.join(record.record_ids)}"
                )
                verified_tools += 1
            else:
                record.verified = False
                record.verification_detail = (
                    "Operation reported success but returned no persisted identifier"
                )

        checks.append(
            VerificationCheck(
                "tool_results",
                (verified_tools == len(records)) if records else True,
                (
                    f"{verified_tools}/{len(records)} tool executions verified"
                    if records
                    else "No tool execution was required for this request"
                ),
                Severity.INFO,
            )
        )

        # --- requirement verification -----------------------------------
        for req in contract.requirements:
            if req.kind == RequirementKind.EXECUTE:
                self._verify_execute(req, records, checks, failures)
            elif req.kind == RequirementKind.RETRIEVE:
                self._verify_retrieve(
                    req, records, primary_output, expected_analysis, response_text, checks, failures
                )
            elif req.kind == RequirementKind.COMPARE:
                self._verify_capability_requirement(
                    req,
                    primary_output,
                    expected_analysis,
                    capability="compared",
                    fallback_tokens=["compared", "vs", "versus", "delta", "down", "up", "%"],
                    checks=checks,
                    failures=failures,
                )
            elif req.kind == RequirementKind.IDENTIFY:
                self._verify_capability_requirement(
                    req,
                    primary_output,
                    expected_analysis,
                    capability="identified_declining",
                    fallback_tokens=["declin", "overdue", "risk", "anomal", "at risk", "drop"],
                    checks=checks,
                    failures=failures,
                )
            elif req.kind == RequirementKind.RECOMMEND:
                self._verify_recommend(
                    req,
                    primary_output,
                    expected_analysis,
                    response_text or message_text,
                    checks,
                    failures,
                )
            else:  # ANALYZE / RESPOND / CLARIFY
                if response_text.strip() or message_text:
                    req.complete(["Response generated"])
                else:
                    req.fail("No response was generated")
                    failures.append(f"{req.id}: no response generated")

        # --- aggregate status -------------------------------------------
        blocking = any(c.severity == Severity.BLOCKING and not c.passed for c in checks)
        if blocking:
            status = VerificationStatus.FAILED
        elif contract.all_required_complete:
            status = VerificationStatus.VERIFIED
        elif contract.completion_ratio > 0:
            status = VerificationStatus.PARTIAL
        else:
            status = VerificationStatus.FAILED

        contract.verification_status = status
        contract.refresh_status()

        return VerificationResult(
            status=status,
            checks=checks,
            failures=failures,
            verified_tool_count=verified_tools,
            total_tool_count=len(records),
        )

    # ------------------------------------------------------------------
    def _verify_execute(
        self,
        req,
        records: List[ToolExecutionRecord],
        checks: List[VerificationCheck],
        failures: List[str],
    ) -> None:
        matching = [
            r
            for r in records
            if not r.read_only
            and r.succeeded
        ]
        if not matching:
            failed_mutation = next((r for r in records if not r.read_only), None)
            reason = (
                failed_mutation.verification_detail or failed_mutation.error
                if failed_mutation
                else "The requested operation was not executed"
            )
            req.fail(reason or "Operation did not complete")
            failures.append(f"{req.id}: {req.error}")
            checks.append(
                VerificationCheck(
                    "execution_completed",
                    False,
                    req.error,
                    Severity.WARNING,
                )
            )
            return

        records_with_ids = [r for r in matching if r.record_ids]
        if not records_with_ids:
            req.fail("Operation reported success but no persisted record could be verified")
            failures.append(f"{req.id}: success reported without a persisted identifier")
            checks.append(
                VerificationCheck(
                    "execution_persisted",
                    False,
                    "Agent reported success but no record identifier was returned by the backend.",
                    Severity.BLOCKING,
                )
            )
            return

        evidence = [f"{r.tool}:{r.action} -> {', '.join(r.record_ids)}" for r in records_with_ids]
        req.complete(evidence)
        checks.append(
            VerificationCheck(
                "execution_persisted",
                True,
                f"Verified persisted record(s): {', '.join(sum([r.record_ids for r in records_with_ids], []))}",
            )
        )

    def _verify_retrieve(
        self,
        req,
        records,
        primary_output,
        expected_analysis,
        response_text,
        checks,
        failures,
    ) -> None:
        if expected_analysis == "client_revenue":
            retrieved = _get_capability(primary_output, "retrieved")
            if retrieved:
                req.complete(["Client revenue data retrieved from invoices"])
                checks.append(VerificationCheck("retrieval", True, "Client revenue data retrieved"))
            else:
                req.fail(
                    "No usable invoices were available for the requested period"
                )
                failures.append(f"{req.id}: {req.error}")
                checks.append(
                    VerificationCheck("retrieval", False, req.error, Severity.WARNING)
                )
            return

        success_records = [r for r in records if r.succeeded and r.read_only]
        if (success_records and _has_data(primary_output)) or response_text.strip():
            if success_records:
                req.complete(
                    [f"{r.tool} returned data for {r.action}" for r in success_records]
                )
            else:
                req.complete(["Response generated from available context"])
            checks.append(VerificationCheck("retrieval", True, "Requested data was retrieved"))
        else:
            req.fail("The required business data could not be retrieved")
            failures.append(f"{req.id}: retrieval failed")
            checks.append(
                VerificationCheck("retrieval", False, req.error, Severity.WARNING)
            )

    def _verify_capability_requirement(
        self,
        req,
        primary_output,
        expected_analysis,
        capability: str,
        fallback_tokens: List[str],
        checks: List[VerificationCheck],
        failures: List[str],
    ) -> None:
        if expected_analysis == "client_revenue":
            value = _get_capability(primary_output, capability)
            if value:
                req.complete([f"Analysis capability '{capability}' confirmed"])
                checks.append(VerificationCheck(capability, True, f"{capability} confirmed"))
            else:
                req.fail(
                    "The data needed for this step was insufficient or the analysis was not completed"
                )
                failures.append(f"{req.id}: {req.error}")
                checks.append(
                    VerificationCheck(capability, False, req.error, Severity.WARNING)
                )
            return

        response_text = str(
            primary_output.get("response") or primary_output.get("message") or ""
        )
        has_structured = _contains_any(" ".join(primary_output.keys()), fallback_tokens)
        if _contains_any(response_text, fallback_tokens) or has_structured:
            req.complete(["Response contains the requested comparison/identification"])
            checks.append(VerificationCheck(capability, True, f"{capability} present"))
        else:
            req.fail("The requested comparison/identification was not found in the result")
            failures.append(f"{req.id}: {req.error}")
            checks.append(
                VerificationCheck(capability, False, req.error, Severity.WARNING)
            )

    def _verify_recommend(
        self,
        req,
        primary_output,
        expected_analysis,
        response_text,
        checks,
        failures,
    ) -> None:
        recommendations = primary_output.get("recommendations")
        if isinstance(recommendations, list) and recommendations:
            req.complete([f"{len(recommendations)} grounded recommendation(s) produced"])
            checks.append(VerificationCheck("recommendations", True, "Recommendations produced"))
            return

        analysis = primary_output.get("analysis")
        if isinstance(analysis, dict):
            recs = analysis.get("recommendations")
            if isinstance(recs, list) and recs:
                req.complete([f"{len(recs)} grounded recommendation(s) produced"])
                checks.append(VerificationCheck("recommendations", True, "Recommendations produced"))
                return

        if _contains_any(
            response_text,
            ["recommend", "you should", "next step", "priority", "action:", "follow up"],
        ):
            req.complete(["Actionable guidance present in response"])
            checks.append(VerificationCheck("recommendations", True, "Guidance present"))
        else:
            req.fail("The request asked for recommendations but none were produced")
            failures.append(f"{req.id}: no recommendations produced")
            checks.append(
                VerificationCheck("recommendations", False, req.error, Severity.WARNING)
            )
