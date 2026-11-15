# Bug: "Dual persistence" was actually split-brain

**Severity:** SEV-1 (data integrity) · **Status:** FIXED (2026-11-13) · **Found:** 2026-09-24

## Symptom
The compliance dashboard showed empty data even though invoices existed. Bulk-created invoices didn't appear in the normal invoice list.

## How I found it
Followed the write path vs the read path per module instead of trusting the "dual persistence" claim in the README.

## Root cause
The README claimed data was persisted to both Postgres and MongoDB for redundancy. In reality:
- **Postgres** takes core writes — invoices, clients, transactions (`InvoiceDocumentStore` is Postgres-only).
- **MongoDB** is still read/written by the **Compliance, Recurring, Payments, and Bulk** modules — an abandoned store.

There is **no sync** between them (no CDC, no outbox). So compliance queried an empty Mongo while the real data sat in Postgres, and bulk invoices written to Mongo were invisible to the Postgres-backed list.

## Blast radius
Whole modules silently operating on the wrong (empty/stale) datastore. No error thrown — just wrong answers, which is worse.

## Fix (done — 2026-11-13)
**Postgres is now the single system of record** for invoices, clients, transactions, budgets, and recurring invoices.

- New Flyway migration `V6__migrate_straggler_tables.sql` adds `recurring_invoices` and `budgets` tables.
- New JPA layer: `RecurringInvoiceDocumentStore` / `BudgetDocumentStore` (JSONB `document_data` + indexed columns, same pattern as the other stores).
- All Mongo reads **and** writes repointed to the Postgres DocumentStores: Compliance, Compliance PDF, Invoice PDF, Payments, Cashflow, Overview Reports, Expenses, Bulk Upload, Recurring Invoices, Budgets.
- Deleted the dead Mongo repositories (`InvoiceRepository*`, `TransactionRepository*`, `RecurringInvoiceRepository`, `BudgetRepository`).
- `OrganizationDeletionService` now purges Postgres rows too (logs counts for both stores during the transition).
- `scripts/reconcile_stores.py` still works as a one-off cutover verifier; expect "only in Postgres" for any rows written after the fix.

## Deliberately still Mongo-owned (consistent read+write, not split-brain)
`BusinessOrganization`/`RegulatoryProfile`, `audit_logs`, `org_memory`, `voice_conversations`, `documents`, `invites` — each is both written and read in Mongo by the same module, so there is no cross-store drift. Moving them is optional cleanup, not a correctness fix.

## Tradeoff
Consolidating to one store removes the (imagined) redundancy. But "dual persistence" with no sync was never redundancy — it was two half-truths. Real redundancy would need CDC/outbox syncing the two, which is far more machinery than this app needs. A single well-backed-up Postgres is the honest, simpler choice.

## Interview lesson
A system of record must be **singular** unless you have real change-data-capture keeping copies in sync. "We write to two databases" is a red flag, not a feature, when nothing reconciles them. This is my go-to answer for "tell me about a data-consistency bug."
