# Runbook: Database Connection Failure

Alerts: `DatabaseConnectionPoolExhausted` (p0), `SlowDatabaseQueries` (p2).

## 1. Confirm

```bash
curl -s http://localhost:8000/actuator/health/db
curl -s http://localhost:8000/actuator/metrics/hikaricp.connections.active
curl -s http://localhost:8000/actuator/metrics/hikaricp.connections.max
docker compose logs --since=10m backend | Select-String -Pattern "Hikari|SQLException|Connection"
```

Common causes: a long-running query, a leaked transaction, a network partition
to the managed Postgres, or the pool being smaller than the request spike.

## 2. Contain

- Kill the slow query identified in Postgres (`pg_stat_activity`).
- Reduce load or scale backend replicas if the pool is genuinely under-sized.
- Restart the backend only if connections are stuck; the pool recovers on boot.

```bash
docker compose restart backend
```

Do **not** restart Postgres during a connection storm unless the database itself
is unhealthy.

## 3. Verify

- `hikaricp.connections.active / max` is below 0.8.
- 5xx rate is falling and `HighErrorRate` clears.
- One write (create client) and one read succeed.

## 4. Follow-up

Record the query, its plan, and the requested index. Add an index migration if
the plan shows a sequential scan on a hot table. See `docs/DATABASE_OWNERSHIP.md`
for ownership boundaries.
