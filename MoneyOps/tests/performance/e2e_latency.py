"""Measure AI assistant end-to-end latency through the API gateway.

This covers gateway -> AI gateway -> orchestrator -> executors -> backend for a
read-only query. It does not measure STT/TTS because the LiveKit audio path is
not available in this environment.

    python e2e_latency.py --base-url http://localhost:8002 --requests 5
"""

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx


def pct(values, p):
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round((p / 100) * (len(ordered) - 1))))
    return round(ordered[idx], 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8002")
    parser.add_argument("--email", default="e2e_661579387@example.com")
    parser.add_argument("--password", default="Passw0rd!123")
    parser.add_argument("--requests", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--message", default="What is my outstanding balance?")
    parser.add_argument("--timeout", type=float, default=40.0)
    parser.add_argument("--output", default="tests/performance/e2e_latency_results.json")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    with httpx.Client(timeout=args.timeout) as client:
        login = client.post(f"{base}/api/auth/login",
                            json={"email": args.email, "password": args.password})
        login.raise_for_status()
        data = login.json()["data"]
        headers = {"Authorization": f"Bearer {data['token']}"}
        payload = {
            "message": args.message,
            "session_id": f"latency-{uuid4().hex[:8]}",
            "org_id": data["orgId"],
            "user_id": data["userId"],
        }

        samples = []
        for i in range(args.warmup + args.requests):
            start = time.perf_counter()
            response = client.post(f"{base}/api/v1/agent/chat", headers=headers, json=payload)
            elapsed = (time.perf_counter() - start) * 1000
            body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
            record = {
                "status": response.status_code,
                "latency_ms": round(elapsed, 2),
                "success": body.get("success"),
                "agent_type": body.get("agent_type"),
                "error": (body.get("errors") or [None])[0],
            }
            if i >= args.warmup:
                samples.append(record)
            print(record)

    latencies = [s["latency_ms"] for s in samples]
    errors = sum(1 for s in samples if s["status"] >= 400 or s["success"] is False)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": base,
        "endpoint": "/api/v1/agent/chat",
        "message": args.message,
        "measured_requests": len(samples),
        "warmup_requests": args.warmup,
        "latency_ms": {
            "p50": pct(latencies, 50),
            "p95": pct(latencies, 95),
            "p99": pct(latencies, 99),
            "max": round(max(latencies), 2) if latencies else 0,
        },
        "error_count": errors,
        "under_8s_pct": round(sum(1 for x in latencies if x < 8000) / len(latencies) * 100, 2) if latencies else 0,
        "samples": samples,
        "scope": "gateway -> AI gateway -> orchestrator/executors -> backend; STT/TTS excluded",
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("latency_ms", "error_count", "under_8s_pct")}, indent=2))
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
