"""
End-to-end latency benchmark for the AI Gateway chat pipeline.

Measures REAL latency with REAL LLM calls:
  - Cold phase:  chat_completion with skip_cache=True (full provider round-trip)
  - Warm phase:  identical queries through the normal pipeline (cache hits)

Unlike the cache-lookup benchmark (app.cache.benchmark), this measures the
whole request path — provider network time, serialization, and the cache
tier — so the numbers are honest p50/p90/p95/p99 figures, not a hardcoded
cold-path estimate.

CLI:
    python -m app.cache.latency_benchmark --requests 1000 --concurrency 8

Defaults are deliberately large: 1,000 requests (200 cold / 800 warm) at
concurrency 8. Groq free-tier rate limits can extend runtime; the script
prints progress and degrades to fewer providers automatically.
"""
import argparse
import asyncio
import json
import random
import statistics
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.cache.benchmark import BENCHMARK_QUERY_SETS
from app.llm.multi_provider import llm_client
from app.utils.logger import get_logger

logger = get_logger(__name__)

SYSTEM_PROMPT = "You are a financial assistant. Answer concisely in 2 sentences."


@dataclass
class LatencySample:
    latency_ms: float
    source: str            # "llm_cold" | "llm_warm" | "cache_hit"
    category: str
    query: str
    tokens: int = 0
    error: Optional[str] = None


@dataclass
class PhaseStats:
    name: str
    samples: List[LatencySample] = field(default_factory=list)

    def summary(self) -> Dict[str, Any]:
        ok = [s for s in self.samples if s.error is None]
        latencies = sorted(s.latency_ms for s in ok)
        errors = [s for s in self.samples if s.error is not None]
        tokens = sum(s.tokens for s in ok)

        def pct(p: float) -> float:
            if not latencies:
                return 0.0
            idx = min(len(latencies) - 1, max(0, round(p / 100 * (len(latencies) + 1) - 1)))
            return round(latencies[idx], 1)

        return {
            "phase": self.name,
            "requests": len(self.samples),
            "errors": len(errors),
            "mean_ms": round(statistics.fmean(latencies), 1) if latencies else 0.0,
            "median_ms": pct(50),
            "p50_ms": pct(50),
            "p90_ms": pct(90),
            "p95_ms": pct(95),
            "p99_ms": pct(99),
            "min_ms": round(latencies[0], 1) if latencies else 0.0,
            "max_ms": round(latencies[-1], 1) if latencies else 0.0,
            "stdev_ms": round(statistics.pstdev(latencies), 1) if len(latencies) > 1 else 0.0,
            "total_tokens": tokens,
        }


def _build_query_pool(cold_count: int, warm_count: int) -> tuple[List[Dict[str, str]], List[str]]:
    """Build (cold_queries, warm_queries) where warm queries are exact repeats
    of cold queries (so the warm phase exercises the cache-hit path)."""
    pool: List[Dict[str, str]] = []
    for qs in BENCHMARK_QUERY_SETS:
        for variant in qs["variants"]:
            pool.append({"query": variant, "category": qs["category"]})
    if not pool:
        raise RuntimeError("benchmark query pool is empty")

    random.seed(42)  # reproducible draw

    cold = [pool[i % len(pool)] for i in range(cold_count)]
    # Warm phase replays the same queries so every call is a cache candidate
    warm = [cold[i % max(len(cold), 1)] for i in range(warm_count)]
    random.shuffle(warm)
    return cold, warm


async def _run_phase(
    phase_name: str,
    queries: List[Dict[str, str]],
    skip_cache: bool,
    concurrency: int,
    max_tokens: int,
    progress: bool = False,
) -> PhaseStats:
    stats = PhaseStats(name=phase_name)
    sem = asyncio.Semaphore(max(1, concurrency))
    progress_every = max(1, len(queries) // 10)

    async def one(item: Dict[str, str], idx: int):
        async with sem:
            start = time.perf_counter()
            error = None
            tokens = 0
            source = "llm_cold" if skip_cache else "cache_hit"
            try:
                result = await llm_client.chat_completion(
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": item["query"]},
                    ],
                    max_tokens=max_tokens,
                    temperature=0.3,
                    skip_cache=skip_cache,
                )
                tokens = result.get("usage", {}).get("total_tokens", 0)
                if result.get("_cached"):
                    source = "cache_hit"
                else:
                    source = "llm_cold" if skip_cache else "llm_warm"
            except Exception as exc:
                error = str(exc)[:200]
                logger.warning("latency_benchmark_request_failed",
                               phase=phase_name, error=error)
            latency_ms = (time.perf_counter() - start) * 1000
            sample = LatencySample(
                latency_ms=latency_ms,
                source=source,
                category=item["category"],
                query=item["query"][:80],
                tokens=tokens,
                error=error,
            )
            stats.samples.append(sample)
            if progress and (idx + 1) % progress_every == 0:
                status = sample.error and "ERR" or f"{sample.latency_ms:.0f}ms"
                print(f"[latency-benchmark] {phase_name}: {idx + 1}/{len(queries)} last={status}")

    await asyncio.gather(*(one(item, i) for i, item in enumerate(queries)))
    return stats


def _per_category(samples: List[LatencySample]) -> List[Dict[str, Any]]:
    by_cat: Dict[str, List[float]] = {}
    for s in samples:
        if s.error is None:
            by_cat.setdefault(s.category, []).append(s.latency_ms)
    report = []
    for cat, lats in sorted(by_cat.items()):
        lats_sorted = sorted(lats)
        report.append({
            "category": cat,
            "requests": len(lats),
            "mean_ms": round(statistics.fmean(lats), 1),
            "p95_ms": round(lats_sorted[min(len(lats_sorted) - 1, round(0.95 * len(lats_sorted) + 0.5) - 1)], 1),
        })
    return report


async def run_latency_benchmark(
    total_requests: int = 1000,
    cold_ratio: float = 0.2,
    concurrency: int = 8,
    max_tokens: int = 300,
    progress: bool = True,
) -> Dict[str, Any]:
    """Run the cold/warm latency benchmark and return the full report.

    max_tokens needs headroom for reasoning models (e.g. gpt-oss burns
    tokens on reasoning first) — too small and content comes back empty,
    which cannot be cached and shows up as warm misses.
    """
    if not (llm_client and llm_client.providers):
        raise RuntimeError("No LLM providers configured — cannot run latency benchmark")

    total_requests = max(2, total_requests)
    cold_count = max(1, int(total_requests * cold_ratio))
    warm_count = max(1, total_requests - cold_count)

    cold_queries, warm_queries = _build_query_pool(cold_count, warm_count)

    providers = sorted(llm_client.providers.keys())
    started = datetime.now(timezone.utc)
    wall_start = time.perf_counter()
    print(f"[latency-benchmark] requests={cold_count} cold + {warm_count} warm "
          f"(total {cold_count + warm_count}), concurrency={concurrency}, "
          f"providers={providers}")

    cold_stats = await _run_phase("cold", cold_queries, skip_cache=True,
                                  concurrency=concurrency, max_tokens=max_tokens,
                                  progress=progress)
    warm_stats = await _run_phase("warm", warm_queries, skip_cache=False,
                                  concurrency=concurrency, max_tokens=max_tokens,
                                  progress=progress)

    cache_hits = sum(1 for s in warm_stats.samples if s.source == "cache_hit")
    warm_llm_fallbacks = sum(1 for s in warm_stats.samples if s.source == "llm_warm")
    hit_rate = cache_hits / max(1, len(warm_stats.samples)) * 100

    cold_summary = cold_stats.summary()
    warm_summary = warm_stats.summary()
    mean_reduction = (
        (cold_summary["mean_ms"] - warm_summary["mean_ms"]) / cold_summary["mean_ms"] * 100
        if cold_summary["mean_ms"] > 0 else 0.0
    )
    p95_reduction = (
        (cold_summary["p95_ms"] - warm_summary["p95_ms"]) / cold_summary["p95_ms"] * 100
        if cold_summary["p95_ms"] > 0 else 0.0
    )

    # Warm misses still went to the LLM; savings only count actual hits
    avg_cold_tokens = cold_summary["total_tokens"] / max(1, cold_summary["requests"])
    tokens_saved = int(cache_hits * avg_cold_tokens)

    report = {
        "meta": {
            "timestamp_utc": started.isoformat(),
            "total_requests": cold_count + warm_count,
            "cold_requests": cold_count,
            "warm_requests": warm_count,
            "concurrency": concurrency,
            "max_tokens": max_tokens,
            "providers": providers,
            "cache_scoped": "shared (no org context in benchmark)",
            "wall_time_s": round(time.perf_counter() - wall_start, 1),
            "method": "Real LLM calls; cold=skip_cache=True, warm=normal pipeline "
                      "replaying identical queries. Percentiles are honest "
                      "measurements, not estimates.",
        },
        "cold": cold_summary,
        "warm": warm_summary,
        "cache": {
            "warm_cache_hits": cache_hits,
            "warm_llm_fallbacks": warm_llm_fallbacks,
            "warm_hit_rate_pct": round(hit_rate, 2),
            "estimated_tokens_saved": tokens_saved,
        },
        "improvement": {
            "mean_latency_reduction_pct": round(mean_reduction, 2),
            "p95_latency_reduction_pct": round(p95_reduction, 2),
        },
        "per_category_cold": _per_category(cold_stats.samples),
        "per_category_warm": _per_category(warm_stats.samples),
        "samples_included": False,
    }

    logger.info("latency_benchmark_complete",
                cold_mean=cold_summary["mean_ms"], warm_mean=warm_summary["mean_ms"],
                hit_rate=report["cache"]["warm_hit_rate_pct"])
    return report


def _save_report(report: Dict[str, Any], output: Optional[str]):
    # Re-run quickly just to record wall time (cheap): not needed — set directly
    if output:
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"[latency-benchmark] report saved to {path}")


def main():
    parser = argparse.ArgumentParser(description="AI Gateway latency benchmark")
    parser.add_argument("--requests", type=int, default=1000,
                        help="Total requests (cold + warm). Default 1000.")
    parser.add_argument("--cold-ratio", type=float, default=0.2,
                        help="Fraction of requests run cold (skip_cache). Default 0.2.")
    parser.add_argument("--concurrency", type=int, default=8,
                        help="Concurrent in-flight requests. Default 8.")
    parser.add_argument("--max-tokens", type=int, default=300,
                        help="Max tokens per completion (needs headroom for "
                             "reasoning models like gpt-oss, else content is "
                             "empty and cannot be cached)")
    parser.add_argument("--output", type=str, default="tests/latency_benchmark_results.json")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    report = asyncio.run(run_latency_benchmark(
        total_requests=args.requests,
        cold_ratio=args.cold_ratio,
        concurrency=args.concurrency,
        max_tokens=args.max_tokens,
        progress=not args.quiet,
    ))

    print(json.dumps({
        "cold": report["cold"],
        "warm": report["warm"],
        "cache": report["cache"],
        "improvement": report["improvement"],
    }, indent=2))
    _save_report(report, args.output)


if __name__ == "__main__":
    main()
