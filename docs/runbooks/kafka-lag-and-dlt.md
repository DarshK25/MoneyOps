# Runbook: Kafka Consumer Lag and DLT

Alerts: `KafkaConsumerLag` (p0, lag > 100), `KafkaDLTMessageReceived` (p1),
`OutboxPublishingLag` (p0), `OutboxUnpublishedEventsAccumulating` (p1).

## 1. Inspect

```bash
docker exec moneyops-kafka kafka-consumer-groups --bootstrap-server localhost:9092 --describe --all-groups
docker exec moneyops-kafka kafka-topics --bootstrap-server localhost:9092 --list
```

Check whether lag is growing on one partition (poison message) or all partitions
(consumer down / slow downstream).

```bash
docker compose logs --since=15m backend | Select-String -Pattern "event_failed|event_duplicate|DLT"
```

## 2. DLT handling

```bash
docker exec moneyops-kafka kafka-console-consumer \
  --bootstrap-server localhost:9092 \
  --topic moneyops.invoice.events.DLT --from-beginning --max-messages 10
```

Identify the consumer error, fix and deploy, then replay published outbox events
for the affected window:

```bash
curl -X POST http://localhost:8000/api/admin/events/replay \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"from":"2026-12-05T00:00:00","to":"2026-12-05T12:00:00","dryRun":false}'
```

Run with `"dryRun": true` first. Replay is capped at 7 days / 1000 events and
writes new event IDs so consumer dedupe does not skip the replay.

## 3. Outbox stuck

If `outbox_unpublished_count` is high, check publisher logs and broker
reachability. Events that reach the retry limit stay unpublished until a
manual replay; see `docs/KAFKA_TOPICS.md`.

## 4. Verify

- Lag stops growing and drains below 100.
- No new DLT offsets for 10 minutes.
- Duplicate side effects are absent (consumers are idempotent per group).
