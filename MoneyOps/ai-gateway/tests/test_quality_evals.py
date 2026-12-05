"""Run the offline quality eval suite as a regression gate."""
from app.quality.evals import run_offline_evaluations


def test_offline_quality_suite_fully_passes():
    report = run_offline_evaluations()

    failing = [r for r in report["results"] if not r["passed"]]
    assert not failing, "Failing eval cases: " + repr(
        [
            {
                "name": r["name"],
                "failed_assertions": [k for k, v in r["assertions"].items() if not v],
                "verification": r["verification_status"],
                "response": r["response"],
            }
            for r in failing
        ]
    )
    assert report["pass_rate"] == 1.0
    assert report["cases"] >= 7
    assert report["verified_cases"] >= 4
    assert report["duration_ms"] >= 0
