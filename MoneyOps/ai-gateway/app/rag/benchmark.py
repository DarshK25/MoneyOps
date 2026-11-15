"""
RAG chunking benchmark — offline, deterministic, no network.

Measures per-strategy:
    docs/s, chunks/s, chars/s, chunk-size distribution stats, and the
    fragmentation ratio (chunks-per-1000-chars) which predicts retrieval
    behavior: too small -> noisy hits, too large -> diluted embeddings.

Run:  python -m app.rag.benchmark [--docs 50] [--json out.json]
"""

import argparse
import json
import statistics
import time
from datetime import datetime
from typing import Any, Dict, List

from app.rag.chunkers import get_chunker, recommend_strategy

# ============================================================================
# Synthetic corpus generators (deterministic content, varied structure)
# ============================================================================

_PROSE_BASE = (
    "The GST registration threshold for service providers is twenty lakh rupees "
    "of aggregate turnover in a financial year. Output tax must be computed on "
    "the correct HSN classification of each supply. Interest on delayed filing "
    "accrues per the notified rate. Late filing attracts a fee that compounds "
    "per day of delay. Input tax credit depends on supplier compliance. "
    "Collections teams should track receivables aging buckets by client. "
)

_MARKDOWN_SECTION = (
    "Late payment penalty is 1.5 percent per month of the outstanding sum. "
    "Finance teams should reconcile the aging bucket weekly and trigger the "
    "escalation ladder when a client crosses 60 days. Interest accrues per "
    "the notified rate and compounds per day of delay.\n\n"
)


def _make_prose_docs(n: int, target_chars: int = 8000) -> List[str]:
    docs = []
    for i in range(n):
        repeats = max(1, target_chars // len(_PROSE_BASE))
        body = (_PROSE_BASE * repeats)
        docs.append(f"Invoice {i}: {body}")
    return docs


def _make_markdown_docs(n: int, target_chars: int = 8000) -> List[str]:
    docs = []
    for i in range(n):
        section = "".join(_MARKDOWN_SECTION for _ in range(max(1, (target_chars // 3) // len(_MARKDOWN_SECTION))))
        body = f"# Playbook for client {i}\n\n{section}"
        body += f"## Late Fees\n\n{section}"
        body += f"## Disputes\n\n{section}"
        docs.append(body)
    return docs


def _summarize_chunks(chunks: List[Any]) -> Dict[str, Any]:
    sizes = [c.char_count for c in chunks]
    if not sizes:
        return {"count": 0}
    return {
        "count": len(sizes),
        "mean_chars": round(statistics.mean(sizes), 1),
        "p95_chars": round(sorted(sizes)[max(0, int(len(sizes) * 0.95) - 1)], 0),
        "min_chars": min(sizes),
    }


def run_benchmark(num_docs: int = 50) -> Dict[str, Any]:
    prose_docs = _make_prose_docs(num_docs)
    md_docs = _make_markdown_docs(num_docs)
    total_chars = sum(len(d) for d in prose_docs) + sum(len(d) for d in md_docs)

    scenarios = [
        # NOTE 'fixed' budget unit is whitespace tokens (~1.3 chars/token), the
        # others are char budgets — that is why its mean_chunk_chars is larger.
        {"name": "fixed-800-tokens", "strategy": "fixed", "docs": prose_docs},
        {"name": "sentence-800-chars", "strategy": "sentence", "docs": prose_docs},
        {"name": "recursive-800-chars", "strategy": "recursive", "docs": prose_docs},
        {"name": "markdown-800-chars", "strategy": "markdown", "docs": md_docs},
    ]

    results: List[Dict[str, Any]] = []
    for scenario in scenarios:
        chunker = get_chunker(scenario["strategy"], chunk_size=800, chunk_overlap=120)
        started = time.perf_counter()
        chunks = []
        for doc in scenario["docs"]:
            chunks.extend(chunker.chunk(doc, f"bench_{scenario['strategy']}"))
        elapsed = time.perf_counter() - started
        summary = _summarize_chunks(chunks)
        chars = sum(c.char_count for c in chunks)
        results.append({
            "scenario": scenario["name"],
            "docs": len(scenario["docs"]),
            "chunks": summary["count"],
            "mean_chunk_chars": summary.get("mean_chars"),
            "p95_chunk_chars": summary.get("p95_chars"),
            "fragmentation_per_1k_chars": round(summary["count"] / (chars / 1000.0), 3) if chars else 0,
            "elapsed_s": round(elapsed, 4),
            "docs_per_s": round(len(scenario["docs"]) / elapsed, 1),
            "chunks_per_s": round(summary["count"] / elapsed, 0) if summary["count"] else 0,
            "chars_per_s": round(chars / elapsed, 0),
        })

    # recommendation sanity check: run on the same corpus and confirm agreement
    auto_assignments = {}
    for doc in (prose_docs[:5] + md_docs[:5]):
        auto_assignments[recommend_strategy(doc[:400])] = auto_assignments.get(recommend_strategy(doc[:400]), 0) + 1

    return {
        "run_at": datetime.utcnow().isoformat(),
        "corpus": {
            "docs": len(prose_docs) + len(md_docs),
            "total_chars": total_chars,
        },
        "results": results,
        "auto_strategy_assignments": auto_assignments,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Chunking benchmark")
    parser.add_argument("--docs", type=int, default=50)
    parser.add_argument("--json", dest="json_out", default=None)
    args = parser.parse_args()

    report = run_benchmark(num_docs=args.docs)
    print(json.dumps(report, indent=2))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)


if __name__ == "__main__":
    main()
