"""Self-contained HTTP load test for MoneyOps (httpx, no Locust required).

Logs in once, then issues authenticated GETs against the gateway with a fixed
number of concurrent workers for a fixed duration, and reports RPS, p50/p95/p99,
and error rate.

Examples:
    python http_load_test.py --base-url http://localhost:8002 \
        --email e2e@example.com --password '...' --concurrency 10 --duration 15

    # Staging capacity run (100 users, 5 minutes)
    python http_load_test.py --base-url https://staging.example.com \
        --email load@example.com --password '...' --concurrency 100 --duration 300
"""

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

import httpx

DEFAULT_PATHS = [
    "/api/invoices",
    "/api/clients",
    "/api/transactions",
    "/api/invoices/overdue",
]


def pct(values, p):
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round((p / 100) * (len(ordered) - 1))))
    return round(ordered[idx], 2)


def find_token(payload):
    if isinstance(payload, dict):
        for key in ("token", "accessToken", "access_token", "jwt"):
            if isinstance(payload.get(key), str) and payload[key]:
                return payload[key]
        for value in payload.values():
            found = find_token(value)
            if found:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = find_token(value)
            if found:
                return found
    return None


async def run(args):
    base = args.base_url.rstrip("/")
    timeout = httpx.Timeout(args.timeout)
    limits = httpx.Limits(max_connections=args.concurrency * 2,
                          max_keepalive_connections=args.concurrency)
    async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
        resp = await client.post(f"{base}/api/auth/login",
                                 json={"email": args.email, "password": args.password})
        token = find_token(resp.json()) if resp.status_code == 200 else None
        if not token:
            raise SystemExit(f"login failed: HTTP {resp.status_code} {resp.text[:200]}")
        headers = {"Authorization": f"Bearer {token}"}

        # Warm-up: fail early if an endpoint is wrong.
        for path in args.paths:
            r = await client.get(f"{base}{path}", headers=headers)
            if r.status_code >= 500:
                raise SystemExit(f"warm-up failed: {path} -> HTTP {r.status_code}")

        deadline = time.perf_counter() + args.duration
        latencies = []
        statuses = {}
        per_path = {path: {"latencies": [], "statuses": {}} for path in args.paths}
        lock = asyncio.Lock()
        counter = {"i": 0}

        def record(path, elapsed, status):
            latencies.append(elapsed)
            statuses[status] = statuses.get(status, 0) + 1
            bucket = per_path[path]
            bucket["latencies"].append(elapsed)
            bucket["statuses"][status] = bucket["statuses"].get(status, 0) + 1

        async def worker():
            while time.perf_counter() < deadline:
                async with lock:
                    path = args.paths[counter["i"] % len(args.paths)]
                    counter["i"] += 1
                start = time.perf_counter()
                try:
                    r = await client.get(f"{base}{path}", headers=headers)
                    elapsed = (time.perf_counter() - start) * 1000
                    async with lock:
                        record(path, elapsed, r.status_code)
                except Exception:
                    elapsed = (time.perf_counter() - start) * 1000
                    async with lock:
                        record(path, elapsed, "exception")

        start = time.perf_counter()
        await asyncio.gather(*(worker() for _ in range(args.concurrency)))
        wall = time.perf_counter() - start

    total = len(latencies)
    errors = sum(n for code, n in statuses.items()
                 if code == "exception" or (isinstance(code, int) and code >= 400))
    report = {
        "base_url": base,
        "concurrency": args.concurrency,
        "duration_seconds": round(wall, 2),
        "requests": total,
        "rps": round(total / wall, 2) if wall > 0 else 0,
        "error_rate_pct": round(errors / total * 100, 2) if total else 0,
        "latency_ms": {
            "mean": round(statistics.mean(latencies), 2) if latencies else 0,
            "p50": pct(latencies, 50),
            "p95": pct(latencies, 95),
            "p99": pct(latencies, 99),
            "max": round(max(latencies), 2) if latencies else 0,
        },
        "status_counts": {str(k): v for k, v in sorted(statuses.items(), key=lambda x: str(x[0]))},
        "rate_limited_429": statuses.get(429, 0),
        "per_path": [
            {
                "path": path,
                "requests": len(bucket["latencies"]),
                "p50_ms": pct(bucket["latencies"], 50),
                "p95_ms": pct(bucket["latencies"], 95),
                "p99_ms": pct(bucket["latencies"], 99),
                "errors": sum(n for code, n in bucket["statuses"].items()
                              if code == "exception" or (isinstance(code, int) and code >= 400)),
            }
            for path, bucket in per_path.items()
        ],
        "paths": args.paths,
        "environment": args.environment,
    }
    report["targets_met"] = {
        "p95_under_500ms": report["latency_ms"]["p95"] < 500,
        "error_rate_under_1pct": report["error_rate_pct"] < 1.0,
    }

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Wrote {output}")

    if args.strict and not all(report["targets_met"].values()):
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--duration", type=int, default=15)
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--paths", nargs="+", default=DEFAULT_PATHS)
    parser.add_argument("--environment", default="local-dev")
    parser.add_argument("--output", default="tests/performance/load_test_results.json")
    parser.add_argument("--strict", action="store_true")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
