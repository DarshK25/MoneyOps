-- V7: Add transactional outbox pattern for reliable event publishing
-- Events are written to outbox atomically with business data,
-- then published to Kafka asynchronously by OutboxPublisherWorker

CREATE TABLE IF NOT EXISTS outbox (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    aggregate_type VARCHAR(255) NOT NULL,
    aggregate_id UUID NOT NULL,
    event_type VARCHAR(255) NOT NULL,
    payload JSONB NOT NULL,
    org_id UUID NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    published_at TIMESTAMP,
    published_to VARCHAR(255),
    retry_count INTEGER DEFAULT 0,
    last_error TEXT,
    CONSTRAINT chk_retry_count CHECK (retry_count >= 0 AND retry_count <= 10)
);

CREATE INDEX IF NOT EXISTS idx_outbox_unpublished ON outbox(created_at) WHERE published_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_outbox_org ON outbox(org_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_outbox_aggregate ON outbox(aggregate_type, aggregate_id, created_at DESC);

COMMENT ON TABLE outbox IS 'Transactional outbox for reliable event publishing - events written atomically with business data, published asynchronously to Kafka';
COMMENT ON COLUMN outbox.aggregate_type IS 'Entity type: INVOICE, PAYMENT, CLIENT, TRANSACTION, etc.';
COMMENT ON COLUMN outbox.aggregate_id IS 'ID of the business entity';
COMMENT ON COLUMN outbox.event_type IS 'Event type: INVOICE_CREATED, INVOICE_PAID, PAYMENT_RECORDED, etc.';
COMMENT ON COLUMN outbox.payload IS 'Full event payload as JSON';
COMMENT ON COLUMN outbox.published_at IS 'Timestamp when successfully published to Kafka (NULL = pending)';
COMMENT ON COLUMN outbox.published_to IS 'Kafka topic name';
COMMENT ON COLUMN outbox.retry_count IS 'Number of publish attempts (max 5 before moving to DLT)';
COMMENT ON COLUMN outbox.last_error IS 'Last error message if publishing failed';
