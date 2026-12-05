"""
Deterministic task understanding for MoneyOps requests.

The goal is not to *guess* intent with an LLM here - the intent classifier
already does that. This module turns a request into an explicit list of
verifiable requirements ("retrieve", "compare", "identify", "recommend",
"execute") so the rest of the pipeline can independently check whether every
part of the request was actually fulfilled.

It is intentionally rule-based: transparent, fast, auditable and testable
without network access.
"""
from __future__ import annotations

import re
from typing import Any, List, Optional

from app.quality.models import RequirementKind, TaskContract


_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "fifteen": 15,
    "twenty": 20,
}


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE | re.DOTALL) is not None


def _parse_top_n(text: str) -> Optional[int]:
    match = re.search(r"\btop\s+(\d+|" + "|".join(_NUMBER_WORDS) + r")\b", text, re.I)
    if match:
        token = match.group(1).lower()
        return int(token) if token.isdigit() else _NUMBER_WORDS.get(token)
    match = re.search(r"\b(\d+)\s+(?:clients?|customers?|accounts?)\b", text, re.I)
    if match:
        return int(match.group(1))
    return None


def _period_hint(text: str) -> Optional[str]:
    if _has(r"\b(this|current)\s+quarter\b", text):
        return "current_quarter"
    if _has(r"\b(last|previous|prior)\s+quarter\b", text):
        return "previous_quarter"
    if _has(r"\b(this|current)\s+month\b", text):
        return "current_month"
    if _has(r"\b(last|previous|prior)\s+month\b", text):
        return "previous_month"
    if _has(r"\bquarter\b|\bq[1-4]\b", text):
        return "current_quarter"
    if _has(r"\b(year|ytd|year to date)\b", text):
        return "current_year"
    if _has(r"\bmonth\b", text):
        return "current_month"
    return None


def _intent_value(intent: Any) -> Optional[str]:
    if intent is None:
        return None
    return getattr(intent, "value", str(intent))


def build_contract(
    user_message: str,
    intent: Any = None,
    org_id: str = "",
    user_id: Optional[str] = None,
) -> TaskContract:
    """Build a TaskContract describing every independently checkable requirement."""
    text = (user_message or "").strip()
    lower = text.lower()

    contract = TaskContract(
        raw_request=text,
        org_id=org_id or "",
        user_id=user_id,
        intent=_intent_value(intent),
    )

    if not text:
        contract.add_requirement("Ask the user for the information needed to proceed", RequirementKind.CLARIFY)
        contract.refresh_status()
        return contract

    # --- signal detection -------------------------------------------------
    is_mutating = _has(
        r"\b(create|make|generate|raise|issue|add|send|delete|update|record|mark)\b"
        r".{0,40}\b(invoice|payment|expense|client|customer|reminder|email)\b",
        lower,
    ) or _has(
        r"\b(record|mark)\b.{0,30}\b(paid|payment received)\b", lower
    )

    has_data_noun = _has(
        r"\b(clients?|customers?|invoices?|payments?|transactions?|revenue|sales|"
        r"expenses?|profit|cash|balance|receivables?|overdue|deadlines?|"
        r"compliance|growth|forecast|churn|risk|burn|runway)\b",
        lower,
    )
    has_retrieve_verb = _has(
        r"\b(show|list|get|find|retrieve|give me|display|report|summar\w*|"
        r"what(?:'s| is| are)|how many|how much|which|tell me|breakdown|status|"
        r"analy[sz]e|diagnos\w*|explain|assess|check)\b",
        lower,
    )

    wants_compare = _has(
        r"\b(compare|compared|versus|vs\.?|against|last quarter|previous quarter|"
        r"prior quarter|last month|previous month|month[\s-]*over[\s-]*month|"
        r"quarter[\s-]*over[\s-]*quarter|year[\s-]*over[\s-]*year|change|"
        r"increased?|decreased?|declined?|growth|drop(?:ped)?|trend)\b",
        lower,
    ) and _has(
        r"\b(quarter|month|year|period|compared|versus|vs\.?|against|trend|"
        r"declin\w*|change|grew|growth|drop\w*)\b",
        lower,
    )

    wants_identify_declines = _has(
        r"\b(declin\w*|dropped?|decreas\w*|down\b|at risk|churn\w*|anomal\w*|"
        r"unusual|which (?:clients?|customers?).{0,40}(?:declin|drop|decreas|risk|"
        r"stopped|reduced)|whose (?:revenue|sales).{0,30}(?:declin|drop|decreas))",
        lower,
    )

    wants_recommend = _has(
        r"\b(recommend\w*|advice|advise|suggest\w*|what (?:actions?|should i do)|"
        r"next steps?|action plan|how (?:can|do|should) i|improve|optimi[sz]e|"
        r"what should we do|take action|fix)\b",
        lower,
    )

    wants_analysis = _has(
        r"\b(analy[sz]e|analysis|diagnos\w*|why|explain|assess\w*|forecast|"
        r"predict\w*|root cause|health|performance|summary|breakdown)\b",
        lower,
    )

    is_client_revenue = (
        _has(r"\b(clients?|customers?|accounts?)\b", lower)
        and _has(r"\b(revenue|sales|billing|spend|spent)\b", lower)
    )
    top_n = _parse_top_n(lower)
    period_hint = _period_hint(lower)

    contract.metadata.update(
        {
            "mutating": is_mutating,
            "expected_analysis": "client_revenue" if is_client_revenue else None,
            "top_n": top_n,
            "period_hint": period_hint,
            "requested_compare": wants_compare,
            "requested_identify_declines": wants_identify_declines,
            "requested_recommendations": wants_recommend,
            "is_analytical": wants_analysis or wants_compare or wants_identify_declines,
        }
    )

    # --- requirement construction ----------------------------------------
    if is_mutating:
        if _has(r"\binvoice\b", lower) and _has(r"\b(create|make|generate|raise|issue)\b", lower):
            desc = "Create the requested invoice and persist it"
        elif _has(r"\bpayment\b", lower) or _has(r"\bpaid\b", lower):
            desc = "Record the requested payment and persist it"
        elif _has(r"\bexpense\b", lower):
            desc = "Record the requested expense and persist it"
        elif _has(r"\bclient\b|\bcustomer\b", lower):
            desc = "Create the requested client and persist it"
        else:
            desc = "Execute the requested business operation and persist the result"
        contract.add_requirement(desc, RequirementKind.EXECUTE)

    if is_client_revenue:
        if wants_compare or period_hint:
            contract.add_requirement(
                "Retrieve client revenue for the current and previous period",
                RequirementKind.RETRIEVE,
            )
            contract.add_requirement(
                "Compare current and previous period revenue per client",
                RequirementKind.COMPARE,
            )
        else:
            contract.add_requirement(
                f"Retrieve the top {top_n or 'requested number of'} clients by revenue",
                RequirementKind.RETRIEVE,
            )
        if wants_identify_declines:
            contract.add_requirement(
                "Identify clients whose revenue declined",
                RequirementKind.IDENTIFY,
            )
        if wants_recommend:
            contract.add_requirement(
                "Provide actionable recommendations grounded in the revenue findings",
                RequirementKind.RECOMMEND,
            )
        if not contract.requirements:
            contract.add_requirement(
                "Analyze client revenue and report the findings",
                RequirementKind.ANALYZE,
            )
    else:
        if has_data_noun and (has_retrieve_verb or wants_analysis) and (
            not is_mutating or has_retrieve_verb
        ):
            contract.add_requirement(
                "Retrieve the relevant business records for this request",
                RequirementKind.RETRIEVE,
            )
        if wants_compare:
            contract.add_requirement(
                "Compare the requested periods/metrics and report the difference",
                RequirementKind.COMPARE,
            )
        if wants_identify_declines:
            contract.add_requirement(
                "Identify the problematic or declining items requested",
                RequirementKind.IDENTIFY,
            )
        if wants_analysis and not wants_compare and not wants_identify_declines:
            contract.add_requirement(
                "Analyze the retrieved business data and explain the findings",
                RequirementKind.ANALYZE,
            )
        if wants_recommend:
            contract.add_requirement(
                "Provide actionable recommendations grounded in the retrieved data",
                RequirementKind.RECOMMEND,
            )
        if not contract.requirements:
            contract.add_requirement(
                "Answer the user's request", RequirementKind.RESPOND
            )

    # Deduplicate requirements of the same kind+description while preserving order.
    seen = set()
    unique: List = []
    for req in contract.requirements:
        key = (req.kind, req.description)
        if key in seen:
            continue
        seen.add(key)
        unique.append(req)
    contract.requirements = unique
    for index, req in enumerate(contract.requirements, start=1):
        req.id = f"r{index}"

    contract.refresh_status()
    return contract
