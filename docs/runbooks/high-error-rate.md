# Runbook: High Error Rate

Alert: `HighErrorRate` (p0, 5xx ratio > 5% for 5m).

## 1. Scope it

```bash
curl -s http://localhost:8000/actuator/prometheus | Select-String -Pattern "http_server_requests_seconds_count"
curl -s http://localhost:8000/actuator/metrics/http.server.requests
```

Use Grafana (`service`, `uri`, `status`) to find the dominant failing route. Use
Jaeger traces with the same time window to find the failing span.

## 2. Triage by class

- **4xx spike:** auth/validation regression, not an outage; check recent deploys.
- **5xx on one route:** read the stack trace and correlated trace ID.
- **5xx on all routes:** dependency failure (DB, Kafka, Redis, provider). Follow
  the matching runbook.
- **Timeouts:** check pool saturation and P95 latency.

```bash
docker compose logs --since=15m backend | Select-String -Pattern "ERROR|Exception|timeout"
```

## 3. Mitigate

- Roll back if the rate rose immediately after a deploy (see
  `deployment-rollback.md`).
- Shed load or disable the failing feature flag.
- Restart only the unhealthy service, not the whole stack.

## 4. Verify and record

- 5xx ratio below 1% for 10 minutes.
- Smoke: login, list invoices, create a client.
- Record timeline, route, root cause, and the fix in the incident notes.
