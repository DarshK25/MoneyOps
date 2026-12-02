-- V8: Application-level idempotency framework
-- Stores the outcome of mutating HTTP requests so that retries with the same
-- Idempotency-Key are replayed instead of executing the financial mutation twice.

CREATE TABLE IF NOT EXISTS idempotency_keys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    idempotency_key VARCHAR(255) NOT NULL,
    org_id VARCHAR(64) NOT NULL DEFAULT '',
    user_id VARCHAR(64) NOT NULL DEFAULT '',
    http_method VARCHAR(10) NOT NULL,
    request_path VARCHAR(512) NOT NULL,
    request_hash VARCHAR(64),
    response_status INTEGER,
    response_body TEXT,
    response_content_type VARCHAR(128),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL,
    completed_at TIMESTAMP,
    CONSTRAINT uq_idempotency_scope UNIQUE (org_id, user_id, http_method, request_path, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_idempotency_expires ON idempotency_keys(expires_at);

COMMENT ON TABLE idempotency_keys IS 'Application-level idempotency records for safe retries of financial mutations';
COMMENT ON COLUMN idempotency_keys.idempotency_key IS 'Client-supplied Idempotency-Key header value';
COMMENT ON COLUMN idempotency_keys.request_hash IS 'SHA-256 of method + path + request body to detect key reuse with a different payload';
COMMENT ON COLUMN idempotency_keys.completed_at IS 'Set when the request finished; NULL means a request is still in progress';
