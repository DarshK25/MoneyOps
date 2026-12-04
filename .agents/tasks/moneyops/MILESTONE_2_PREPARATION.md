# MoneyOps Milestone 2 Preparation
## Functional Product Validation

**Status:** PENDING (Awaiting Milestone 1 Completion)
**Prerequisites:** All Milestone 1 P0 gaps must be closed before starting

---

## Milestone 2 Objectives

**Primary Goal:** Validate that MoneyOps works end-to-end as a complete, functional product

**Scope:**
1. Test all major user journeys from frontend to database
2. Validate AI orchestration, RAG, and voice workflows
3. Measure actual end-to-end latency and performance
4. Verify cross-service integration and error handling
5. Validate tenant isolation and security under realistic conditions
6. Create repeatable demonstration scenarios

**Success Criteria:**
- All critical user journeys work end-to-end without manual intervention
- Performance meets claimed benchmarks or discrepancies are documented
- AI agents can execute real business operations
- Voice pipeline processes commands within acceptable latency
- Multi-tenant isolation verified under concurrent load
- Errors are handled gracefully with proper user feedback

---

## Milestone 1 Prerequisites (Must Be Complete)

Before starting Milestone 2, verify these P0 gaps are closed:

### Core Reliability
- [x] GAP-001: Transactional Outbox Pattern (In Review - blocker being fixed)
- [ ] GAP-002: Application-Level Idempotency Framework
- [ ] GAP-003: Missing Kafka Consumers (determine genuine need, implement with retry/DLQ)
- [ ] GAP-004: Integration Tests Infrastructure (prerequisite for Milestone 2 tests)
- [ ] GAP-005: Distributed Tracing (required for debugging E2E issues)

### Security & Access Control
- [ ] GAP-006: JWT Authentication Revalidation
- [ ] GAP-007: gRPC Service Authentication Verification
- [ ] GAP-008: Organization Isolation Hardening
- [ ] GAP-009: RBAC/Permissions (if business requires)

### Operational Readiness
- [ ] GAP-010: Health/Readiness Checks (all services)
- [ ] GAP-011: Structured Logging with Correlation IDs
- [ ] GAP-012: Security Monitoring and Alerting
- [ ] GAP-013: Database Backup/Restore Procedures
- [ ] GAP-014: CI Test Validation
- [ ] GAP-015: Deployment and Rollback Process

**Milestone 1 Completion Gate:** Exit report created with evidence that all P0 gaps are closed

---

## Milestone 2 Planned Activities

### Phase 1: Integration Test Suite (Week 3)

**Goal:** Create comprehensive integration tests for cross-service flows

#### Backend Integration Tests (REST → DB)
1. **Invoice Lifecycle:**
   - Create invoice via REST API
   - Verify stored in PostgreSQL with correct org_id
   - Retrieve invoice via REST API
   - Update invoice status (Draft → Sent → Paid)
   - Verify outbox events created
   - Delete invoice (soft delete)

2. **Client Management:**
   - Create client with full profile
   - Link client to organization
   - Create invoice for client
   - Verify client-invoice relationship
   - Update client information
   - Verify invoice reflects client changes

3. **Payment Recording:**
   - Create invoice
   - Record payment (partial)
   - Verify invoice status update (Partially Paid)
   - Record remaining payment
   - Verify invoice status update (Paid)
   - Verify transaction records created

4. **Transaction Management:**
   - Create income transaction
   - Create expense transaction
   - Verify budget impact
   - Categorize transactions
   - Generate financial summary

#### AI Gateway Integration Tests (gRPC → Backend)
1. **Finance Executor:**
   - Request: "Create invoice for Acme Corp for $5000"
   - Verify: gRPC call to InvoiceService
   - Verify: Invoice created in PostgreSQL
   - Verify: Outbox event created
   - Verify: Response includes invoice ID

2. **Compliance Executor:**
   - Request: "Calculate GST for this quarter"
   - Verify: gRPC call to FinanceService
   - Verify: GST calculation correct
   - Verify: Compliance report generated

3. **Collections Executor:**
   - Request: "List overdue invoices"
   - Verify: gRPC call to InvoiceService
   - Verify: Filters by status and due_date
   - Verify: Org-scoped results only

4. **Growth Executor:**
   - Request: "Forecast revenue for next quarter"
   - Verify: gRPC call to FinanceService
   - Verify: ML model invocation (or fallback logic)
   - Verify: Forecast data returned

#### Voice Pipeline Integration Tests
1. **End-to-End Speech-to-Action:**
   - Input: Audio file "Create an invoice for Acme Corp for $5000"
   - Verify: STT transcription correct
   - Verify: Intent classification → Finance executor
   - Verify: Entity extraction (client: Acme Corp, amount: $5000)
   - Verify: gRPC call to backend
   - Verify: Invoice created in database
   - Verify: TTS response generated
   - Measure: Total latency (target: <8 seconds)

2. **Voice Error Handling:**
   - Input: Ambiguous command "Create invoice"
   - Verify: Clarification prompt generated
   - Verify: No database mutation occurred

3. **Voice Interruption:**
   - Input: User interrupts mid-sentence
   - Verify: VAD detects interruption
   - Verify: Pipeline resets gracefully
   - Verify: No partial mutations

#### Kafka Integration Tests
1. **Producer → Consumer Flow:**
   - Create invoice via REST API
   - Verify: InvoiceCreatedEvent in outbox table
   - Verify: OutboxPublisherWorker publishes to Kafka
   - Verify: InvoiceConsumer receives event
   - Verify: Consumer actions executed (email sent, reminder scheduled)
   - Measure: End-to-end latency (target: <10 seconds)

2. **Consumer Retry Logic:**
   - Publish event to Kafka
   - Simulate consumer failure (e.g., email service down)
   - Verify: Event retried 3 times with backoff
   - Verify: Event forwarded to DLT after max retries
   - Verify: Original event not reprocessed

3. **Kafka Unavailability:**
   - Create invoice while Kafka is down
   - Verify: Event stored in outbox
   - Verify: No error returned to user
   - Restore Kafka
   - Verify: OutboxPublisherWorker publishes accumulated events
   - Verify: Consumers process all events

#### Redis Queue Integration Tests
1. **Email Worker:**
   - Trigger email job (e.g., invoice sent notification)
   - Verify: Job enqueued in Redis
   - Verify: Email worker picks up job
   - Verify: Email sent (or logged in test mode)
   - Verify: Job marked complete

2. **Worker Restart:**
   - Enqueue 100 jobs
   - Process 50 jobs
   - Kill worker
   - Restart worker
   - Verify: Remaining 50 jobs processed
   - Verify: No duplicate processing

**Deliverables:**
- Integration test suite (20+ tests)
- CI configuration to run integration tests
- Test environment setup documentation
- Integration test results report

---

### Phase 2: End-to-End Test Suite (Week 4)

**Goal:** Validate complete user journeys across all services

#### User Journey 1: Invoice Creation and Payment
1. Frontend: User logs in
2. Frontend: User creates client "Acme Corp"
3. Frontend: User creates invoice for Acme Corp, $5000, due in 30 days
4. Backend: Invoice saved to PostgreSQL
5. Backend: InvoiceCreatedEvent in outbox
6. Kafka: Event published
7. InvoiceConsumer: Reminder scheduled
8. Frontend: User views invoice (status: Draft)
9. Frontend: User marks invoice as Sent
10. Email Worker: Invoice PDF emailed to client
11. Frontend: User records payment $5000
12. Backend: Invoice status → Paid
13. Backend: Transaction record created
14. Kafka: PaymentRecordedEvent published
15. PaymentConsumer: Receipt emailed to client
16. Frontend: User views dashboard (revenue updated)

**Verification Points:**
- All database writes succeed
- All events published and consumed
- All emails sent (or queued)
- UI reflects correct state at each step
- Measure: Total time for complete journey

#### User Journey 2: Voice-Driven Invoice Creation
1. User: Opens voice interface
2. User: Says "Create an invoice for Acme Corp for $5000 due in 30 days"
3. Voice Service: STT → "Create an invoice for Acme Corp for $5000 due in 30 days"
4. AI Gateway: Intent classification → FinanceExecutor
5. AI Gateway: Entity extraction → {client: Acme Corp, amount: 5000, due_days: 30}
6. AI Gateway: gRPC call → Backend.InvoiceService.createInvoice()
7. Backend: Invoice created in PostgreSQL
8. Backend: InvoiceCreatedEvent in outbox
9. AI Gateway: Response → "Invoice created for Acme Corp for $5000, due on [date]"
10. Voice Service: TTS → Audio response
11. User: Hears confirmation

**Verification Points:**
- Voice pipeline completes successfully
- Invoice created with correct data
- Event published
- User receives audio confirmation
- Measure: Total latency (target: <8 seconds)

#### User Journey 3: Multi-Tenant Isolation
1. User A (org_123): Logs in
2. User A: Creates invoice for Client X
3. User B (org_456): Logs in (different org)
4. User B: Attempts to access User A's invoice via API
5. Backend: Returns 403 Forbidden
6. User B: Creates invoice for Client Y
7. User A: Lists invoices
8. Backend: Returns only org_123 invoices (User A's invoices)
9. User B: Lists invoices
10. Backend: Returns only org_456 invoices (User B's invoices)

**Verification Points:**
- Cross-tenant access blocked at API level
- Database queries filter by org_id
- Cache keys are org-scoped
- RAG retrieval is org-scoped
- Semantic cache is org-scoped
- Kafka events include org_id

#### User Journey 4: AI Agent Complex Workflow
1. User: "What's my revenue this quarter and forecast for next quarter?"
2. AI Gateway: MasterOrchestrator receives request
3. MasterOrchestrator: Delegates to FinanceExecutor (current revenue)
4. FinanceExecutor: gRPC call → Backend.FinanceService.getQuarterlyRevenue()
5. Backend: Aggregates transactions for current quarter
6. Backend: Returns $50,000
7. MasterOrchestrator: Delegates to GrowthExecutor (forecast)
8. GrowthExecutor: gRPC call → Backend.FinanceService.forecastRevenue()
9. Backend: ML model predicts $55,000 (10% growth)
10. MasterOrchestrator: Synthesizes response
11. Response: "Your revenue this quarter is $50,000. Based on trends, next quarter is forecast at $55,000."

**Verification Points:**
- MasterOrchestrator coordinates multiple executors
- Each executor calls correct backend service
- Backend performs correct calculations/predictions
- Response is coherent and accurate
- Measure: Total latency

#### User Journey 5: Error Recovery
1. User: Creates invoice via API
2. Backend: Invoice saved to PostgreSQL
3. Backend: Writes to outbox (SUCCESS)
4. OutboxPublisherWorker: Attempts to publish to Kafka (Kafka DOWN)
5. OutboxPublisherWorker: Logs error, event remains unpublished
6. User: Receives success response (invoice created)
7. Admin: Restarts Kafka
8. OutboxPublisherWorker: Picks up unpublished event (next poll)
9. OutboxPublisherWorker: Publishes to Kafka (SUCCESS)
10. InvoiceConsumer: Receives event
11. InvoiceConsumer: Sends email notification

**Verification Points:**
- User not impacted by Kafka downtime
- Event eventually delivered (at-least-once guarantee)
- No events lost
- System self-heals without manual intervention
- Measure: Recovery time after Kafka restart

**Deliverables:**
- E2E test suite (10+ user journeys)
- Automated E2E test runner (Selenium/Playwright for frontend, API scripts for backend)
- E2E test results report with latency measurements
- Failure scenario documentation

---

### Phase 3: AI & Voice Validation (Week 5)

**Goal:** Validate AI orchestration quality, RAG accuracy, voice pipeline correctness

#### AI Orchestration Tests
1. **Intent Classification Accuracy:**
   - Test set: 100 user queries across 5 domains (Finance, Compliance, Collections, Growth, TReDS)
   - For each query:
     - Run intent classifier
     - Verify correct executor selected
     - Calculate accuracy: (correct classifications / total) × 100%
   - Target: >90% accuracy

2. **Entity Extraction Accuracy:**
   - Test set: 50 queries with entities (client names, amounts, dates, categories)
   - For each query:
     - Run entity extractor
     - Verify all entities extracted correctly
     - Calculate precision and recall
   - Target: Precision >85%, Recall >80%

3. **Tool Authorization:**
   - Test: User without permissions attempts to create invoice via AI
   - Verify: AI executor checks permissions before calling backend
   - Verify: 403 Forbidden returned
   - Verify: No database mutation occurred

4. **LLM Failover:**
   - Test: Primary LLM (Groq) rate-limited
   - Verify: AI Gateway falls back to secondary (OpenAI/Anthropic)
   - Verify: Response quality maintained
   - Measure: Failover latency

5. **Agent Error Handling:**
   - Test: Backend service unavailable (gRPC timeout)
   - Verify: AI executor returns user-friendly error
   - Verify: Error logged with correlation ID
   - Verify: No unhandled exceptions

#### RAG Quality Tests
1. **Retrieval Accuracy:**
   - Create test set: 100 queries with labeled ground-truth documents
   - For each query:
     - Run RAG retrieval (top-4 chunks)
     - Calculate Precision@4, Recall@4, MRR
   - Target metrics (from Resume Claim Audit):
     - Precision@4: 0.80
     - Recall@4: 0.90
     - MRR: 0.85
   - If metrics not met: analyze failures, improve retrieval

2. **Document Loader Tests:**
   - For each loader (PlainText, Markdown, PDF, HTML, JSON):
     - Upload test document
     - Verify loader correctly extracts text
     - Verify chunking applied correctly
     - Verify embeddings generated
     - Verify stored in Pinecone with org_id metadata

3. **Chunking Strategy Tests:**
   - For each chunker (FixedToken, Sentence, RecursiveCharacter, MarkdownSection):
     - Test with sample documents
     - Verify chunks are reasonable size (800 chars/tokens)
     - Verify chunks maintain semantic coherence
     - Verify chunk overlap (if applicable)

4. **Tenant Isolation in RAG:**
   - User A (org_123): Upload document "Company Policy"
   - User B (org_456): Query "What is the company policy?"
   - Verify: RAG retrieval for User B does NOT return User A's document
   - Verify: Pinecone metadata filter includes org_id

#### Voice Pipeline Tests
1. **STT Accuracy:**
   - Test set: 50 audio samples (clear speech, various accents)
   - For each sample:
     - Run STT
     - Compare transcription to ground-truth
     - Calculate Word Error Rate (WER)
   - Target: WER <10%

2. **TTS Quality:**
   - Test: Generate TTS for 20 responses
   - Human evaluation: clarity, naturalness, prosody
   - Target: >80% rated "Good" or "Excellent"

3. **VAD Performance:**
   - Test: Audio with pauses, background noise, interruptions
   - Verify: VAD correctly detects speech start/end
   - Verify: No false positives (noise detected as speech)
   - Verify: No false negatives (speech missed)

4. **Premature Confirmation Guard:**
   - Test: User says "Create an invoice for..." (incomplete)
   - Verify: Guard blocks response
   - Verify: AI prompts for clarification
   - Verify: No database mutation occurred

5. **End-to-End Voice Latency:**
   - Test set: 20 voice commands
   - For each:
     - Measure: User speech end → TTS audio start
     - Calculate: p50, p95, p99 latency
   - Target: p95 <8 seconds (from Resume Claim Audit)

**Deliverables:**
- AI evaluation report (intent accuracy, entity extraction metrics)
- RAG evaluation report (Precision@K, Recall@K, MRR)
- Voice pipeline validation report (STT accuracy, latency)
- Recommendations for improvement (if metrics not met)

---

### Phase 4: Performance Benchmarking (Week 5)

**Goal:** Execute all historical benchmark claims, reproduce or withdraw

#### Benchmark 1: Semantic Cache Performance
**Claim:** 97.1% latency reduction, 3.62ms warm latency

**Methodology:**
1. Cold baseline: 100 queries without cache (measure LLM latency)
2. Warm test: Same 100 queries with cache enabled (measure cache hit latency)
3. Calculate: (cold_latency - warm_latency) / cold_latency × 100%
4. Report: Mean, median, p50, p95, p99 for both cold and warm

**Expected Results:**
- If 97.1% reproduced: Document methodology, save results
- If not reproduced: Report actual results, withdraw/correct claim

#### Benchmark 2: Routing Throughput
**Claim:** 123,495 routes/s

**Methodology:**
1. Define "route": Intent classification → executor selection?
2. Load test: 1000 concurrent requests
3. Measure: Throughput (requests/second)
4. Report: Throughput, error rate, p95 latency

**Expected Results:**
- If claim reproduced: Document methodology
- If not reproduced: Withdraw claim, report actual throughput

#### Benchmark 3: Workflow Throughput
**Claim:** 94,473 workflows/s

**Methodology:**
1. Define "workflow": Multi-step agent workflow? Tool execution?
2. Load test: 1000 concurrent workflows
3. Measure: Throughput (workflows/second)
4. Report: Throughput, error rate, p95 latency

**Expected Results:**
- If claim reproduced: Document methodology
- If not reproduced: Withdraw claim, report actual throughput

#### Benchmark 4: gRPC vs HTTP Performance
**Claim:** 11× improvement

**Methodology:**
1. Implement equivalent operation via HTTP REST and gRPC
2. Load test both: 10,000 requests each
3. Measure: Throughput, p50/p95/p99 latency
4. Calculate: gRPC_throughput / HTTP_throughput

**Expected Results:**
- If 11× reproduced: Document methodology
- If not reproduced: Report actual improvement factor, withdraw/correct claim

#### Benchmark 5: End-to-End Workflow Latency
**Claim:** <8 seconds execution time

**Methodology:**
1. Test: Voice command → Database mutation → Voice response
2. Sample size: 100 commands
3. Measure: Audio end → TTS start
4. Report: p50, p95, p99 latency
5. Infrastructure: Realistic network conditions (not localhost)

**Expected Results:**
- If p95 <8s: Claim verified
- If p95 >8s: Report actual latency, withdraw/correct claim

**Deliverables:**
- Benchmark scripts (executable, documented)
- Raw benchmark results (machine-readable)
- Benchmark methodology documentation
- Performance report with hardware/environment specs
- Updated resume claims (withdrawn/corrected if necessary)

---

### Phase 5: Security Validation (Week 5)

**Goal:** Independently test tenant isolation, authentication, authorization

#### Security Test 1: JWT Authentication
- Valid JWT → 200 OK
- Invalid JWT → 401 Unauthorized
- Expired JWT → 401 Unauthorized
- Missing JWT → 401 Unauthorized
- JWT for different org_id → 403 Forbidden (if accessing org-specific resource)

#### Security Test 2: gRPC Service Authentication
- Valid service token → Success
- Invalid service token → UNAUTHENTICATED
- Missing service token → UNAUTHENTICATED

#### Security Test 3: Cross-Tenant Data Access
- User A creates invoice
- User B (different org) attempts to:
  - Read invoice via API → 403 Forbidden
  - Update invoice via API → 403 Forbidden
  - Delete invoice via API → 403 Forbidden
  - Access invoice via direct database query (simulated attack) → No results (org_id filter)

#### Security Test 4: SQL Injection Prevention
- Test: Invoice name = `"; DROP TABLE invoices; --`
- Verify: Parameterized queries prevent injection
- Verify: No database damage

#### Security Test 5: Cross-Site Scripting (XSS) Prevention
- Test: Client name = `<script>alert('XSS')</script>`
- Verify: Frontend sanitizes/escapes output
- Verify: No script execution

#### Security Test 6: Secrets Not Logged
- Test: Trigger error with database connection string in stack trace
- Verify: Logs do not contain passwords or API keys
- Verify: Sensitive config masked in logs

**Deliverables:**
- Security test suite (penetration testing)
- Security validation report
- List of verified security controls
- Recommendations for additional hardening

---

## Milestone 2 Exit Criteria

Milestone 2 is COMPLETE when:

1. **All integration tests pass** (20+ tests)
2. **All E2E tests pass** (10+ user journeys)
3. **AI evaluation metrics meet targets** (intent >90%, RAG P@4 >0.80)
4. **Voice pipeline validated** (STT accuracy, latency <8s p95)
5. **Benchmarks executed** (results documented, claims reproduced or withdrawn)
6. **Security tests pass** (tenant isolation, auth, injection prevention)
7. **Latency measurements documented** (actual E2E times reported)
8. **Demonstration scenarios work** (repeatable, documented)
9. **Known limitations documented** (what doesn't work yet)
10. **Milestone 2 completion report created** with evidence

---

## Milestone 2 Deliverables

1. **Integration Test Suite** (20+ tests) + CI configuration
2. **E2E Test Suite** (10+ user journeys) + automation scripts
3. **AI Evaluation Report** (intent accuracy, RAG metrics)
4. **Voice Validation Report** (STT accuracy, latency)
5. **Performance Benchmark Report** (all claims tested, methodology documented)
6. **Security Validation Report** (penetration tests, tenant isolation)
7. **Demonstration Scripts** (repeatable user journeys)
8. **MILESTONE_2_COMPLETION_REPORT.md** with evidence

---

## Current Status

**Milestone 1:** 🔄 IN PROGRESS (1/59 gaps completed, 58 remaining)
**Milestone 2:** ⏸️ PENDING (Awaiting Milestone 1 completion)

**Next Actions:**
1. Continue Milestone 1 gap closure (workflow wf_63cbef2e1b07c8e2 running)
2. Monitor Milestone 1 progress
3. When Milestone 1 complete: Review this preparation document
4. Launch Milestone 2 workflow with explicit approval

---

**Document Version:** 1.0  
**Last Updated:** 2024  
**Status:** PREPARATION (Not Started)
