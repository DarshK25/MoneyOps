# Database Ownership

**Decision date:** 2026-12-03
**Decision:** Keep PostgreSQL as the system of record for the financial core and
identity. Keep MongoDB for flexible, append-only, document, and agent data. Do not
claim a "complete" single-database migration.

This document is the canonical boundary. Any README or architecture statement that
conflicts with it should be updated.

## Ownership matrix

| Data | System of record | Storage | Notes |
|---|---|---|---|
| Users | PostgreSQL | `users` (JPA) | Mongo `users` remains as a legacy read/cleanup mirror |
| Organizations | PostgreSQL | `organizations` (JPA) | Mongo `business_organizations` is a legacy mirror used by compliance/deletion |
| Clients | PostgreSQL | `clients` (JPA) | `ClientRepository` (Mongo) is unused |
| Invoices + items | PostgreSQL | `invoices` (JPA, JSONB `document_data`) | Mongo `@Document` annotation on `Invoice` is for JSON serialization only |
| Transactions / payments | PostgreSQL | `transactions` (JPA) | |
| Budgets | PostgreSQL | `budgets` (JPA) | |
| Recurring invoices | PostgreSQL | `recurring_invoices` (JPA) | |
| Outbox / idempotency / processed events | PostgreSQL | `outbox`, `idempotency_keys`, `processed_events` | Reliability primitives |
| Audit log (backend) | MongoDB | `audit_logs` | Append-only, never auto-deleted |
| Agent audit trail | MongoDB | `agent_audit_trail` (AI Gateway) | Append-only |
| Agent memory | MongoDB | `compliance-rules`, `client-patterns`, `invoice-history`, `conversation-memory` | Operational/agent data, TTL where applicable |
| Orchestrator activity | MongoDB | `orchestrator_activities` | Append-only activity feed |
| Voice conversations | MongoDB | `voice_conversations` | Conversation transcript/history |
| Organization memory | MongoDB | `org_memory` | Agent/business memory |
| Uploaded documents | MongoDB | `documents` | File metadata + extracted text |
| Regulatory profiles | MongoDB | `regulatory_profiles` | Flexible compliance payload; migration backlog |
| User settings | MongoDB | `user_settings` | Flexible per-user config; migration backlog |
| Invites / team invites | MongoDB | `invites`, `team_invites` | `team_invites` has no active callers; migration backlog |

## Why this boundary

- Financial writes need transactions, constraints, and one authoritative row. That
  is PostgreSQL.
- Audit, transcripts, document payloads, and agent memory are append-heavy and
  schema-flexible. MongoDB handles them without forcing migrations for every shape
  change.
- The `*DocumentStore` classes in `com.moneyops.jpa.persistence` keep the public
  `Invoice`/`Client`/etc. POJOs stable while persisting to PostgreSQL JSONB.

## Known remaining migration work

These collections are still MongoDB-only or dual-written and are not part of the
"financial core" claim:

1. `regulatory_profiles`
2. `user_settings`
3. `invites` / `team_invites`
4. Mongo `users` and `business_organizations` legacy mirrors (read/cleanup paths)

Moving them is future work. Until then, backups and disaster recovery must cover
**both** databases.

## Claim guidance

Use:

> "Financial core (users, organizations, clients, invoices, transactions, budgets,
> recurring invoices) is persisted in PostgreSQL. MongoDB is used for audit,
> documents, orchestrator/voice activity, and agent memory."

Do not use:

- "Complete migration from MongoDB to PostgreSQL"
- "MongoDB is the primary database" (financial core is PostgreSQL)
- "PostgreSQL is only for reporting" (it is the system of record)
