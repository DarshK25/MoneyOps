"""
CI-facing tests for the RAG eval harness and chunking benchmark.

These pin *quality*, not just behavior: retrieval recall must stay above a
floor, and the benchmark must stay deterministic and fast.
"""

import os
import sys

_proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _proj_root not in sys.path:
    sys.path.insert(0, _proj_root)

from tests.eval_rag_retrieval import run_offline_eval, QUERIES  # noqa: E402
from app.rag.benchmark import run_benchmark           # noqa: E402
from app.rag.chunkers import get_chunker              # noqa: E402


class TestRagEval:
    def test_eval_runs_and_reports_all_metrics(self):
        report = run_offline_eval(top_k=4, min_score=0.01)
        assert report["mode"] == "offline"
        assert report["queries"] == len(QUERIES)
        assert report["queries"] >= 40  # reliability proof needs a real sample size
        for metric in ("precision_at_k", "recall_at_k", "mrr",
                       "p50_retrieval_ms", "p95_retrieval_ms"):
            assert metric in report
        assert all(per["hit"] is not None for per in report["per_query"])

    def test_retrieval_quality_floor(self):
        """Regression floor: pipeline must not silently degrade below this."""
        report = run_offline_eval(top_k=4, min_score=0.01)
        assert report["recall_at_k"] >= 0.8
        assert report["mrr"] >= 0.7

    def test_results_are_deterministic(self):
        r1 = run_offline_eval()
        r2 = run_offline_eval()
        assert r1["precision_at_k"] == r2["precision_at_k"]
        assert r1["recall_at_k"] == r2["recall_at_k"]


class TestChunkBenchmark:
    def test_benchmark_runs_all_strategies(self):
        report = run_benchmark(num_docs=10)
        names = [r["scenario"] for r in report["results"]]
        assert names == ["fixed-800-tokens", "sentence-800-chars",
                         "recursive-800-chars", "markdown-800-chars"]
        for result in report["results"]:
            assert result["chunks"] > 0
            assert 0 < result["fragmentation_per_1k_chars"] < 10
            assert result["elapsed_s"] < 5

    def test_char_budget_strategies_stay_near_budget(self):
        report = run_benchmark(num_docs=10)
        by_name = {r["scenario"]: r for r in report["results"]}
        # sentence and recursive must pack close to the 800-char budget
        assert abs(by_name["sentence-800-chars"]["mean_chunk_chars"] - 800) < 200
        assert abs(by_name["recursive-800-chars"]["mean_chunk_chars"] - 760) < 200

    def test_markdown_breadcrumb_strategy_survives_benchmark(self):
        report = run_benchmark(num_docs=6)
        by_scenario = {r["scenario"] for r in report["results"]}
        assert "markdown-800-chars" in by_scenario
        chunker = get_chunker("markdown", chunk_size=800, chunk_overlap=120)
        samples = chunker.chunk(md_corpus_sample(), "verify-md")
        assert any("Heading" in c.metadata.get("heading_path", "") or
                   "H2" in c.metadata.get("heading_path", "") for c in samples)


def md_corpus_sample():
    sections = "## H2 body text goes here and repeats.\n\n" * 4
    return "# Heading\n\n" + sections
