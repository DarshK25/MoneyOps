-- V11: Backfill missing invoice issue/due dates for migrated rows.
-- Only fills NULL columns; existing values are never overwritten.
-- document_data is JSONB and Jackson may serialise LocalDate either as an ISO
-- string ("2024-01-15") or as a numeric array ([2024,1,15]); both are handled.
-- This migration is idempotent and was NOT executed against production as part
-- of the code change. It will run on the next Flyway migration of an environment.

-- 1) Prefer issueDate stored in document_data.
UPDATE invoices
SET issue_date = COALESCE(
        CASE
            WHEN jsonb_typeof(document_data) = 'object'
                AND jsonb_typeof(document_data -> 'issueDate') = 'string'
                AND (document_data ->> 'issueDate') ~ '^\d{4}-\d{2}-\d{2}'
                THEN (document_data ->> 'issueDate')::date
        END,
        CASE
            WHEN jsonb_typeof(document_data) = 'object'
                AND jsonb_typeof(document_data -> 'issueDate') = 'array'
                AND (document_data -> 'issueDate' ->> 0) ~ '^\d+$'
                THEN make_date(
                    (document_data -> 'issueDate' ->> 0)::int,
                    (document_data -> 'issueDate' ->> 1)::int,
                    COALESCE((document_data -> 'issueDate' ->> 2)::int, 1)
                )
        END
    )
WHERE issue_date IS NULL
  AND document_data IS NOT NULL;

-- 2) Fall back to the creation date when no issue date exists anywhere.
UPDATE invoices
SET issue_date = created_at::date
WHERE issue_date IS NULL
  AND created_at IS NOT NULL;

-- 3) Prefer dueDate stored in document_data (no fabricated fallback).
UPDATE invoices
SET due_date = COALESCE(
        CASE
            WHEN jsonb_typeof(document_data) = 'object'
                AND jsonb_typeof(document_data -> 'dueDate') = 'string'
                AND (document_data ->> 'dueDate') ~ '^\d{4}-\d{2}-\d{2}'
                THEN (document_data ->> 'dueDate')::date
        END,
        CASE
            WHEN jsonb_typeof(document_data) = 'object'
                AND jsonb_typeof(document_data -> 'dueDate') = 'array'
                AND (document_data -> 'dueDate' ->> 0) ~ '^\d+$'
                THEN make_date(
                    (document_data -> 'dueDate' ->> 0)::int,
                    (document_data -> 'dueDate' ->> 1)::int,
                    COALESCE((document_data -> 'dueDate' ->> 2)::int, 1)
                )
        END
    )
WHERE due_date IS NULL
  AND document_data IS NOT NULL;
