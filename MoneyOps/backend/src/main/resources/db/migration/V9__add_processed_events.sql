-- Idempotency ledger for Kafka domain-event consumers.
-- One row per (event, consumer group) guarantees at-most-once side effects
-- even though Kafka delivers at-least-once.
CREATE TABLE IF NOT EXISTS processed_events (
    id             UUID PRIMARY KEY,
    event_id       VARCHAR(128) NOT NULL,
    consumer_group VARCHAR(120) NOT NULL,
    processed_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_processed_event_group UNIQUE (event_id, consumer_group)
);

CREATE INDEX IF NOT EXISTS idx_processed_events_at ON processed_events (processed_at);
