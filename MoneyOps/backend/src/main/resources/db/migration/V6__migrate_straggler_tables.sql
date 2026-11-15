-- V6: Migrate remaining business collections off MongoDB (split-brain fix)
-- Recurring invoices and budgets become PostgreSQL-owned, same pattern as
-- invoices/clients/transactions: queryable columns + JSONB document_data.

-- Recurring invoices (was Mongo collection "recurring_invoices")
CREATE TABLE IF NOT EXISTS recurring_invoices (
    id UUID PRIMARY KEY,
    org_id UUID NOT NULL,
    client_id UUID,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    frequency VARCHAR(20),
    recurring_interval INTEGER DEFAULT 1,
    start_date DATE,
    end_date DATE,
    last_generated DATE,
    currency VARCHAR(10) DEFAULT 'INR',
    payment_terms INTEGER DEFAULT 30,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    deleted_at TIMESTAMP,
    document_data JSONB DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_recurring_invoices_org_id ON recurring_invoices(org_id);
CREATE INDEX IF NOT EXISTS idx_recurring_invoices_org_active ON recurring_invoices(org_id, is_active) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_recurring_invoices_due ON recurring_invoices(is_active, last_generated) WHERE deleted_at IS NULL;

-- Budgets (was Mongo collection "budgets")
CREATE TABLE IF NOT EXISTS budgets (
    id UUID PRIMARY KEY,
    org_id UUID NOT NULL,
    name VARCHAR(255) NOT NULL,
    period VARCHAR(20),
    start_date DATE,
    end_date DATE,
    created_by VARCHAR(255),
    updated_by VARCHAR(255),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    deleted_at TIMESTAMP,
    document_data JSONB DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_budgets_org_id ON budgets(org_id);
CREATE INDEX IF NOT EXISTS idx_budgets_org_active ON budgets(org_id, deleted_at);
CREATE INDEX IF NOT EXISTS idx_budgets_org_created ON budgets(org_id, created_at DESC);

COMMENT ON TABLE recurring_invoices IS 'Recurring invoice schedules migrated from MongoDB recurring_invoices collection';
COMMENT ON TABLE budgets IS 'Budget definitions migrated from MongoDB budgets collection; categories live in document_data JSONB';
COMMENT ON COLUMN recurring_invoices.document_data IS 'Full recurring invoice document JSON — sole source for line items and client snapshot fields';
COMMENT ON COLUMN budgets.document_data IS 'Full budget document JSON — sole source for category limits';
