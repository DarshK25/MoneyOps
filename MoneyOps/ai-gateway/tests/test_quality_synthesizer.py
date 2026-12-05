"""Grounded LLM response synthesis and its safety fallbacks."""

import pytest

from app.quality.orchestrator import QualityPipeline
from app.quality.synthesizer import ResponseSynthesizer
from app.quality.task_understanding import build_contract


class FakeLLM:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    async def simple_completion(
        self,
        prompt,
        system_prompt=None,
        temperature=None,
        max_tokens=None,
        task_type=None,
    ):
        self.calls.append(
            {
                "prompt": prompt,
                "system_prompt": system_prompt,
                "max_tokens": max_tokens,
                "task_type": task_type,
            }
        )
        if self.error:
            raise RuntimeError(self.error)
        return self.response


ANALYSIS_OUTPUT = {
    "success": True,
    "operation": "client_revenue_analysis",
    "response": "Top clients: ABC Enterprises Rs.1,50,000; Beta Traders Rs.80,000.",
    "top_clients": [
        {"client": "ABC Enterprises", "current_revenue": 150000, "previous_revenue": 100000},
        {"client": "Beta Traders", "current_revenue": 80000, "previous_revenue": 100000},
    ],
    "declining_clients": [{"client": "Beta Traders", "delta": -20000}],
    "recommendations": [{"action": "Follow up with Beta Traders"}],
    "capabilities": {
        "retrieved": True,
        "compared": True,
        "identified_declining": True,
        "recommendations": True,
    },
}


@pytest.mark.asyncio
async def test_synthesizer_answers_the_question_with_grounded_facts():
    llm = FakeLLM(
        response=(
            "ABC Enterprises is still your largest client at Rs.1,50,000 this quarter. "
            "Beta Traders fell by Rs.20,000, so I would prioritise a follow-up with them."
        )
    )
    synthesizer = ResponseSynthesizer(llm=llm)
    contract = build_contract(
        "Which client should I follow up with this quarter?", org_id="org_1"
    )

    result = await synthesizer.synthesize(
        user_message="Which client should I follow up with this quarter?",
        contract=contract,
        primary_output=ANALYSIS_OUTPUT,
        deterministic_message="Top clients: ABC, Beta.",
    )

    assert result["used_llm"] is True
    assert "ABC Enterprises" in result["message"]
    prompt = llm.calls[0]["prompt"]
    assert "Which client should I follow up with this quarter?" in prompt
    assert "150000" in prompt
    assert "Follow up with Beta Traders" in prompt
    assert "deterministic_reference" in prompt
    assert "Never invent" in llm.calls[0]["system_prompt"]


@pytest.mark.asyncio
async def test_synthesizer_skips_llm_when_there_are_no_structured_facts():
    llm = FakeLLM(response="should not be used")
    synthesizer = ResponseSynthesizer(llm=llm)
    contract = build_contract("Show my revenue", org_id="org_1")

    result = await synthesizer.synthesize(
        user_message="Show my revenue",
        contract=contract,
        primary_output={"success": True, "operation": "balance_check", "response": "Rs.100"},
        deterministic_message="Rs.100",
    )

    assert result["used_llm"] is False
    assert result["message"] == "Rs.100"
    assert result["fallback_reason"] == "no_structured_facts"
    assert llm.calls == []


@pytest.mark.asyncio
async def test_synthesizer_skips_llm_for_failed_execution():
    llm = FakeLLM(response="should not be used")
    synthesizer = ResponseSynthesizer(llm=llm)
    contract = build_contract("Create an invoice for ABC for 5000", org_id="org_1")

    result = await synthesizer.synthesize(
        user_message="Create an invoice for ABC for 5000",
        contract=contract,
        primary_output={"success": False, "operation": "invoice_created", "response": "failed"},
        deterministic_message="I couldn't create that invoice.",
    )

    assert result["used_llm"] is False
    assert result["fallback_reason"] == "execution_failed"
    assert llm.calls == []


@pytest.mark.asyncio
async def test_synthesizer_falls_back_on_llm_error():
    llm = FakeLLM(error="provider unavailable")
    synthesizer = ResponseSynthesizer(llm=llm)
    contract = build_contract("Show my top clients by revenue", org_id="org_1")

    result = await synthesizer.synthesize(
        user_message="Show my top clients by revenue",
        contract=contract,
        primary_output=ANALYSIS_OUTPUT,
        deterministic_message="Top clients: ABC, Beta.",
    )

    assert result["used_llm"] is False
    assert result["message"] == "Top clients: ABC, Beta."
    assert result["fallback_reason"].startswith("llm_error")


@pytest.mark.asyncio
async def test_synthesizer_uses_short_prompt_for_voice():
    llm = FakeLLM(response="ABC is your top client at Rs.1,50,000.")
    synthesizer = ResponseSynthesizer(llm=llm)
    contract = build_contract("Top client this quarter", org_id="org_1")

    await synthesizer.synthesize(
        user_message="Top client this quarter",
        contract=contract,
        primary_output=ANALYSIS_OUTPUT,
        deterministic_message="ABC Rs.1,50,000.",
        is_voice=True,
    )

    assert llm.calls[0]["max_tokens"] == 260
    assert "spoken aloud" in llm.calls[0]["prompt"]


def test_assess_can_evaluate_a_synthesized_message():
    pipeline = QualityPipeline()
    contract = build_contract("Show my top clients by revenue", org_id="org_1")
    record = pipeline.record_from_output(contract, "finance_executor", ANALYSIS_OUTPUT)

    _, evaluation = pipeline.assess(
        contract=contract,
        records=[record],
        primary_output=ANALYSIS_OUTPUT,
        message="Revenue is Rs.9,99,999 according to the analysis.",
    )

    groundedness = next(
        finding for finding in evaluation.findings if finding.dimension == "factual_groundedness"
    )
    assert groundedness.passed is False
