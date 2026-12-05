"""
Response quality evaluation.

Deterministic checks run first because most quality properties of a business
answer can be checked mechanically (did execution succeed? are figures traceable?
does the prose claim completion that was not verified?). This evaluator does not
ask another LLM whether the answer "sounds good".
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from app.quality.models import (
    EvaluationFinding,
    EvaluationResult,
    RequirementKind,
    RequirementStatus,
    Severity,
    TaskContract,
    ToolExecutionRecord,
    VerificationResult,
)

_MONEY_RE = re.compile(r"(?:rs\.?|inr|₹)\s*([\d][\d,]*(?:\.\d+)?)", re.IGNORECASE)
_SUCCESS_CLAIM_RE = re.compile(
    r"\b(created|generated|sent|recorded|marked as paid|successfully|completed|"
    r"has been|have been|is done|was successful)\b",
    re.IGNORECASE,
)
_COMPLETION_CLAIM_RE = re.compile(
    r"\b(all (?:tasks?|requests?|items?)|everything you asked|all requested|"
    r"completed all|fully completed|i have completed)\b",
    re.IGNORECASE,
)
_CLARIFICATION_RE = re.compile(
    r"\b(please provide|i need|which (?:invoice|client)|could you (?:clarify|provide)|"
    r"missing|to proceed|tell me the)\b",
    re.IGNORECASE,
)
_NARRATIVE_KEYS = {"response", "message", "answer", "synthesized", "synthesized_answer"}


def _structured_evidence(value: Any) -> Any:
    """Strip prose so figures must be traceable to data, not to the answer itself."""
    if isinstance(value, dict):
        return {
            key: _structured_evidence(item)
            for key, item in value.items()
            if str(key).lower() not in _NARRATIVE_KEYS
        }
    if isinstance(value, (list, tuple, set)):
        return [_structured_evidence(item) for item in value]
    return value


def _normalize_amount(value: str) -> Optional[int]:
    try:
        return int(round(float(value.replace(",", ""))))
    except (TypeError, ValueError):
        return None


def extract_money_amounts(text: str) -> List[int]:
    amounts = []
    for match in _MONEY_RE.finditer(text or ""):
        normalized = _normalize_amount(match.group(1))
        if normalized is not None:
            amounts.append(normalized)
    return amounts


class ResponseEvaluator:
    """Evaluate a proposed response against the contract and verified evidence."""

    def evaluate(
        self,
        contract: TaskContract,
        verification: VerificationResult,
        message: str,
        records: List[ToolExecutionRecord],
        primary_output: Dict[str, Any],
        evaluation_context: Optional[Dict[str, Any]] = None,
    ) -> EvaluationResult:
        findings: List[EvaluationFinding] = []
        blocking: List[str] = []
        suggestions: List[str] = []
        context = evaluation_context or {}
        message = (message or "").strip()
        primary_output = primary_output if isinstance(primary_output, dict) else {}

        execute_requirements = [
            r for r in contract.requirements if r.kind == RequirementKind.EXECUTE
        ]
        unmet = contract.unmet_required
        clarification_expected = bool(_CLARIFICATION_RE.search(message)) and bool(unmet)

        # 1. Intent accuracy -------------------------------------------------
        findings.append(
            EvaluationFinding(
                "intent_accuracy",
                bool(contract.requirements),
                1.0 if contract.requirements else 0.0,
                f"{len(contract.requirements)} verifiable requirement(s) derived from the request",
            )
        )

        # 2. Completeness ----------------------------------------------------
        completeness = contract.completion_ratio
        findings.append(
            EvaluationFinding(
                "completeness",
                completeness >= 1.0,
                completeness,
                f"{sum(1 for r in contract.required_requirements if r.status == RequirementStatus.COMPLETED)}"
                f"/{len(contract.required_requirements)} required requirements completed",
                Severity.INFO if completeness >= 1.0 else Severity.WARNING,
            )
        )
        if unmet:
            suggestions.append(
                "Unmet requirements: " + "; ".join(r.description for r in unmet)
            )

        # 3. Execution correctness ------------------------------------------
        failed_exec = [r for r in execute_requirements if r.status != RequirementStatus.COMPLETED]
        unverified_mutations = [
            r for r in records if not r.read_only and r.succeeded and not r.record_ids
        ]
        exec_ok = not failed_exec and not unverified_mutations
        findings.append(
            EvaluationFinding(
                "execution_correctness",
                exec_ok,
                1.0 if exec_ok else 0.0,
                "All requested operations verified"
                if exec_ok
                else "A requested operation was not verified as persisted",
                Severity.INFO if exec_ok else Severity.WARNING,
            )
        )

        # 4. False success claims (blocking) --------------------------------
        claims_success = bool(_SUCCESS_CLAIM_RE.search(message))
        false_success = claims_success and not exec_ok and not clarification_expected
        findings.append(
            EvaluationFinding(
                "no_false_success_claim",
                not false_success,
                0.0 if false_success else 1.0,
                (
                    "Response claims the operation succeeded although it was not verified"
                    if false_success
                    else "No unverified success claim detected"
                ),
                Severity.BLOCKING if false_success else Severity.INFO,
            )
        )
        if false_success:
            blocking.append(
                "Response claims completion of an operation that could not be verified"
            )

        # 5. Factual groundedness -------------------------------------------
        amounts = extract_money_amounts(message)
        grounded_ok = True
        grounded_detail = "No monetary figures asserted"
        if amounts:
            evidence_blob = json.dumps(_structured_evidence(primary_output), default=str)
            traceable = any(str(a) in evidence_blob for a in amounts)
            # If the amount is a simple recomposition, also allow the raw
            # comma-less form to match.
            if not traceable:
                traceable = any(
                    f"{a:,}" in evidence_blob or f"{a}" in evidence_blob for a in amounts
                )
            grounded_ok = traceable
            grounded_detail = (
                f"{len(amounts)} monetary figure(s); "
                + ("at least one is traceable to execution evidence" if traceable
                   else "none are traceable to execution evidence")
            )
            if not traceable:
                suggestions.append(
                    "Some figures in the response could not be traced to the executed tool results"
                )
        findings.append(
            EvaluationFinding(
                "factual_groundedness",
                grounded_ok,
                1.0 if grounded_ok else 0.5,
                grounded_detail,
                Severity.WARNING if not grounded_ok else Severity.INFO,
            )
        )

        # 6. Contextual relevance / scope -----------------------------------
        needs_org = any(
            r.kind in (RequirementKind.RETRIEVE, RequirementKind.EXECUTE, RequirementKind.ANALYZE)
            for r in contract.requirements
        )
        scope_ok = bool(contract.org_id) or not needs_org
        findings.append(
            EvaluationFinding(
                "context_relevance",
                scope_ok,
                1.0 if scope_ok else 0.0,
                (
                    f"Scoped to organization {contract.org_id}"
                    if scope_ok
                    else "Business data requested without organization scope"
                ),
                Severity.INFO if scope_ok else Severity.BLOCKING,
            )
        )
        if not scope_ok:
            blocking.append("Request could not be safely scoped to an organization")

        # 7. Internal consistency -------------------------------------------
        completion_claim = bool(_COMPLETION_CLAIM_RE.search(message))
        inconsistent = completion_claim and bool(unmet)
        findings.append(
            EvaluationFinding(
                "internal_consistency",
                not inconsistent,
                0.0 if inconsistent else 1.0,
                (
                    "Response claims the whole request was completed while requirements remain unmet"
                    if inconsistent
                    else "Response is consistent with execution status"
                ),
                Severity.BLOCKING if inconsistent else Severity.INFO,
            )
        )
        if inconsistent:
            blocking.append("Response overstates completion relative to verified work")

        # 8. Clarity and actionability --------------------------------------
        needs_recommendations = any(
            r.kind == RequirementKind.RECOMMEND for r in contract.requirements
        )
        has_recommendations = bool(primary_output.get("recommendations")) or bool(
            re.search(r"\b(recommend|next step|priority|follow up|you should)\b", message, re.I)
        )
        clarity_ok = len(message) >= 20 and (has_recommendations or not needs_recommendations)
        findings.append(
            EvaluationFinding(
                "clarity_actionability",
                clarity_ok,
                1.0 if clarity_ok else 0.6,
                "Response is clear and actionable"
                if clarity_ok
                else "Response is missing clear next steps",
                Severity.INFO if clarity_ok else Severity.WARNING,
            )
        )

        # 9. Security / data-access compliance ------------------------------
        security_ok = scope_ok and not context.get("cross_org_leak_detected", False)
        findings.append(
            EvaluationFinding(
                "security_compliance",
                security_ok,
                1.0 if security_ok else 0.0,
                "Authorization and organization boundaries respected"
                if security_ok
                else "Potential organization-boundary violation",
                Severity.INFO if security_ok else Severity.BLOCKING,
            )
        )
        if not security_ok and scope_ok:
            blocking.append("Potential organization-boundary violation")

        # --- aggregate ----------------------------------------------------
        weights = {
            "intent_accuracy": 1.0,
            "completeness": 2.0,
            "execution_correctness": 2.0,
            "no_false_success_claim": 3.0,
            "factual_groundedness": 2.0,
            "context_relevance": 1.5,
            "internal_consistency": 1.5,
            "clarity_actionability": 1.0,
            "security_compliance": 2.0,
        }
        total_weight = sum(weights.values())
        weighted = sum(
            f.score * weights.get(f.dimension, 1.0) for f in findings
        ) / total_weight

        passed = not blocking
        return EvaluationResult(
            passed=passed,
            score=weighted,
            findings=findings,
            blocking_issues=blocking,
            suggestions=suggestions,
        )
