# GAP-016 to GAP-019: Performance Claim Verification

**Date:** 2026-12-06
**Environment:** Local Windows development host, Python 3.10.10, loopback networking
**Raw data:** `reports/gap_016_019_claims.json`
**Harness:** `MoneyOps/ai-gateway/benchmarks/gap_016_019_claims.py`
**Warm-cache data:** `MoneyOps/ai-gateway/benchmarks/tier_results.json` (re-run 2026-12-06)

All numbers below were produced by code that ran in this session. No timing was
copied from an earlier report and no request inside a measured loop is mocked.

---

## GAP-016: gRPC vs REST for GetInvoice

**Claim under test:** gRPC is 11x faster than REST.
**Verdict:** ❌ 11x is not reproducible. Across two runs the measured advantage
was **1.17–1.29x on sequential p50 latency** and **3.59–4.33x on concurrent
throughput**.

### Method

- Same invoice payload (1 line item, 114-byte protobuf / equivalent JSON).
- REST: FastAPI + uvicorn, `GET /api/invoices/{id}`, JSON response.
- gRPC: `grpc.aio` + generated `InvoiceService.GetInvoice`, protobuf response.
- Both servers run in-process on `127.0.0.1`; neither touches PostgreSQL or the
  backend service. This isolates protocol + serialization overhead.
- 20 warm-up calls per protocol, then 1,000 measured calls per protocol,
  sequentially and again at concurrency 50.

### Results

Latest run (raw JSON):

| Mode | Protocol | p50 | p95 | p99 | Throughput |
|---|---|---:|---:|---:|---:|
| Sequential | REST | 3.174 ms | 4.529 ms | 5.487 ms | 299.5 req/s |
| Sequential | gRPC | 2.711 ms | 4.039 ms | 4.529 ms | 362.1 req/s |
| Concurrent (50) | REST | 319.970 ms | 405.890 ms | 426.882 ms | 149.9 req/s |
| Concurrent (50) | gRPC | 84.745 ms | 122.000 ms | 144.403 ms | 537.8 req/s |

Repeat run: sequential p50 REST 3.386 ms vs gRPC 2.632 ms (1.29x); concurrent
throughput REST 133.6 req/s vs gRPC 578.8 req/s (4.33x).

### Corrected claim

> On a local loopback with identical payloads and no database work, gRPC
> reduced p50 latency by 15–23% and improved concurrent throughput 3.6–4.3x
> versus REST. This is a protocol/serialization comparison, not an end-to-end
> API SLA.

---

## GAP-017: Routing Throughput

**Claim under test:** 123,495 routes/second.
**Verdict:** ⚠️ Claim is a pure routing-table upper bound, not chat throughput.
Measured **93,998–98,083 routes/s** across two runs in-process.

### Definition used

A "route" is:

1. `AgentRouter.INTENT_TO_EXECUTOR` dictionary lookup for an `Intent`, and
2. `AgentRouter._build_message(intent, entities)` message construction.

No LLM, network, database, or tool call is included.

### Results

- Iterations: 100,000 over 16 mapped intents = 1,600,000 routes
- Wall time: 16.313–17.022 s
- **93,998–98,083 routes/s**

### Corrected claim

> In-process intent-to-executor routing sustains ~94,000–98,000 routes/s on
> this host. End-to-end chat routing is far lower because it awaits an LLM
> classifier and tool calls; the 123,495 figure must not be described as
> end-to-end throughput.

---

## GAP-018: Workflow Throughput

**Claim under test:** 94,473 workflows/second.
**Verdict:** ❌ Not reproducible. Measured **4,346–4,361 workflows/s** for the
orchestration layer alone across two runs.

### Definition used

A "workflow" is one call to
`MasterOrchestrator.coordinate_agents()` with:

- four stub executors (finance, compliance, collections, growth), and
- a stub LLM that returns a fixed synthesis string.

This measures state creation, executor lookup, `asyncio.gather`, result
collection, and synthesis-prompt assembly. It excludes all real LLM, backend,
and database latency.

### Results

- Workflows: 20,000
- Wall time: 4.586–4.602 s
- **4,346–4,361 workflows/s**

### Corrected claim

> Orchestration fan-out overhead sustains ~4,300 workflows/s on this host with
> stubbed dependencies. Real workflows that call the LLM and backend are
> bounded by those external latencies and are orders of magnitude slower. The
> 94,473 figure should be removed from all end-to-end claims.

---

## GAP-019: 3.62 ms Warm Latency

**Claim under test:** 3.62 ms warm latency.
**Verdict:** ✅ Verified as a real percentile, not a best-case sample.

### Method

`benchmarks/cache_tier_tests.py` re-ran on 2026-12-06. It seeds one query and
performs 50 exact-tier `SemanticCache.get()` lookups. The exact tier is
Redis-backed with an in-memory fallback.

### Results

| Metric | Measured |
|---|---:|
| Samples | 50 |
| Hits | 50 |
| p50 | **2.99 ms** |
| p95 | **5.78 ms** |

### Corrected claim

> 3.62 ms falls between the measured p50 (2.99 ms) and p95 (5.78 ms) of the
> exact cache-hit tier. It is a representative warm-cache latency, not the
> minimum. Semantic (Pinecone) hits are much slower: p50 259.74 ms,
> p95 376.56 ms, 22.5% hit rate at threshold 0.55.

---

## Accuracy benchmarks run alongside these claims

### Intent routing (real Groq classifier)

`python -m tests.eval_intent_routing --delay 0.4`

- **84.8% accuracy (28/33)**
- Measured during heavy Groq 429 rate limiting; several requests fell back to
  the keyword router, so this is a conservative real-world result.
- Per-role: finance_ops 11/11, compliance 6/7, collections 4/5, treds 2/2,
  growth 5/8.

### RAG retrieval (offline, deterministic pipeline)

`python tests/eval_rag_retrieval.py --json ../../reports/rag_retrieval_offline_real.json`

- **Precision@4: 95.6%**
- **Recall@4: 97.8%**
- **MRR: 0.963**
- p50 retrieval 7.85 ms, p95 18.74 ms
- Scope: 45 labeled compliance/tax queries over a 45-document corpus using the
  real chunk→filter→threshold→rank pipeline with a deterministic lexical vector
  store. This is an offline pipeline evaluation, not a Pinecone live run.

---

## Caveats

1. These are **local development-host** measurements, not staging or production.
2. The protocol comparison is loopback and payload-only; it excludes database
   and business logic on both sides.
3. Routing/workflow figures use in-process definitions and are upper bounds for
   the respective code paths.
4. The intent evaluation was rate-limited; a higher-quota rerun may score
   differently.
5. RAG offline mode substitutes a lexical vector store for Pinecone; live
   Pinecone quality has not been re-measured here.
