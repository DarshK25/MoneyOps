# Runbook: Deployment Rollback

Use when a deploy causes errors, latency, or failed health checks.

## 1. Decide fast

Roll back if any of these is true within 15 minutes of a deploy:

- `ServiceDown` or `HighErrorRate` fired.
- A core flow (login, invoice create, payment record) fails.
- Latency P95 doubles without a known load spike.

## 2. Roll back the image

```bash
docker compose down
docker compose up -d --force-recreate
```

For a registry-based deploy, redeploy the previous known-good image tag/digest.
Do not run destructive database migrations backwards; ship a forward fix instead.
Flyway migrations are forward-only.

## 3. Verify

- `docker compose ps` shows all services healthy.
- `/actuator/health` is `UP` and `/health` is 200.
- Run `MoneyOps/scripts/smoke_test.py` against the target environment.
- Check error rate and latency for 10 minutes.

## 4. Follow-up

Attach the deploy diff, failing trace IDs, and rollback timestamp. Add a
regression test that would have caught the failure before re-deploying.
