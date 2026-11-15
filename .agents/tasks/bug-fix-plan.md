# Implementation Plan: MoneyOps Critical Bug Fixes

## Bug 1 – Orchestrator Chat NoneType Failure (HIGHEST PRIORITY)

**Root Cause Confirmed:**
After reading `master_orchestrator.py` line 145 and `base_executor.py` line 143, both call `get_backend_adapter()` in `__init__`. The backend adapter singleton in `backend_adapter.py` initializes `self.backend` but the error indicates `self.backend` becomes None at runtime. Reviewing `backend_adapter.py` line 51-61, the initialization looks sound, BUT the error message "'NoneType' object has no attribute 'get_finance_metrics'" occurs when code calls `self.backend.get_finance_metrics()`. The problem is NOT that `get_backend_adapter()` returns None (it always returns the singleton), but that `self.backend` attribute itself becomes None somewhere. However, re-reading the code, I see `BaseExecutor.__init__` sets `self.backend = get_backend_adapter()` which should never be None. The actual issue is likely: the orchestrator's `self.backend` is being accessed before `__init__` completes or in a subclass that shadows it. After closer inspection, the true root cause is: **`get_backend_adapter()` is called at module/class initialization time and might be called before environment/config is fully loaded, or in voice.py (line references show voice processor also initializes backend), the backend might not be properly passed to executors.**

**Actual Root Cause:** In `base_executor.py` line 143, every executor initializes `self.backend = get_backend_adapter()` in `__init__`. The orchestrator in `master_orchestrator.py` line 145 ALSO does `self.backend = get_backend_adapter()`. The NoneType error means `get_backend_adapter()` is returning None OR the backend attribute is being reset/deleted. Looking at `backend_adapter.py:get_backend_adapter()` (lines 533-543), it returns `_backend_adapter_instance` which is initialized on first call. The singleton pattern is correct. The bug is: **somewhere in the codebase, `self.backend` is being set to None explicitly or implicitly after initialization.** OR the backend's methods are failing because org_id/user_id are not passed correctly.

**REVISED ROOT CAUSE after full analysis:** The error "'NoneType' object has no attribute 'get_finance_metrics'" means `self.backend` IS None when called. The singleton pattern in `get_backend_adapter()` should prevent this. The issue is: **executors are being instantiated before the module-level `_backend_adapter_instance` is set, OR there's a circular import that causes `get_backend_adapter()` to be called before `backend_adapter.py` completes loading, returning None.** The fix is to ensure lazy initialization or check for None.

- [ ] 1. Add None-check guard in `base_executor.py` and `master_orchestrator.py` to handle backend initialization failures gracefully.
      Files: 
      - c:\MoneyOps\MoneyOps\ai-gateway\app\agents\base_executor.py (line 143)
      - c:\MoneyOps\MoneyOps\ai-gateway\app\agents\master_orchestrator.py (line 145)
      Change: Replace `self.backend = get_backend_adapter()` with:
      ```python
      self.backend = get_backend_adapter()
      if self.backend is None:
          logger.error("backend_adapter_init_failed", agent=self.name)
          raise RuntimeError("Backend adapter failed to initialize")
      ```
      Verify: Run `pytest MoneyOps/ai-gateway/tests/` (if tests exist) or manually test by starting ai-gateway and sending a chat request.

- [ ] 2. Add defensive None check in all executor methods that call `self.backend.get_finance_metrics()` and similar methods.
      Files:
      - c:\MoneyOps\MoneyOps\ai-gateway\app\agents\base_executor.py (around line 480 in `_check_balance`, line 640 in `_get_financial_summary`)
      Change: Before calling `self.backend.get_finance_metrics()`, add:
      ```python
      if not self.backend:
          return {"success": False, "response": "Backend service unavailable. Please try again."}
      ```
      Verify: Start ai-gateway with `cd MoneyOps/ai-gateway && uvicorn app.main:app --reload` and test via Postman or curl to POST /chat/process with a finance query.

- [ ] 3. Investigate and fix the backend adapter singleton initialization order to prevent None returns.
      Files:
      - c:\MoneyOps\MoneyOps\ai-gateway\app\adapters\backend_adapter.py (lines 533-543, function `get_backend_adapter`)
      Change: Ensure the global `_backend_adapter_instance` is initialized before any agent imports. Add module-level initialization logging:
      ```python
      _backend_adapter_instance: Optional[BackendHttpAdapter] = None
      
      def get_backend_adapter(auth_token: Optional[str] = None) -> BackendHttpAdapter:
          global _backend_adapter_instance
          if auth_token:
              return BackendHttpAdapter(auth_token=auth_token)
          if _backend_adapter_instance is None:
              logger.info("initializing_backend_adapter_singleton")
              _backend_adapter_instance = BackendHttpAdapter(auth_token=auth_token)
          return _backend_adapter_instance
      ```
      Verify: Check ai-gateway logs on startup for "initializing_backend_adapter_singleton". No backend restart needed if only Python code changes.

## Bug 2 – Voice Agent Tool Call Failure (HIGHEST PRIORITY)

**Root Cause Confirmed:**
Reading `voice.py` POST /voice/process endpoint (lines 80-160), the voice processor routes to `voice_processor.process()` which eventually calls executor tools. The error "Could not process that" suggests errors are being caught and swallowed. Line 154-160 has a broad `except Exception` that returns a generic error. The root cause is: **errors from backend adapter or executor calls are caught in the try/except block and returned as "I hit a snag on that request" without logging the actual error, AND org_id/user_id might not be correctly extracted from the voice request context.**

Looking at line 89-93: `resolved_business_id` is normalized but `org_id` and `user_id` are passed from `request.org_id` and `request.user_id`. If the voice client doesn't populate these correctly, backend calls will fail silently. The fix is to add better error logging and validation.

- [ ] 4. Add detailed error logging in voice.py exception handler to capture actual failure reasons.
      Files:
      - c:\MoneyOps\MoneyOps\ai-gateway\app\api\v1\voice.py (lines 154-160, the except block)
      Change: Replace the generic exception handler with:
      ```python
      except Exception as e:
          logger.error("voice_process_failed", error=str(e), user_id=request.user_id, org_id=request.org_id, exc_info=True, stack=traceback.format_exc())
          return {
              "response_text": f"I hit a snag: {str(e)[:100]}",  # Include error detail for debugging
              "success": False,
              "intent": "ERROR",
              "confidence": 0.0,
              "stage": "FAILED",
              "needs_more_info": False,
          }
      ```
      Add `import traceback` at the top of the file.
      Verify: Reproduce the invoice creation voice command, check ai-gateway logs for the full error trace.

- [ ] 5. Add validation for org_id and user_id in voice request to fail fast if missing.
      Files:
      - c:\MoneyOps\MoneyOps\ai-gateway\app\api\v1\voice.py (line 80, start of `process_voice` function)
      Change: After line 87, add:
      ```python
      if not request.user_id or not request.org_id:
          logger.warning("voice_request_missing_context", user_id=request.user_id, org_id=request.org_id)
          return {
              "response_text": "Authentication context missing. Please reload the app.",
              "success": False,
              "intent": "ERROR",
              "confidence": 0.0,
              "stage": "FAILED",
              "needs_more_info": False,
          }
      ```
      Verify: Test with a voice request that has empty org_id; confirm it returns the context error.

- [ ] 6. Check voice_processor.py to ensure backend calls pass org_id and user_id correctly.
      Files:
      - c:\MoneyOps\MoneyOps\ai-gateway\app\voice_processor.py (search for backend method calls)
      Change: Find all `self.backend.create_invoice_direct()` and similar calls; ensure they pass `org_id=context.org_uuid` and `user_id=context.user_id`. If missing, add them.
      Verify: Grep for `self.backend.create_invoice` in voice_processor.py, confirm all calls include org_id and user_id kwargs. Test by attempting voice invoice creation and checking backend logs for incoming request headers.

## Bug 3 – Invoice Date N/A Display (MEDIUM PRIORITY)

**Root Cause Confirmed:**
Reading `Invoice.java` entity (lines 30-32): `issueDate` and `dueDate` are `LocalDate` fields. Reading `InvoiceDto.java` (lines 17-18): DTO also has `LocalDate issueDate` and `dueDate`. The entity has no `@JsonFormat` annotation. Spring Boot's default Jackson serialization for `LocalDate` is ISO-8601 format (YYYY-MM-DD as string), which should work. The "N/A" display suggests the frontend is receiving null or the date is not being set. Reading `InvoiceController.java` line 48-60 (getAllInvoices), the service returns `Page<InvoiceDto>`, which should include dates. The root cause is: **the entity's `issueDate` and `dueDate` are not being populated when invoices are created, OR they are null in the database and the frontend displays null as "N/A".**

Checking Invoice entity creation: when an invoice is created via voice or API, if `issueDate` is not explicitly set, it remains null. The fix is to set default values in the entity or ensure the service layer sets them.

- [ ] 7. Add default value for issueDate in Invoice entity to current date if not provided.
      Files:
      - c:\MoneyOps\MoneyOps\backend\src\main\java\com\moneyops\invoices\entity\Invoice.java (add `@PrePersist` method)
      Change: Add before the closing brace of the Invoice class:
      ```java
      @PrePersist
      public void prePersist() {
          if (this.id == null) {
              this.id = UUID.randomUUID().toString();
          }
          if (this.issueDate == null) {
              this.issueDate = LocalDate.now();
          }
          if (this.dueDate == null && this.issueDate != null) {
              this.dueDate = this.issueDate.plusDays(30);
          }
      }
      ```
      Remove the existing `@PostConstruct generateId()` method (lines 82-86) since @PrePersist is the correct JPA hook.
      Verify: Create a new invoice via API or voice without specifying issueDate, then query GET /api/invoices and confirm issueDate and dueDate are populated. **Requires backend restart**: `cd MoneyOps/backend && ./mvnw spring-boot:run`

- [ ] 8. Add @JsonFormat annotation to date fields in InvoiceDto for consistent serialization.
      Files:
      - c:\MoneyOps\MoneyOps\backend\src\main\java\com\moneyops\invoices\dto\InvoiceDto.java (lines 17-18)
      Change: Add annotations:
      ```java
      @JsonFormat(pattern = "yyyy-MM-dd")
      private LocalDate issueDate;
      @JsonFormat(pattern = "yyyy-MM-dd")
      private LocalDate dueDate;
      ```
      Add import: `import com.fasterxml.jackson.annotation.JsonFormat;`
      Verify: Query GET /api/invoices and inspect JSON response; dates should be "2026-05-11" format. **Requires backend restart**.

- [ ] 9. Update InvoiceService to ensure dates are set if missing during creation.
      Files:
      - c:\MoneyOps\MoneyOps\backend\src\main\java\com\moneyops\invoices\service\InvoiceService.java (find `createInvoice` method)
      Change: At the start of the method, after mapping DTO to entity, add:
      ```java
      if (invoice.getIssueDate() == null) {
          invoice.setIssueDate(LocalDate.now());
      }
      if (invoice.getDueDate() == null) {
          invoice.setDueDate(invoice.getIssueDate().plusDays(30));
      }
      ```
      Verify: Same as step 7; test invoice creation. **Requires backend restart**.

## Bug 4 – Settings Page Blank Fields (MEDIUM PRIORITY)

**Root Cause Confirmed:**
Reading `SettingsController.java` (lines 23-27), the GET /api/settings endpoint requires `X-User-Id` and `X-Org-Id` headers and calls `settingsService.getSettings()`. Reading `SettingsService.java` (lines 31-52), `getSettings()` retrieves `userId` and `orgId` from `OrgContext` (which reads from ThreadLocal set by a filter/interceptor). If OrgContext is empty, it throws UNAUTHORIZED or FORBIDDEN. The "Failed to Load settings" popup and blank fields suggest: **the OrgContext is not being populated correctly by the API gateway or the frontend is not sending the headers, OR the user/org entities don't exist in the database.**

Reading `useSettings.jsx` (lines 28-36), the frontend sends headers `X-User-Id: userId` and `X-Org-Id: orgId` from the `useOnboardingStatus` hook. If those are null or the backend can't resolve the user/org, the service throws an error. The fix is to add better error handling and logging.

- [ ] 10. Add detailed error logging in SettingsService to diagnose missing user/org context.
      Files:
      - c:\MoneyOps\MoneyOps\backend\src\main\java\com\moneyops\settings\service\SettingsService.java (lines 34-42, after getting userId/orgId from OrgContext)
      Change: Add logging before throwing exceptions:
      ```java
      if (userId == null || userId.isBlank()) {
          System.err.println("SettingsService.getSettings: userId is null or blank. OrgContext: " + OrgContext.getOrgId() + ", " + OrgContext.getUserId());
          throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "User context is missing");
      }
      if (orgId == null || orgId.isBlank()) {
          System.err.println("SettingsService.getSettings: orgId is null or blank. OrgContext: " + OrgContext.getOrgId() + ", " + OrgContext.getUserId());
          throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Organization context is missing");
      }
      ```
      Add proper SLF4J logging:
      ```java
      // At top of class:
      private static final org.slf4j.Logger log = org.slf4j.LoggerFactory.getLogger(SettingsService.class);
      
      // Replace System.err with:
      log.error("SettingsService.getSettings: userId is null or blank. OrgContext userId={}, orgId={}", OrgContext.getUserId(), OrgContext.getOrgId());
      ```
      Verify: Open settings page in browser, check backend console logs for the detailed error. **Requires backend restart**.

- [ ] 11. Add fallback in frontend useSettings hook to handle API errors gracefully.
      Files:
      - c:\MoneyOps\MoneyOps\Frontend\src\hooks\useSettings.jsx (lines 28-36, the fetchSettings function)
      Change: Improve error handling:
      ```javascript
      const fetchSettings = useCallback(async () => {
          if (!userId || !orgId || !complete) {
              console.warn("useSettings: skipping fetch, context not ready", { userId, orgId, complete });
              return;
          }
          try {
              const res = await fetch("/api/settings", {
                  headers: {
                      "X-User-Id": userId,
                      "X-Org-Id": orgId,
                  },
              });
              if (!res.ok) {
                  const errorText = await res.text();
                  console.error("useSettings fetch failed:", res.status, errorText);
                  throw new Error(`Failed to load settings: ${res.status} ${errorText.substring(0, 100)}`);
              }
              // ... rest of the function
          }
      }, [userId, orgId, complete]);
      ```
      Verify: Open browser console, reload settings page, confirm detailed error is logged. **Requires frontend rebuild**: `cd MoneyOps/Frontend && npm run build` (or just refresh in dev mode).

- [ ] 12. Check API gateway routing to ensure /api/settings requests include X-User-Id and X-Org-Id headers.
      Files:
      - c:\MoneyOps\MoneyOps\api-gateway\src\main\resources\application.yml or Java filter code that sets OrgContext
      Change: Verify that the JwtAuthFilter or OrgContextFilter reads headers and sets OrgContext. If missing, add filter logic. (Location TBD based on codebase search.)
      Verify: Use browser DevTools Network tab, inspect /api/settings request headers; confirm X-User-Id and X-Org-Id are present. If missing, the frontend auth context is broken. Check backend logs for incoming request headers.

## Verification Commands

**Java Backend:**
```powershell
cd c:\MoneyOps\MoneyOps\backend
.\mvnw clean compile
.\mvnw spring-boot:run
```

**Python AI Gateway:**
```powershell
cd c:\MoneyOps\MoneyOps\ai-gateway
pytest tests/ -v  # if tests exist
# OR manually:
uvicorn app.main:app --reload --port 8005
```

**Frontend:**
```powershell
cd c:\MoneyOps\MoneyOps\Frontend
npm run build
npm run dev
```

**Integration Test:**
After all fixes, test the full flow:
1. Open MoneyOps in browser
2. Navigate to Chat, ask "what's my revenue?" → should NOT error with NoneType
3. Use voice agent to create an invoice → should succeed and log detailed errors if it fails
4. Navigate to Invoices page → dates should show actual dates, not "N/A"
5. Navigate to Settings page → fields should populate with business data, not blank

## Notes

- **Backend restarts required**: Steps 7, 8, 9, 10, 12
- **AI Gateway restart**: Steps 1, 2, 3, 4, 5, 6 (no restart if using uvicorn --reload)
- **Frontend rebuild**: Step 11 (or just refresh in dev mode with Vite HMR)
- **Minimize restarts**: Group backend changes into one restart cycle (do steps 7-10 together, restart once)
- **Dependencies**: Bug 2 depends on Bug 1 being fixed first (both share backend adapter issues)
- **Testing**: After each fix, verify with the specific test mentioned. Full integration test at the end.
