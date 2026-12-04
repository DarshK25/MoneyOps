-- Overdue-invoice lookup filters on org_id, deleted_at, due_date and status.
-- Without this, the query degrades to a scan as invoice volume grows.
CREATE INDEX IF NOT EXISTS idx_invoices_org_due_active
    ON invoices (org_id, due_date)
    WHERE deleted_at IS NULL;
