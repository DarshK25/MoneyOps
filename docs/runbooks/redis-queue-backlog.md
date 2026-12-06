# Runbook: Redis Queue Backlog

Alert: `RedisQueueBacklog` (p2, queue depth > 100 for 10m).

Queues: `email`, `pdf`, `treds`, `notification`, plus each `:dlq`.

## 1. Inspect

```bash
curl -s http://localhost:8000/actuator/prometheus | Select-String -Pattern "redis_queue_size"
docker exec moneyops-redis redis-cli LLEN email
docker exec moneyops-redis redis-cli LLEN email:dlq
```

Compare queue growth against worker throughput. Check worker logs:

```bash
docker compose logs --since=15m backend | Select-String -Pattern "worker|job_failed|DLQ"
```

## 2. Triage

- **Worker down:** restart backend and confirm the worker threads start.
- **Downstream slow:** SMTP, Twilio, or PDF rendering is timing out; circuit
  breakers surface `Email delivery temporarily unavailable`.
- **Poison job:** move it to the DLQ after reading the failure, then requeue a
  corrected payload.

## 3. Drain

Scale backend replicas or restart workers to clear a transient backlog. Do not
delete queue keys directly; jobs are business work.

## 4. Verify

- `redis_queue_size` falling below 10 for each queue.
- DLQ stops growing.
- One email and one PDF job complete successfully.
