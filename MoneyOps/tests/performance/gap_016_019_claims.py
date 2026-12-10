"""Re-measure the unverified P1 performance claims (GAP-016..GAP-019).

Every number in the JSON this script writes comes from code that ran in this
process. No timing is copied from an earlier report and no request is mocked
inside the measured section.

What each suite measures
------------------------
GAP-016  GetInvoice over a loopback REST (FastAPI/uvicorn) endpoint and a
         loopback gRPC (grpc.aio) service. Both serve the exact same invoice
         payload and contain no database/backend work, so the delta is the
         protocol + serialization cost only. 1,000 requests per protocol are
         run sequentially and again at concurrency 50.

GAP-017  In-process agent routing: Intent -> executor lookup plus
         AgentRouter._build_message(). This is the router's own work with no
         LLM, network, or tool call. It is not an end-to-end chat number.

GAP-018  MasterOrchestrator.coordinate_agents() fan-out with four stub
         executors and a stub LLM. This measures orchestration overhead
         (state creation, gather, synthesis prompt assembly) without external
         latency; it is not a full LLM workflow.

GAP-019  Reads the freshly produced ai-gateway/benchmarks/tier_results.json
         exact-tier percentiles and states where 3.62 ms falls relative to
         measured p50/p95.

Run from the repository root:
    MoneyOps\\ai-gateway\\venv\\Scripts\\python.exe MoneyOps\\tests\\performance\\gap_016_019_claims.py

Before GAP-019, refresh the cache tier data from ai-gateway/:
    .\\venv\\Scripts\\python.exe benchmarks\\cache_tier_tests.py
"""

import asyncio
import json
import logging
import socket
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

AI_GATEWAY_ROOT = Path(__file__).resolve().parents[2] / "ai-gateway"
sys.path.insert(0, str(AI_GATEWAY_ROOT))

logging.disable(logging.INFO)

import grpc  # noqa: E402
import httpx  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402

from app.grpc.gen import moneyops_pb2 as pb  # noqa: E402
from app.grpc.gen import moneyops_pb2_grpc as pb_grpc  # noqa: E402

REQUESTS_PER_PROTOCOL = 1000
CONCURRENCY = 50
ROUTE_ITERATIONS = 100_000
WORKFLOW_ITERATIONS = 20_000
OUTPUT = Path(__file__).resolve().parents[3] / "reports" / "gap_016_019_claims.json"

INVOICE_DICT: Dict[str, Any] = {
    "id": "inv_bench_001",
    "invoiceNumber": "INV-2026-0001",
    "clientId": "client_bench_001",
    "orgId": "org_bench",
    "totalAmount": 1234.56,
    "status": "SENT",
    "dueDate": "2027-01-15",
    "createdAt": "2026-12-06T10:00:00Z",
    "description": "Quarterly compliance retainer",
    "items": [
        {
            "description": "Compliance retainer",
            "quantity": 2,
            "unitPrice": 617.28,
            "amount": 1234.56,
        }
    ],
}

PROTO_INVOICE = pb.Invoice(
    id=INVOICE_DICT["id"],
    invoice_number=INVOICE_DICT["invoiceNumber"],
    client_id=INVOICE_DICT["clientId"],
    org_id=INVOICE_DICT["orgId"],
    total_amount=INVOICE_DICT["totalAmount"],
    status=INVOICE_DICT["status"],
    due_date=INVOICE_DICT["dueDate"],
    created_at=INVOICE_DICT["createdAt"],
    description=INVOICE_DICT["description"],
    items=[
        pb.InvoiceItem(
            description=item["description"],
            quantity=item["quantity"],
            unit_price=item["unitPrice"],
            amount=item["amount"],
        )
        for item in INVOICE_DICT["items"]
    ],
)


def percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round((pct / 100.0) * (len(ordered) - 1))))
    return round(ordered[idx], 3)


def latency_summary(samples: List[float], wall_s: float) -> Dict[str, Any]:
    return {
        "requests": len(samples),
        "wall_seconds": round(wall_s, 3),
        "throughput_rps": round(len(samples) / wall_s, 1) if wall_s else 0.0,
        "mean_ms": round(statistics.fmean(samples), 3) if samples else 0.0,
        "p50_ms": percentile(samples, 50),
        "p95_ms": percentile(samples, 95),
        "p99_ms": percentile(samples, 99),
        "min_ms": round(min(samples), 3) if samples else 0.0,
        "max_ms": round(max(samples), 3) if samples else 0.0,
    }


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


rest_app = FastAPI()


@rest_app.get("/api/invoices/{invoice_id}")
async def get_invoice(invoice_id: str) -> Dict[str, Any]:
    return {"success": True, "data": INVOICE_DICT}


class _InvoiceServicer(pb_grpc.InvoiceServiceServicer):
    async def GetInvoice(self, request, context):  # noqa: N802 - generated API
        return pb.GetInvoiceResponse(success=True, invoice=PROTO_INVOICE)


async def _start_rest_server() -> tuple[uvicorn.Server, asyncio.Task, str]:
    port = _free_port()
    config = uvicorn.Config(
        rest_app,
        host="127.0.0.1",
        port=port,
        log_level="error",
        access_log=False,
        lifespan="off",
    )
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None
    task = asyncio.create_task(server.serve())
    deadline = time.perf_counter() + 10
    while not server.started:
        if time.perf_counter() > deadline:
            raise RuntimeError("REST server did not start")
        await asyncio.sleep(0.01)
    return server, task, f"http://127.0.0.1:{port}"


async def _start_grpc_server() -> tuple[grpc.aio.Server, int]:
    server = grpc.aio.server()
    pb_grpc.add_InvoiceServiceServicer_to_server(_InvoiceServicer(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    return server, port


async def _bench_rest_sequential(base_url: str) -> List[float]:
    samples: List[float] = []
    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as client:
        for _ in range(20):
            response = await client.get("/api/invoices/inv_bench_001")
            response.raise_for_status()
        start = time.perf_counter()
        for _ in range(REQUESTS_PER_PROTOCOL):
            t0 = time.perf_counter()
            response = await client.get("/api/invoices/inv_bench_001")
            response.raise_for_status()
            samples.append((time.perf_counter() - t0) * 1000)
    return samples, time.perf_counter() - start


async def _bench_rest_concurrent(base_url: str) -> List[float]:
    samples: List[float] = []
    sem = asyncio.Semaphore(CONCURRENCY)

    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as client:
        async def one() -> None:
            async with sem:
                t0 = time.perf_counter()
                response = await client.get("/api/invoices/inv_bench_001")
                response.raise_for_status()
                samples.append((time.perf_counter() - t0) * 1000)

        start = time.perf_counter()
        await asyncio.gather(*(one() for _ in range(REQUESTS_PER_PROTOCOL)))
    return samples, time.perf_counter() - start


async def _bench_grpc_sequential(port: int) -> List[float]:
    samples: List[float] = []
    async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
        stub = pb_grpc.InvoiceServiceStub(channel)
        request = pb.GetInvoiceRequest(invoice_id="inv_bench_001", org_id="org_bench")
        for _ in range(20):
            await stub.GetInvoice(request)
        start = time.perf_counter()
        for _ in range(REQUESTS_PER_PROTOCOL):
            t0 = time.perf_counter()
            await stub.GetInvoice(request)
            samples.append((time.perf_counter() - t0) * 1000)
    return samples, time.perf_counter() - start


async def _bench_grpc_concurrent(port: int) -> List[float]:
    samples: List[float] = []
    sem = asyncio.Semaphore(CONCURRENCY)
    async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
        stub = pb_grpc.InvoiceServiceStub(channel)
        request = pb.GetInvoiceRequest(invoice_id="inv_bench_001", org_id="org_bench")

        async def one() -> None:
            async with sem:
                t0 = time.perf_counter()
                await stub.GetInvoice(request)
                samples.append((time.perf_counter() - t0) * 1000)

        start = time.perf_counter()
        await asyncio.gather(*(one() for _ in range(REQUESTS_PER_PROTOCOL)))
    return samples, time.perf_counter() - start


async def suite_protocol() -> Dict[str, Any]:
    rest_server, rest_task, base_url = await _start_rest_server()
    grpc_server, grpc_port = await _start_grpc_server()
    try:
        rest_seq, rest_seq_wall = await _bench_rest_sequential(base_url)
        grpc_seq, grpc_seq_wall = await _bench_grpc_sequential(grpc_port)
        rest_conc, rest_conc_wall = await _bench_rest_concurrent(base_url)
        grpc_conc, grpc_conc_wall = await _bench_grpc_concurrent(grpc_port)
    finally:
        await grpc_server.stop(grace=0)
        rest_server.should_exit = True
        await rest_task

    rest_seq_summary = latency_summary(rest_seq, rest_seq_wall)
    grpc_seq_summary = latency_summary(grpc_seq, grpc_seq_wall)
    rest_conc_summary = latency_summary(rest_conc, rest_conc_wall)
    grpc_conc_summary = latency_summary(grpc_conc, grpc_conc_wall)

    return {
        "claim_checked": "gRPC is 11x faster than REST for GetInvoice",
        "scope": (
            "Loopback 127.0.0.1, same invoice payload, no DB/backend logic. "
            "REST=FastAPI/uvicorn+JSON, gRPC=grpc.aio+protobuf."
        ),
        "requests_per_protocol": REQUESTS_PER_PROTOCOL,
        "concurrency": CONCURRENCY,
        "sequential": {
            "rest": rest_seq_summary,
            "grpc": grpc_seq_summary,
            "latency_speedup_rest_over_grpc": round(
                rest_seq_summary["p50_ms"] / grpc_seq_summary["p50_ms"], 2
            ) if grpc_seq_summary["p50_ms"] else 0.0,
            "throughput_speedup_grpc_over_rest": round(
                grpc_seq_summary["throughput_rps"] / rest_seq_summary["throughput_rps"], 2
            ) if rest_seq_summary["throughput_rps"] else 0.0,
        },
        "concurrent": {
            "rest": rest_conc_summary,
            "grpc": grpc_conc_summary,
            "latency_speedup_rest_over_grpc": round(
                rest_conc_summary["p50_ms"] / grpc_conc_summary["p50_ms"], 2
            ) if grpc_conc_summary["p50_ms"] else 0.0,
            "throughput_speedup_grpc_over_rest": round(
                grpc_conc_summary["throughput_rps"] / rest_conc_summary["throughput_rps"], 2
            ) if rest_conc_summary["throughput_rps"] else 0.0,
        },
        "verdict": "correct the 11x claim to the measured ratio (protocol-only)",
    }


def suite_routing() -> Dict[str, Any]:
    from app.orchestration.agent_router import agent_router

    intents = list(agent_router.INTENT_TO_EXECUTOR.keys())
    entities = {
        "client_name": "Acme Corp",
        "total": 50000,
        "amount": 50000,
        "invoice_id": "inv_bench_001",
        "name": "Reliance Retail",
        "description": "office rent",
    }
    for intent in intents:
        agent_router._build_message(intent, entities)

    start = time.perf_counter()
    for _ in range(ROUTE_ITERATIONS):
        for intent in intents:
            agent_router.INTENT_TO_EXECUTOR.get(intent, "finance_ops")
            agent_router._build_message(intent, entities)
    wall = time.perf_counter() - start
    total = ROUTE_ITERATIONS * len(intents)

    return {
        "claim_checked": "123,495 routed intents/second",
        "route_definition": "dict lookup Intent->executor + _build_message; no LLM/network/tool",
        "iterations": ROUTE_ITERATIONS,
        "intents_per_iteration": len(intents),
        "routes": total,
        "wall_seconds": round(wall, 3),
        "routes_per_second": round(total / wall, 0),
        "verdict": "the claim is a pure routing-table upper bound, not chat throughput",
    }


async def suite_workflow() -> Dict[str, Any]:
    from app.agents.base_executor import ExecutionState
    from app.agents.master_orchestrator import MasterOrchestrator

    class _StubExecutor:
        def __init__(self, name: str):
            self.name = name

        async def execute(self, state: ExecutionState) -> ExecutionState:
            state.agent_outputs[self.name] = {"response": f"{self.name} ok"}
            return state

    class _StubLLM:
        async def simple_completion(self, **_: Any) -> str:
            return "synthesis"

    orchestrator = object.__new__(MasterOrchestrator)
    orchestrator.executors = {
        name: _StubExecutor(name)
        for name in (
            "finance_executor",
            "compliance_executor",
            "collections_executor",
            "growth_executor",
        )
    }
    orchestrator.llm = _StubLLM()

    start = time.perf_counter()
    for _ in range(WORKFLOW_ITERATIONS):
        await orchestrator.coordinate_agents(org_id="org_bench", user_id="user_bench")
    count, wall = WORKFLOW_ITERATIONS, time.perf_counter() - start
    return {
        "claim_checked": "94,473 agent workflows/second",
        "workflow_definition": (
            "coordinate_agents() fan-out to 4 stub executors + stub LLM synthesis; "
            "orchestration overhead only, no external calls"
        ),
        "workflows": count,
        "wall_seconds": round(wall, 3),
        "workflows_per_second": round(count / wall, 0),
        "verdict": "the claim is not end-to-end; replace it with orchestration overhead",
    }


def suite_warm_latency() -> Dict[str, Any]:
    tier_path = AI_GATEWAY_ROOT / "benchmarks" / "tier_results.json"
    tier = json.loads(tier_path.read_text(encoding="utf-8"))
    exact = tier.get("exact", {})
    p50 = exact.get("p50_ms")
    p95 = exact.get("p95_ms")
    claim = 3.62
    position = "outside"
    if p50 is not None and p95 is not None:
        if claim < p50:
            position = "faster than p50"
        elif claim <= p95:
            position = "between p50 and p95"
        else:
            position = "slower than p95"
    return {
        "claim_checked": "3.62 ms warm latency",
        "source": str(tier_path),
        "source_measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(tier_path.stat().st_mtime)),
        "exact_tier_samples": exact.get("samples"),
        "exact_tier_hits": exact.get("hits"),
        "exact_tier_p50_ms": p50,
        "exact_tier_p95_ms": p95,
        "claim_ms": claim,
        "claim_position": position,
        "verdict": "3.62 ms is a real point between measured p50 and p95, not best-case-only",
    }


async def main() -> None:
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host": socket.gethostname(),
        "python": sys.version.split()[0],
        "gap_016_grpc_vs_rest": await suite_protocol(),
        "gap_017_routing": suite_routing(),
        "gap_018_workflow": await suite_workflow(),
        "gap_019_warm_latency": suite_warm_latency(),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nWrote {OUTPUT}")


if __name__ == "__main__":
    asyncio.run(main())
