# Implementation Plan: GAP-013, GAP-014, GAP-015 (Security & Compliance)

## Overview

This plan implements three critical security and compliance features for MoneyOps Milestone 1:
- **GAP-013**: Security Hardening with OWASP scans, Trivy container scans, and npm audit
- **GAP-014**: API Security Testing with penetration tests and OWASP ZAP automated scanning
- **GAP-015**: Data Retention & GDPR Deletion Policies with automated cleanup and deletion API

**Worktree**: `c:\MoneyOps\.worktrees\milestone-1-gap013-014-015`
**Branch**: `milestone-1-gap013-014-015`
**Artifact Directory**: `c:\MoneyOps\.agents\tasks\milestone-1-gaps\`

## Implementation Plan

### FEAT-001: Security Hardening (GAP-013)

- [ ] 1. Add OWASP Dependency-Check plugin to backend pom.xml with CVSS >= 7.0 threshold.
      Files: `MoneyOps/backend/pom.xml`
      Verify: `cd MoneyOps/backend && mvn dependency-check:check` — plugin executes, generates target/dependency-check-report.html

- [ ] 2. Run dependency and container scans on all services (backend, frontend, ai-gateway, voice-service, api-gateway).
      Execute OWASP Dependency-Check (backend), npm audit (frontend), Python safety check (ai-gateway, voice-service), Trivy image scans (all containers).
      Copy all reports to `.agents/tasks/milestone-1-gaps/` with descriptive names (backend-dependency-check-report.html, frontend-npm-audit.json, etc.).
      Files: Generated reports in `.agents/tasks/milestone-1-gaps/`
      Verify: All 5 services scanned, reports exist in artifact directory

- [ ] 3. Perform manual code security review for SQL injection, XSS, CSRF, secrets in code, hardcoded credentials.
      Review JPA query construction in InvoiceService.java, ClientService.java for parameterized queries.
      Grep for hardcoded passwords/API keys in backend/src/main/java.
      Check git history for .env files: `git log --all --full-history --source -- '**/.env*'`
      Document findings in MANUAL_CODE_SCAN.md.
      Files: `.agents/tasks/milestone-1-gaps/MANUAL_CODE_SCAN.md`, `.agents/tasks/milestone-1-gaps/hardcoded-passwords.txt`, `.agents/tasks/milestone-1-gaps/env-file-history.txt`
      Verify: Manual scan checklist completed, findings documented

- [ ] 4. Consolidate all scan results into GAP_013_SECURITY_SCAN_REPORT.md.
      Sections: Executive Summary (total HIGH/CRITICAL count before/after), Backend Findings, Frontend Findings, AI Gateway Findings, API Gateway Findings, Code Scan Findings, Remediation Plan (P0/P1/P2 priority).
      Files: `.agents/tasks/milestone-1-gaps/GAP_013_SECURITY_SCAN_REPORT.md`
      Verify: Report >= 2000 words, includes all services, remediation plan with priorities

- [ ] 5. Implement critical remediations: upgrade vulnerable dependencies in pom.xml, requirements.txt, package.json.
      Test after each upgrade: `mvn test` (backend), `pytest` (ai-gateway), `npm run build` (frontend).
      Document any unremediable findings (no patch available, false positive, dev-only dependency) in report with justification.
      Files: `MoneyOps/backend/pom.xml`, `MoneyOps/ai-gateway/requirements.txt`, `MoneyOps/voice-service/requirements.txt`, `MoneyOps/Frontend/package.json`, updated GAP_013_SECURITY_SCAN_REPORT.md
      Verify: All critical (CVSS >= 9.0) vulnerabilities remediated or risk accepted. HIGH vulnerabilities reduced by >= 80%. `mvn test` passes, `pytest` passes, `npm run build` succeeds.

- [ ] 6. Re-run all scans after remediation to verify ZERO critical 0-day exploits remain.
      Update GAP_013_SECURITY_SCAN_REPORT.md with final scan results showing before/after metrics.
      Files: Updated scan reports, final GAP_013_SECURITY_SCAN_REPORT.md
      Verify: Final scans show ZERO unmitigated critical 0-day exploits, report documents remaining findings with justifications

---

### FEAT-002: API Security Testing (GAP-014)

- [ ] 7. Create penetration test suite structure: `tests/security/penetration_tests.py` with pytest fixtures.
      Fixtures: test_client (REST client), expired_jwt_token, valid_jwt_token, org_A_token, org_B_token, rate_limit_tokens.
      Files: `tests/security/penetration_tests.py`
      Verify: File created, fixtures defined, can be imported: `python -c "from tests.security.penetration_tests import *"`

- [ ] 8. Implement authentication bypass tests (5+ tests): missing JWT, invalid signature, expired token, malformed token, missing Bearer prefix.
      Each test calls protected endpoint (POST /api/invoices) and asserts HTTP 401.
      Files: `tests/security/penetration_tests.py` (test_missing_jwt_401, test_invalid_jwt_signature_401, test_expired_jwt_401, test_malformed_jwt_401, test_missing_bearer_prefix_401)
      Verify: `pytest tests/security/penetration_tests.py::test_missing_jwt_401 -v` — test passes (or backend returns 401 as expected)

- [ ] 9. Implement authorization bypass tests (3+ tests): cross-tenant access forbidden, X-Org-Id header mismatch, cache cross-tenant isolation.
      Review OrgContextServerInterceptor.java for org validation logic.
      Files: `tests/security/penetration_tests.py` (test_cross_tenant_access_forbidden, test_x_org_id_header_mismatch_forbidden, test_cache_cross_tenant_isolation)
      Verify: `pytest tests/security/penetration_tests.py -k authz -v` — authorization tests pass (backend enforces org isolation)

- [ ] 10. Implement SQL injection tests (3+ tests): test SQL injection attempts in client name, invoice search, transaction filter.
       Review InvoiceService.java and ClientService.java for query construction (verify parameterized queries).
       Files: `tests/security/penetration_tests.py` (test_sql_injection_in_client_name, test_sql_injection_in_invoice_search, test_sql_injection_in_transaction_filter)
       Verify: `pytest tests/security/penetration_tests.py -k sql_injection -v` — tests pass (backend rejects or safely handles SQL injection attempts)

- [ ] 11. Implement rate limiting, CSRF, API key exposure, mass assignment, SSRF tests (7+ tests total).
       Rate limit: send 101 requests in 60 seconds, verify 101st returns 429. Check API Gateway application.yml for RequestRateLimiter config.
       CSRF: document JWT stateless auth doesn't require CSRF.
       API key exposure: verify response/logs don't contain 'api_key', 'secret', 'password'.
       Mass assignment: POST /api/invoices with {\"admin\": true}, verify field ignored.
       SSRF: if document URL feature exists, test http://169.254.169.254/ blocked.
       Files: `tests/security/penetration_tests.py` (test_rate_limit_enforced, test_csrf_not_required_for_jwt_auth, test_api_keys_not_in_response, test_api_keys_not_in_logs, test_mass_assignment_protected, test_ssrf_in_document_url)
       Verify: `pytest tests/security/penetration_tests.py -v` — all tests pass (or rate limiting finding documented if not configured)

- [ ] 12. Install and configure OWASP ZAP for automated scanning.
       Install: `choco install zap` (Windows) or download from zaproxy.org.
       Create `tests/security/zap_scan.py`: use python-owasp-zap-v2.4 to spider backend, passive scan, active scan on /api/ endpoints.
       Configure ZAP with JWT token for authenticated scanning.
       Generate HTML and JSON reports.
       Files: `tests/security/zap_scan.py`, `.agents/tasks/milestone-1-gaps/zap-scan-report.html`, `.agents/tasks/milestone-1-gaps/zap-scan-report.json`
       Verify: `python tests/security/zap_scan.py` (requires backend on localhost:8000) — scan completes, reports generated

- [ ] 13. Analyze ZAP scan results and implement fixes for all HIGH-severity findings.
       Parse zap-scan-report.json for HIGH/MEDIUM alerts.
       Implement fixes: add rate limiting if missing, refactor queries to parameterized, add URL whitelist for SSRF, add log sanitization, add @JsonIgnore to sensitive fields.
       Files: MoneyOps/api-gateway/src/main/resources/application.yml (rate limiting), MoneyOps/backend/src/main/java/com/moneyops/invoices/InvoiceService.java (query fixes), MoneyOps/backend/src/main/java/com/moneyops/jpa/*Entity.java (mass assignment), other service files as needed
       Verify: Code review shows fixes applied. Re-run failing tests: `pytest tests/security/penetration_tests.py -v` — all tests pass.

- [ ] 14. Create GAP_014_PENTEST_REPORT.md consolidating all findings.
       Sections: Test Scenarios (8 categories, 25+ tests), Findings (vulnerabilities with CVSS scores), Remediation (code changes, files modified), ZAP Scan Results, Final Verification.
       Files: `.agents/tasks/milestone-1-gaps/GAP_014_PENTEST_REPORT.md`
       Verify: Report >= 1500 words, includes all test categories, documents findings and remediation

- [ ] 15. Re-run all penetration tests and ZAP scan to verify 100% pass rate.
       Execute: `pytest tests/security/penetration_tests.py -v` and `python tests/security/zap_scan.py`.
       Update GAP_014_PENTEST_REPORT.md with final verification results.
       Files: Updated penetration test results, updated zap-scan-report.html, final GAP_014_PENTEST_REPORT.md
       Verify: `pytest tests/security/penetration_tests.py -v` shows 100% pass rate. ZAP report shows ZERO high-severity unmitigated alerts.

---

### FEAT-003: Data Retention & GDPR Deletion (GAP-015)

- [ ] 16. Create data retention policy document docs/DATA_RETENTION_POLICY.md.
       Sections: Policy overview, Data categories with retention periods (Financial: 7 years, Audit logs: 1 year, Personal: GDPR deletable, Backups: 30 days, Kafka: 7 days, Outbox: 7 days), Cleanup schedule (daily 2 AM UTC), Exceptions, Review schedule.
       Files: `docs/DATA_RETENTION_POLICY.md`
       Verify: Document >= 1000 words, clearly defines retention periods for all data categories

- [ ] 17. Create Flyway migration V9__data_retention_cleanup.sql with data_retention_log table.
       Table: data_retention_log (id UUID, table_name VARCHAR, retention_policy VARCHAR, cleanup_run_at TIMESTAMP, records_deleted INTEGER, records_anonymized INTEGER, status VARCHAR, error_message TEXT, indexes on table_name and cleanup_run_at).
       Files: `MoneyOps/backend/src/main/resources/db/migration/V9__data_retention_cleanup.sql`
       Verify: `cd MoneyOps/backend && mvn flyway:info` — V9 migration listed

- [ ] 18. Create DataRetentionLog JPA entity and repository.
       Entity: @Entity @Table(name = "data_retention_log") with fields id, tableName, retentionPolicy, cleanupRunAt, recordsDeleted, recordsAnonymized, status (enum), errorMessage.
       Repository: DataRetentionLogRepository extends JpaRepository<DataRetentionLog, UUID>.
       Files: `MoneyOps/backend/src/main/java/com/moneyops/jpa/DataRetentionLog.java`, `MoneyOps/backend/src/main/java/com/moneyops/jpa/DataRetentionLogRepository.java`
       Verify: Entity compiles, repository extends JpaRepository. `mvn compile` succeeds.

- [ ] 19. Create DataRetentionService with @Scheduled cleanup methods.
       Methods: cleanupExpiredAuditLogs (DELETE audit logs older than 1 year), cleanupExpiredOutboxEvents (DELETE outbox events published > 7 days ago), cleanupExpiredFinancialData (anonymize invoices/payments/transactions older than 7 years: set user_id = NULL).
       Each method logs to data_retention_log with tableName, recordsDeleted, status.
       Schedule: @Scheduled(cron = "0 0 2 * * *", zone = "UTC") for daily 2 AM UTC.
       Enable: @EnableScheduling on main application class, cleanup.enabled=true in application.yml with @ConditionalOnProperty.
       Files: `MoneyOps/backend/src/main/java/com/moneyops/cleanup/DataRetentionService.java`, `MoneyOps/backend/src/main/resources/application.yml`, main application class
       Verify: Service compiles, @Scheduled annotations present. `mvn compile` succeeds.

- [ ] 20. Create GdprDeletionService with deleteUserData method.
       Method: deleteUserData(UUID userId, UUID orgId) deletes/anonymizes user data across PostgreSQL (users, audit_log), MongoDB (agent_audit_trail, agent_memory), Pinecone (user vectors if applicable).
       Returns: GdprDeletionReport (tablesProcessed, recordsDeleted, recordsAnonymized, errors).
       Logs: data_retention_log entry for GDPR deletion.
       Files: `MoneyOps/backend/src/main/java/com/moneyops/gdpr/GdprDeletionService.java`, `MoneyOps/backend/src/main/java/com/moneyops/gdpr/GdprDeletionReport.java`
       Verify: Service compiles, method signature correct. `mvn compile` succeeds.

- [ ] 21. Create GdprController REST endpoint DELETE /api/gdpr/delete-user-data.
       Endpoint: @PostMapping("/api/gdpr/delete-user-data") requiring ADMIN role (via @PreAuthorize or SecurityContext check).
       Request: {userId, orgId, reason, requestedBy}.
       Response: GdprDeletionReport JSON.
       Audit: log GDPR deletion request to audit_log.
       Files: `MoneyOps/backend/src/main/java/com/moneyops/gdpr/GdprController.java`
       Verify: Controller compiles, endpoint mapped. `mvn compile` succeeds.

- [ ] 22. Add Pinecone deletion support to GdprDeletionService (if applicable).
       Check: Does ai-gateway/app/rag/ store user-specific embeddings with user_id metadata?
       If yes: Create Python gRPC endpoint DeleteUserVectors(user_id, org_id) in ai-gateway, call from GdprDeletionService.
       If no: Document as N/A in GdprDeletionService comments.
       Files: `MoneyOps/ai-gateway/app/rag/` (review), `MoneyOps/backend/src/main/java/com/moneyops/gdpr/GdprDeletionService.java` (Pinecone deletion or N/A comment)
       Verify: Pinecone deletion implemented or documented as N/A

- [ ] 23. Create docs/GDPR_COMPLIANCE.md documenting deletion procedure.
       Sections: Right to erasure (Article 17) implementation, Data subject request procedure (steps 1-4), Data deletion scope (personal data types), Data retention exceptions (7-year financial anonymized not deleted), Cross-database deletion (PostgreSQL/MongoDB/Pinecone), Verification procedure.
       Files: `docs/GDPR_COMPLIANCE.md`
       Verify: Document >= 800 words, clearly explains deletion procedure and scope

- [ ] 24. Create integration tests for GDPR deletion and data retention cleanup.
       Tests: GdprDeletionServiceTest (deleteUserData deletes from users, anonymizes invoices, deletes audit logs, deletes MongoDB records, deletes Pinecone vectors, requires ADMIN role).
       Tests: DataRetentionServiceTest (cleanupExpiredAuditLogs deletes logs > 1 year, cleanupExpiredOutboxEvents deletes events > 7 days, cleanup logs to data_retention_log).
       Files: `MoneyOps/backend/src/test/java/com/moneyops/gdpr/GdprDeletionServiceTest.java`, `MoneyOps/backend/src/test/java/com/moneyops/cleanup/DataRetentionServiceTest.java`
       Verify: `mvn test -Dtest=GdprDeletionServiceTest` — all tests pass. `mvn test -Dtest=DataRetentionServiceTest` — all tests pass.

- [ ] 25. Document data retention configuration and verify Kafka retention.
       Config: application.yml properties: cleanup.enabled, cleanup.audit_log_retention_days (365), cleanup.outbox_retention_days (7), cleanup.financial_data_retention_years (7), gdpr.deletion_grace_period_days (30).
       Kafka: Check docker-compose.yml or Kafka config for log.retention.hours=168 (7 days). If not configured, add note in DATA_RETENTION_POLICY.md.
       Files: `MoneyOps/backend/src/main/resources/application.yml`, `docs/DATA_RETENTION_POLICY.md` (Kafka note if needed)
       Verify: Configuration properties documented, Kafka retention verified or noted as TODO

- [ ] 26. Test full GDPR deletion flow end-to-end.
       Steps: 1. Create test user with invoices, audit logs, MongoDB records. 2. Call DELETE /api/gdpr/delete-user-data with ADMIN token. 3. Verify user deleted from users table. 4. Verify invoices anonymized (user_id NULL). 5. Verify audit logs deleted. 6. Verify MongoDB agent_audit_trail deleted. 7. Verify Pinecone vectors deleted (if applicable). 8. Verify data_retention_log entry created.
       Files: Integration test or manual test procedure documented in GAP_015 report
       Verify: End-to-end test passes, user data deleted/anonymized across all databases

- [ ] 27. Commit all changes locally on branch milestone-1-gap013-014-015.
       Do NOT push to remote.
       Verify: `git status` shows working tree clean, `git log --oneline -5` shows commits for GAP-013, GAP-014, GAP-015

---

## Digest

### Files Modified/Created

**Security Hardening (GAP-013)**:
- `MoneyOps/backend/pom.xml` — Add OWASP Dependency-Check plugin (lines ~220-240, after build plugins section)
- `.agents/tasks/milestone-1-gaps/GAP_013_SECURITY_SCAN_REPORT.md` — New file, consolidated security scan report
- `.agents/tasks/milestone-1-gaps/MANUAL_CODE_SCAN.md` — New file, manual security review checklist
- `.agents/tasks/milestone-1-gaps/*.json`, `.agents/tasks/milestone-1-gaps/*.html` — Scan reports (dependency-check, npm audit, safety, Trivy)
- `MoneyOps/backend/pom.xml`, `MoneyOps/ai-gateway/requirements.txt`, `MoneyOps/voice-service/requirements.txt`, `MoneyOps/Frontend/package.json` — Dependency version upgrades
- Tests: Existing backend tests (`mvn test`), ai-gateway tests (`pytest`), frontend build (`npm run build`)

**API Security Testing (GAP-014)**:
- `tests/security/penetration_tests.py` — New file, 25+ penetration tests (auth bypass, authz bypass, SQL injection, rate limiting, CSRF, API key exposure, mass assignment, SSRF)
- `tests/security/zap_scan.py` — New file, OWASP ZAP automated scan script
- `.agents/tasks/milestone-1-gaps/GAP_014_PENTEST_REPORT.md` — New file, penetration test findings and remediation report
- `.agents/tasks/milestone-1-gaps/zap-scan-report.html`, `zap-scan-report.json` — ZAP scan reports
- `MoneyOps/api-gateway/src/main/resources/application.yml` — Add RequestRateLimiter config (if rate limiting finding)
- `MoneyOps/backend/src/main/java/com/moneyops/invoices/InvoiceService.java` — Query fixes if SQL injection vulnerabilities found
- `MoneyOps/backend/src/main/java/com/moneyops/jpa/*Entity.java` — Add @JsonIgnore to sensitive fields if mass assignment vulnerabilities found
- Tests: `pytest tests/security/penetration_tests.py -v` — 25+ tests, 100% pass rate expected

**Data Retention & GDPR (GAP-015)**:
- `docs/DATA_RETENTION_POLICY.md` — New file, data retention policy (7-year financial, 1-year audit, GDPR deletable personal)
- `docs/GDPR_COMPLIANCE.md` — New file, GDPR Article 17 deletion procedure
- `MoneyOps/backend/src/main/resources/db/migration/V9__data_retention_cleanup.sql` — New file, creates data_retention_log table
- `MoneyOps/backend/src/main/java/com/moneyops/jpa/DataRetentionLog.java` — New entity, data_retention_log table mapping
- `MoneyOps/backend/src/main/java/com/moneyops/jpa/DataRetentionLogRepository.java` — New repository
- `MoneyOps/backend/src/main/java/com/moneyops/cleanup/DataRetentionService.java` — New service, @Scheduled cleanup methods (audit logs, outbox, financial data)
- `MoneyOps/backend/src/main/java/com/moneyops/gdpr/GdprDeletionService.java` — New service, deleteUserData method (PostgreSQL/MongoDB/Pinecone)
- `MoneyOps/backend/src/main/java/com/moneyops/gdpr/GdprDeletionReport.java` — New DTO, deletion report
- `MoneyOps/backend/src/main/java/com/moneyops/gdpr/GdprController.java` — New controller, DELETE /api/gdpr/delete-user-data endpoint
- `MoneyOps/backend/src/main/resources/application.yml` — Add cleanup.* and gdpr.* configuration properties
- Main application class — Add @EnableScheduling annotation
- `MoneyOps/backend/src/test/java/com/moneyops/gdpr/GdprDeletionServiceTest.java` — New test, 5+ GDPR deletion tests
- `MoneyOps/backend/src/test/java/com/moneyops/cleanup/DataRetentionServiceTest.java` — New test, 3+ cleanup job tests
- Tests: `mvn test -Dtest=GdprDeletionServiceTest` and `mvn test -Dtest=DataRetentionServiceTest` — all tests pass

### Existing Tests
- Backend: 64 existing tests in `src/test/java/com/moneyops/**/*Test.java` (JUnit 5 + Spring Boot Test), all passing (`mvn test`)
- AI Gateway: Existing security tests in `tests/test_jwt_security.py` (25+ tests for JWT auth attack vectors), all passing (`pytest`)
- Frontend: No existing tests, build verification only (`npm run build`)

### Verification Commands
1. Build all services: `cd MoneyOps/backend && mvn clean package`, `cd MoneyOps/ai-gateway && pip install -r requirements.txt`, `cd MoneyOps/Frontend && npm install && npm run build`
2. Run security scans: `mvn dependency-check:check` (backend), `npm audit` (frontend), `safety check` (ai-gateway/voice-service), `trivy image <image>` (containers)
3. Run penetration tests: `pytest tests/security/penetration_tests.py -v`
4. Run ZAP scan: `python tests/security/zap_scan.py` (requires backend on localhost:8000)
5. Run GDPR/cleanup tests: `mvn test -Dtest=GdprDeletionServiceTest,DataRetentionServiceTest`
6. Verify Flyway migrations: `mvn flyway:info` — V9 migration applied
7. Verify reports exist: Check `.agents/tasks/milestone-1-gaps/` for GAP_013_SECURITY_SCAN_REPORT.md, GAP_014_PENTEST_REPORT.md, scan reports
8. Final verification: All tests pass, all scans show ZERO critical unmitigated vulnerabilities, all documentation complete

### Build/Test Commands
- Backend build: `cd c:\MoneyOps\.worktrees\milestone-1-gap013-014-015\MoneyOps\backend && mvn clean package -DskipTests`
- Backend test: `cd c:\MoneyOps\.worktrees\milestone-1-gap013-014-015\MoneyOps\backend && mvn test`
- AI Gateway test: `cd c:\MoneyOps\.worktrees\milestone-1-gap013-014-015\MoneyOps\ai-gateway && pytest`
- Frontend build: `cd c:\MoneyOps\.worktrees\milestone-1-gap013-014-015\MoneyOps\Frontend && npm run build`
- Penetration tests: `cd c:\MoneyOps\.worktrees\milestone-1-gap013-014-015 && pytest tests/security/penetration_tests.py -v`
- Flyway info: `cd c:\MoneyOps\.worktrees\milestone-1-gap013-014-015\MoneyOps\backend && mvn flyway:info`

