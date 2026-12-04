# Critical Security Fixes Required for MoneyOps Production Deployment

**Date:** 2026-11-22  
**Priority:** BLOCKER  
**Affected Services:** ai-gateway, backend (gRPC)

---

## Executive Summary

The independent audit identified **2 CRITICAL security vulnerabilities** and **1 HIGH-priority methodology flaw** that block production deployment:

1. **🔴 CRITICAL:** X-Org-Id header manipulation in ai-gateway enables cross-organization data access
2. **🔴 CRITICAL:** Unauthenticated gRPC port 50052 allows arbitrary organization impersonation
3. **🟡 HIGH:** Latency benchmark uses invalid methodology; 96.75% improvement claim is not credible

---

## Issue 1: AI Gateway X-Org-Id Header Vulnerability (CRITICAL)

### Vulnerability
**File:** `ai-gateway/app/main.py` lines 176-177

**Current Code:**
```python
set_trace_id(request_id)
org_token = set_org_id(request.headers.get("X-Org-Id"))  # ← READS UNTRUSTED HEADER
```

**Attack Path:**
1. Attacker authenticates with valid JWT (their own organization)
2. Attacker sends `X-Org-Id: <victim-org-uuid>` header
3. Semantic cache reads from `semantic_cache:{victim-org-uuid}:{query_hash}`
4. Attacker retrieves victim's cached financial data

**Impact:** Complete tenant isolation bypass; cross-organization data leakage

### Fix Option A: JWT Validation (Recommended)

Add JWT validation middleware before setting org context:

```python
# ai-gateway/app/main.py (new imports)
from app.auth.jwt_validator import verify_jwt_and_extract_claims

# In request middleware (line ~175)
try:
    # Extract JWT from Authorization header
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    
    token = auth_header.replace("Bearer ", "")
    claims = verify_jwt_and_extract_claims(token)  # Validate signature + expiry
    jwt_org_id = claims.get("org_id")
    jwt_user_id = claims.get("user_id")
    
    # Reject if X-Org-Id contradicts JWT
    header_org_id = request.headers.get("X-Org-Id")
    if header_org_id and header_org_id != jwt_org_id:
        logger.warning("org_id_header_contradiction", jwt_org=jwt_org_id, header_org=header_org_id)
        raise HTTPException(status_code=403, detail="X-Org-Id header contradicts authenticated identity")
    
    # Set context from JWT claims (authoritative source)
    set_trace_id(request_id)
    org_token = set_org_id(jwt_org_id)
    
except Exception as e:
    logger.error("jwt_validation_failed", error=str(e))
    raise HTTPException(status_code=401, detail="Invalid or expired JWT")
```

**New file:** `ai-gateway/app/auth/jwt_validator.py`
```python
import jwt
from typing import Dict, Any
from app.config import settings

def verify_jwt_and_extract_claims(token: str) -> Dict[str, Any]:
    """Verify JWT signature and expiry; return claims."""
    try:
        # Get JWT_SECRET_KEY from settings (same secret as backend)
        secret = settings.JWT_SECRET_KEY
        if not secret:
            raise ValueError("JWT_SECRET_KEY not configured")
        
        # Verify signature and decode
        claims = jwt.decode(token, secret, algorithms=["HS256"])
        return claims
    except jwt.ExpiredSignatureError:
        raise ValueError("JWT has expired")
    except jwt.InvalidTokenError as e:
        raise ValueError(f"Invalid JWT: {e}")
```

**Configuration:** Add to `ai-gateway/.env`:
```ini
JWT_SECRET_KEY=<same-secret-as-backend>
```

### Fix Option B: Remove Header Support (Simpler)

If JWT claims always contain org_id:
```python
# ai-gateway/app/main.py
claims = verify_jwt_and_extract_claims(token)
org_token = set_org_id(claims.get("org_id"))  # Ignore X-Org-Id entirely
```

### Verification Test

```python
# tests/test_org_isolation.py
def test_forged_org_header_rejected(client):
    # Attacker has valid JWT for org_A
    token_org_a = generate_jwt(user_id="attacker", org_id="org_A")
    
    # Attacker tries to access org_B's cache
    response = client.get(
        "/api/v1/cache/query",
        headers={
            "Authorization": f"Bearer {token_org_a}",
            "X-Org-Id": "org_B"  # ← Forged header
        },
        json={"query": "what is my revenue"}
    )
    
    # Should reject with 403
    assert response.status_code == 403
    assert "contradicts authenticated identity" in response.json()["detail"]
```

---

## Issue 2: Unauthenticated gRPC Server (CRITICAL)

### Vulnerability
**File:** `backend/src/main/java/com/moneyops/grpc/OrgContextServerInterceptor.java`

**Current Behavior:**
- gRPC server on port 50052 accepts any request
- No authentication interceptor exists
- Caller can supply arbitrary `x-org-id` and `x-user-id` metadata

**Attack Path:**
1. Attacker discovers gRPC endpoint (port scan or network inspection)
2. Attacker crafts `GetInvoicesRequest` with arbitrary `org_id`
3. No authentication challenges the request
4. Service returns victim's invoices

**Impact:** Complete backend data breach; arbitrary organization data access

### Fix: Add gRPC Authentication Interceptor

**New file:** `backend/src/main/java/com/moneyops/grpc/GrpcAuthInterceptor.java`

```java
package com.moneyops.grpc;

import io.grpc.*;
import net.devh.boot.grpc.server.interceptor.GrpcGlobalServerInterceptor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
@GrpcGlobalServerInterceptor
@org.springframework.core.annotation.Order(1)  // Run BEFORE OrgContextServerInterceptor
public class GrpcAuthInterceptor implements ServerInterceptor {

    static final Metadata.Key<String> SERVICE_TOKEN_KEY =
            Metadata.Key.of("x-service-token", Metadata.ASCII_STRING_MARSHALLER);

    @Value("${INTERNAL_SERVICE_TOKEN:#{null}}")
    private String expectedToken;

    @Override
    public <ReqT, RespT> ServerCall.Listener<ReqT> interceptCall(
            ServerCall<ReqT, RespT> call, Metadata headers,
            ServerCallHandler<ReqT, RespT> next) {

        String serviceToken = headers.get(SERVICE_TOKEN_KEY);

        if (expectedToken == null || expectedToken.isBlank()) {
            call.close(Status.INTERNAL.withDescription("Service token not configured"), new Metadata());
            return new ServerCall.Listener<>() {};
        }

        if (serviceToken == null || !serviceToken.equals(expectedToken)) {
            call.close(Status.UNAUTHENTICATED.withDescription("Invalid or missing service token"), new Metadata());
            return new ServerCall.Listener<>() {};
        }

        // Valid service token — proceed to OrgContextServerInterceptor
        return next.startCall(call, headers);
    }
}
```

**Update:** `backend/src/main/java/com/moneyops/grpc/OrgContextServerInterceptor.java`

Add annotation to ensure it runs AFTER authentication:
```java
@Component
@GrpcGlobalServerInterceptor
@org.springframework.core.annotation.Order(2)  // Run AFTER GrpcAuthInterceptor
public class OrgContextServerInterceptor implements ServerInterceptor {
    // existing code
}
```

### Additional Hardening: Service Methods Should Use OrgContext

**File:** `backend/src/main/java/com/moneyops/grpc/InvoiceGrpcService.java`

**Current (INSECURE):**
```java
public void getInvoices(GetInvoicesRequest request,
                        StreamObserver<GetInvoicesResponse> responseObserver) {
    List<InvoiceDto> invoices = invoiceService.getAllInvoices(request.getOrgId());  // ← TRUSTS REQUEST
```

**Fixed (SECURE):**
```java
public void getInvoices(GetInvoicesRequest request,
                        StreamObserver<GetInvoicesResponse> responseObserver) {
    // Get org from authenticated context, NOT from request
    String orgId = OrgContext.getOrgId();
    
    if (orgId == null || orgId.isBlank()) {
        responseObserver.onError(
            Status.UNAUTHENTICATED
                .withDescription("Organization context not set")
                .asException()
        );
        return;
    }
    
    // Use context org_id, ignore request.getOrgId()
    List<InvoiceDto> invoices = invoiceService.getAllInvoices(orgId);
    // ... rest of implementation
```

### Network Isolation (Defense in Depth)

**File:** `ai-gateway/app/grpc/server.py`

Bind gRPC server to localhost only if ai-gateway is the sole client:
```python
async def serve(port: int = 50052):
    server = grpc.aio.server()
    # ... add services ...
    server.add_insecure_port(f"127.0.0.1:{port}")  # ← Localhost only
    await server.start()
```

### Verification Test

```java
// backend/src/test/java/com/moneyops/grpc/GrpcAuthTest.java
@Test
void unauthenticatedGrpcCall_isRejected() {
    ManagedChannel channel = ManagedChannelBuilder
        .forAddress("localhost", 50052)
        .usePlaintext()
        .build();
    
    InvoiceServiceGrpc.InvoiceServiceBlockingStub stub = 
        InvoiceServiceGrpc.newBlockingStub(channel);
    
    // Call without service token
    GetInvoicesRequest request = GetInvoicesRequest.newBuilder()
        .setOrgId("victim-org-id")
        .build();
    
    StatusRuntimeException exception = assertThrows(
        StatusRuntimeException.class,
        () -> stub.getInvoices(request)
    );
    
    assertEquals(Status.UNAUTHENTICATED.getCode(), exception.getStatus().getCode());
}

@Test
void authenticatedGrpcCall_succeeds() {
    ManagedChannel channel = ManagedChannelBuilder
        .forAddress("localhost", 50052)
        .usePlaintext()
        .build();
    
    // Add service token metadata
    Metadata headers = new Metadata();
    headers.put(
        Metadata.Key.of("x-service-token", Metadata.ASCII_STRING_MARSHALLER),
        System.getenv("INTERNAL_SERVICE_TOKEN")
    );
    headers.put(
        Metadata.Key.of("x-org-id", Metadata.ASCII_STRING_MARSHALLER),
        "valid-org-id"
    );
    
    InvoiceServiceGrpc.InvoiceServiceBlockingStub stub = 
        InvoiceServiceGrpc.newBlockingStub(channel)
            .withInterceptors(MetadataUtils.newAttachHeadersInterceptor(headers));
    
    GetInvoicesRequest request = GetInvoicesRequest.newBuilder().build();
    GetInvoicesResponse response = stub.getInvoices(request);
    
    assertNotNull(response);
}
```

---

## Issue 3: Invalid Latency Benchmark Methodology (HIGH)

### Problem
**File:** `ai-gateway/tests/latency_benchmark_results.json`

**Claimed:** 96.75% mean latency reduction (2195.8ms → 71.3ms)

**Reality:** 
- Cold phase: 0% cache hits, 72% error rate, pure LLM latency
- Warm phase: 97% cache hits, 14% error rate, blended cache+LLM latency

**Comparison is invalid** because:
1. Cold mean = average of 56 LLM successes + 144 failed requests (excluded from stats)
2. Warm mean = average of 776 cache hits (~1ms) + 24 LLM fallbacks (~2000ms)
3. p95 comparison (3807ms → 0.9ms) compares LLM call to cache lookup

### Fix Option A: Retract Claims (Immediate)

Remove benchmark from:
- README.md
- Documentation
- Any marketing materials
- Resume or portfolio

Add disclaimer to `latency_benchmark_results.json`:
```json
{
  "_disclaimer": "This benchmark measures cache hit latency (~1ms) vs cold LLM latency (~2200ms) under artificial 97% hit rate. Production hit rates will be lower; actual latency reduction depends on workload repetition. The 96.75% improvement claim is not representative of production performance.",
  "cold": { ... },
  "warm": { ... }
}
```

### Fix Option B: Rewrite Benchmark (Recommended)

**New methodology:**
```python
# Phase 1: Cold LLM (skip_cache=True)
# → Measure pure LLM latency distribution
cold_llm_results = []

# Phase 2: Warm blended (skip_cache=False, same queries)
# → Measure cache hit rate and blended latency
warm_results = []

# Phase 3: Isolate warm LLM fallbacks (where _cached=False)
# → Compare to cold LLM (should be similar)
warm_llm_fallbacks = [r for r in warm_results if not r.cached]

# Report:
report = {
    "cold_llm": {
        "p50_ms": percentile(cold_llm_results, 50),
        "p95_ms": percentile(cold_llm_results, 95),
        "mean_ms": mean(cold_llm_results)
    },
    "warm_cache_hits": {
        "count": len([r for r in warm_results if r.cached]),
        "p50_ms": percentile([r.latency for r in warm_results if r.cached], 50),
        "p95_ms": percentile([r.latency for r in warm_results if r.cached], 95)
    },
    "warm_llm_fallbacks": {
        "count": len(warm_llm_fallbacks),
        "p50_ms": percentile([r.latency for r in warm_llm_fallbacks], 50),
        "p95_ms": percentile([r.latency for r in warm_llm_fallbacks], 95)
    },
    "hit_rate_pct": (len([r for r in warm_results if r.cached]) / len(warm_results)) * 100,
    "blended_latency_ms": mean([r.latency for r in warm_results]),
    "latency_savings_at_hit_rate": {
        "50%": calculate_savings(0.5),
        "70%": calculate_savings(0.7),
        "97%": calculate_savings(0.97)  # Current benchmark scenario
    }
}
```

### Valid Claims After Rewrite

**Can claim:**
- ✅ Cache hits complete in ~1ms (p50: 0.5ms, p95: 0.9ms)
- ✅ Cache hit rate for repeated queries: 97%
- ✅ Cache avoids ~2000ms Groq round-trip per hit
- ✅ Under 97% hit rate, blended latency is 71.3ms vs 2195.8ms baseline

**Cannot claim:**
- ❌ "96.75% latency reduction for LLM calls"
- ❌ "Production workload will be 96% faster"
- ❌ p95 comparison without context (LLM vs cache lookup are different operations)

---

## Implementation Priority

### Phase 1: Critical Security Fixes (MUST DO BEFORE ANY PRODUCTION DEPLOYMENT)
1. **Issue 1:** Implement JWT validation in ai-gateway (2-4 hours)
2. **Issue 2:** Add gRPC authentication interceptor + service method fixes (2-4 hours)
3. **Verification:** Run security tests for both fixes (1 hour)

**Total time:** ~1 working day

### Phase 2: Benchmark Correction (MUST DO BEFORE PORTFOLIO/RESUME CLAIMS)
1. **Issue 3:** Retract existing benchmark claims from documentation (30 minutes)
2. **Issue 3:** Rewrite benchmark with valid methodology (4-6 hours)
3. **Issue 3:** Re-run benchmark and update results (1 hour)

**Total time:** ~1 working day

---

## Post-Fix Verification Checklist

- [ ] Issue 1: Cross-org cache access test passes (attacker cannot access victim's cache)
- [ ] Issue 1: JWT expiry test passes (expired tokens are rejected)
- [ ] Issue 2: Unauthenticated gRPC call test passes (rejected with UNAUTHENTICATED)
- [ ] Issue 2: Authenticated gRPC call test passes (succeeds with valid service token)
- [ ] Issue 2: Service methods use OrgContext, not request fields
- [ ] Issue 3: Benchmark claims retracted from all public documentation
- [ ] Issue 3: New benchmark results published with valid methodology
- [ ] Backend tests: All 59 tests pass (currently passing)
- [ ] Backend security tests: AuthHeaderSpoofingTest passes (currently passing)
- [ ] No secrets leaked in git history (currently clean)
- [ ] .env files properly ignored (currently correct)

---

## Risk Assessment After Fixes

**If all fixes applied:**
- Task 1 (Migration): ✅ No blockers
- Task 2 (Cache): ✅ Secured with JWT validation
- Task 3 (gRPC): ✅ Secured with authentication interceptor
- Task 4 (Voice): ✅ No blockers
- Task 5 (Benchmark): ✅ Claims corrected
- Task 6 (Auth): ✅ No blockers
- Task 7 (Audit): ✅ No blockers

**Production Readiness:** ✅ READY after fixes + verification

---

**Document Owner:** AI Audit Agent  
**Last Updated:** 2026-11-22  
**Next Review:** After fixes implemented
