# Runbook: Service Down

Alert: `ServiceDown` (p0, `up == 0` for 1m).

## 1. Confirm the scope

```bash
curl -s http://localhost:8000/actuator/health
curl -s http://localhost:8001/health
docker compose ps
```

Check whether one container, the host, or the whole stack is down. Look for
recent deploys, OOM kills, and disk-full events.

```bash
docker compose logs --since=15m --tail=200 backend
docker compose logs --since=15m --tail=200 ai-gateway
docker events --since=15m
```

## 2. Recover

```bash
docker compose up -d backend ai-gateway
docker compose restart prometheus grafana
```

If the container crash-loops, read the first 100 lines of its log and fix the
root cause before restarting again (bad env var, migration failure, port bind).

## 3. Verify

- `/actuator/health` returns `UP` (backend) and `/health` returns 200 (gateway).
- Prometheus target `up == 1`.
- A login and one invoice list request succeed.

## 4. Escalate

If the service is still down after 15 minutes, page the service owner and attach
the container logs, `docker inspect` output, and the failing health payload.
