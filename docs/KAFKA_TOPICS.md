# Kafka Topic Inventory

All topics are declared as `NewTopic` beans in
`MoneyOps/backend/src/main/java/com/moneyops/config/KafkaConfig.java` and are
created automatically at startup. The local compose broker also has
`KAFKA_AUTO_CREATE_TOPICS_ENABLE=true`, so undeclared topics would be created on
first use; prefer declaring them in `KafkaConfig` instead.

## Domain event topics

| Topic | Partitions | Producer | Consumer group | Events |
| --- | --- | --- | --- | --- |
| `moneyops.invoice.events` | 3 | Outbox publisher (`INVOICE` aggregate) | `invoice-consumer-group`, `notification-group` | `INVOICE_CREATED`, `INVOICE_SENT`, `INVOICE_PAID`, `INVOICE_CANCELLED` |
| `moneyops.payment.events` | 3 | Outbox publisher (`PAYMENT` aggregate) | `payment-consumer-group` | `PAYMENT_RECEIVED` |
| `moneyops.client.events` | 3 | Outbox publisher (`CLIENT` aggregate) | `client-consumer-group`, `notification-group` | `CLIENT_CREATED`, `CLIENT_UPDATED`, `CLIENT_DELETED` |
| `moneyops.transaction.events` | 3 | Outbox publisher (`TRANSACTION` aggregate) | `transaction-consumer-group` | `TRANSACTION_CREATED` |

`notification-group` reads a subset of invoice/client events. Each domain
consumer group is distinct, so a record is delivered once per group.

Retention is not overridden per topic, so every topic inherits the broker
default (`log.retention.hours`, 168 hours / 7 days in the local Confluent
image). Change it in `KafkaConfig` with `TopicBuilder.config("retention.ms", ...)`
if a topic needs a different policy.

## Reserved topics

| Topic | Partitions | Status |
| --- | --- | --- |
| `moneyops.compliance.events` | 3 | Created, no producer or consumer wired yet |
| `moneyops.notification.events` | 3 | Created, notifications currently flow through the Redis queue |

## Dead letter topics

Every retryable topic has a `<topic>.DLT` companion (3 partitions):

- `moneyops.invoice.events.DLT`
- `moneyops.payment.events.DLT`
- `moneyops.client.events.DLT`
- `moneyops.transaction.events.DLT`

Delivery policy (`KafkaConfig#kafkaListenerContainerFactory`):

1. Offset is committed per record only after the listener returns.
2. Failures retry with exponential backoff: 1s, 2s, 4s (3 retries).
3. After retries are exhausted, `DeadLetterPublishingRecoverer` publishes the
   record to `<topic>.DLT`.
4. `IllegalArgumentException` (malformed envelope or missing `orgId`) is
   non-retryable and goes straight to the DLT.

The `KafkaDLTMessageReceived` Prometheus alert fires when DLT offsets advance.

## Wire envelope

The outbox publisher writes a JSON envelope:

```json
{
  "eventId": "uuid (outbox row id, used for consumer dedupe)",
  "aggregateType": "INVOICE",
  "aggregateId": "uuid",
  "eventType": "INVOICE_CREATED",
  "orgId": "uuid",
  "occurredAt": "2026-12-05T10:15:30",
  "payload": { "eventType": "INVOICE_CREATED", "invoiceId": "..." }
}
```

Consumers write `(eventId, consumerGroup)` to the `processed_events` ledger, so
duplicate deliveries are no-ops per group.

## Operations

List topics and lag:

```bash
docker exec moneyops-kafka kafka-topics --bootstrap-server localhost:9092 --list
docker exec moneyops-kafka kafka-consumer-groups --bootstrap-server localhost:9092 --describe --all-groups
```

Inspect a DLT without committing:

```bash
docker exec moneyops-kafka kafka-console-consumer \
  --bootstrap-server localhost:9092 \
  --topic moneyops.invoice.events.DLT \
  --from-beginning --max-messages 10
```

Replay published outbox events after a consumer fix:

```bash
curl -X POST http://localhost:8000/api/admin/events/replay \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"from":"2026-12-05T00:00:00","to":"2026-12-06T00:00:00","dryRun":false}'
```

The replay endpoint is org-scoped (OWNER/ADMIN/SERVICE), caps at 7 days and
1000 events, and writes new outbox rows with new `eventId`s so consumer dedupe
does not skip the replay.
