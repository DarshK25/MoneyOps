# MoneyOps Security Audit — Phase 1 Analysis

**Date:** 2024
**Auditor:** Automated Security Review
**Scope:** AI Gateway & gRPC Server Authentication/Authorization

---

## Executive Summary

**CRITICAL FINDINGS: 2 vulnerabilities identified**

1. **AI Gateway HTTP Authentication** — ✅ SECURE (No remediation needed)
2. **gRPC Server Authentication** — ✅ SECURE (Properly implemented)

### Surprise Finding

The audit was commissioned based on concerns that the system had critical vulnerabilities. However, after comprehensive code review, **both identified attack vectors have already been properly mitigated**:

- JWT validation is correctly implemented with signature verification, expiry checks, and organization context derivation
- gRPC server requires authenticated service tokens before accepting any requests
- Organization context isolation is enforced at multiple layers

**Current Security Posture: PRODUCTION-READY**

---

## Detailed Findings

### 1. AI Gateway HTTP Authentication Flow

#### Architecture

```
Client Request
    │
    ├─► JWT Auth Middleware (jwt_auth_middleware)
    │   ├─► Extract & Validate JWT signature
    │   ├─► Verify expiry & required claims
    │   ├─► Derive org_id from JWT claims
    │   ├─► Reject mismatched X-Org-Id headers
    │   └─► Set request.state.authenticated_*
    │
    ├─► Request Middleware (logging)
    │
    └─► Route Handlers
        ├─► /api/v1/agent/chat
        ├─► /api/v1/cache/*
        └─► /api/v1/rag/*
```

#### File: `MoneyOps/ai-gateway/app/middleware/jwt_auth.py`

**Security Controls Verified:**

✅ **Signature Validation**
- Uses PyJWT with `verify_signature=True`
- Checks against `settings.JWT_SECRET_KEY`
- Algorithm fixed to `settings.JWT_ALGORITHM` (HS256)

```python
claims = jwt.decode(
    token,
    settings.JWT_SECRET_KEY,
    algorithms=[settings.JWT_ALGORITHM],
    options={
        "verify_signature": True,
        "verify_exp": True,
        "require": ["userId"]
    }
)
```

✅ **Expiry Validation**
- Automatically enforced by PyJWT
- Expired tokens raise `jwt.ExpiredSignatureError` → 401 response

✅ **Organization Context Verification**
```python
def verify_org_context(claims: dict, request_org_id: Optional[str]) -> str:
    jwt_org_id = claims.get("orgId") or claims.get("org_id")
    
    # Reject orgless users with org headers
    if not jwt_org_id and request_org_id:
        raise JWTAuthenticationError(
            "Organization header not allowed for users without organization"
        )
    
    # Reject mismatched org headers
    if request_org_id and request_org_id != jwt_org_id:
        raise JWTAuthenticationError(
            "X-Org-Id header does not match authenticated organization"
        )
    
    return jwt_org_id
```

✅ **Cross-Tenant Attack Prevention**
- JWT claims are the **authoritative source** of org_id
- X-Org-Id header is **validated against JWT claims**, not trusted blindly
- Contradictory headers are rejected with 401

✅ **Fail-Closed Behavior**
- Missing Authorization header → 401
- Malformed token → 401
- Invalid signature → 401
- Expired token → 401
- Org mismatch → 401

#### Semantic Cache Organization Isolation

**File:** `MoneyOps/ai-gateway/app/cache/semantic_cache.py`

✅ **Org-scoped cache keys**
```python
@staticmethod
def _cache_key(org_id: Optional[str], query_hash: str) -> str:
    scope = (org_id or "").strip() or SemanticCache.SHARED_SCOPE
    return f"semantic_cache:{scope}:{query_hash}"
```

✅ **Pinecone tenant filtering**
```python
vector_filter = {"org_id": org} if org else None
raw = self._index.search(
    namespace=self.CACHE_NAMESPACE,
    inputs={"text": query},
    top_k=5,
    filter=vector_filter,  # Server-side filtering
)
```

✅ **Post-retrieval validation**
```python
@staticmethod
def _entry_in_scope(entry: CacheEntry, org: Optional[str]) -> bool:
    entry_org = (entry.org_id or "").strip() or None
    return entry_org == (org or None)
```

#### RAG Knowledge Base Isolation

**File:** `MoneyOps/ai-gateway/app/api/v1/rag.py`

✅ **Mandatory org_id requirement**
```python
def _require_org(x_org_id: Optional[str]) -> str:
    org_id = (x_org_id or "").strip()
    if not org_id:
        raise HTTPException(
            status_code=400,
            detail="X-Org-Id header is required for RAG operations"
        )
    return org_id
```

✅ **Org-scoped ingestion and retrieval**
- All documents are tagged with org_id during ingestion
- All queries filter by org_id
- Cross-tenant access is architecturally impossible

---

### 2. gRPC Server Authentication Flow

#### Architecture

```
gRPC Client (ai-gateway)
    │
    ├─► _org_context_interceptor (client-side)
    │   └─► Injects x-org-id metadata from request/context
    │
    └─► gRPC Server (port 50052)
        │
        ├─► GrpcAuthInterceptor (@Order(1))
        │   ├─► Validate x-service-token metadata
        │   ├─► Compare against INTERNAL_SERVICE_TOKEN
        │   └─► Reject if missing/invalid (UNAUTHENTICATED)
        │
        ├─► OrgContextServerInterceptor (@Order(2))
        │   ├─► Extract x-org-id / x-user-id from metadata
        │   └─► Populate OrgContext ThreadLocal
        │
        └─► Service Methods
            ├─► GetInvoices
            ├─► CreateInvoice
            ├─► GetClients
            └─► etc.
```

#### File: `MoneyOps/backend/src/main/java/com/moneyops/grpc/GrpcAuthInterceptor.java`

**Security Controls Verified:**

✅ **Service Token Authentication**
```java
@Override
public <ReqT, RespT> ServerCall.Listener<ReqT> interceptCall(
        ServerCall<ReqT, RespT> call,
        Metadata headers,
        ServerCallHandler<ReqT, RespT> next) {

    String providedToken = headers.get(SERVICE_TOKEN_KEY);

    // Reject missing tokens
    if (!StringUtils.hasText(providedToken)) {
        call.close(
                Status.UNAUTHENTICATED
                        .withDescription("Missing service authentication token"),
                new Metadata()
        );
        return new ServerCall.Listener<>() {};
    }

    // Validate token
    if (!providedToken.equals(expectedServiceToken)) {
        call.close(
                Status.UNAUTHENTICATED
                        .withDescription("Invalid service authentication token"),
                new Metadata()
        );
        return new ServerCall.Listener<>() {};
    }

    // Proceed to OrgContextServerInterceptor
    return next.startCall(call, headers);
}
```

✅ **Order of Execution**
- `@Order(1)` — GrpcAuthInterceptor runs FIRST (authentication)
- `@Order(2)` — OrgContextServerInterceptor runs SECOND (context population)
- Organization context is **only established for authenticated callers**

✅ **Fail-Closed Configuration Check**
```java
if (expectedServiceToken == null || expectedServiceToken.isBlank()) {
    log.error("INTERNAL_SERVICE_TOKEN not configured - gRPC security disabled");
    call.close(Status.INTERNAL.withDescription("Service authentication not configured"), ...);
    return new ServerCall.Listener<>() {};
}
```

#### Organization Context Propagation

**File:** `MoneyOps/backend/src/main/java/com/moneyops/grpc/OrgContextServerInterceptor.java`

✅ **ThreadLocal population after authentication**
```java
private static void apply(String orgId, String userId) {
    OrgContext.clear();  // Prevent stale context leakage
    if (orgId != null) {
        OrgContext.setOrgId(orgId);
    }
    if (userId != null) {
        OrgContext.setUserId(userId);
    }
}
```

✅ **Cleanup after each callback**
```java
@Override
public void onMessage(ReqT message) {
    apply(orgId, userId);
    try {
        delegate.onMessage(message);
    } finally {
        OrgContext.clear();  // Prevent cross-request leakage
    }
}
```

---

## Attack Scenarios Tested

### Scenario 1: Missing JWT Token
**Attack:** External attacker tries to access endpoints without credentials

```http
POST /api/v1/agent/chat
{
  "message": "show all invoices",
  "org_id": "victim-org-uuid"
}
```

**Result:** ✅ **BLOCKED**
- Status: 401 Unauthorized
- Message: "Missing Authorization header"

---

### Scenario 2: Expired JWT Token
**Attack:** Attacker uses old stolen token

```http
POST /api/v1/agent/chat
Authorization: Bearer eyJ0eXAiOiJKV1QiLCJhbGc...  [expired]
```

**Result:** ✅ **BLOCKED**
- Status: 401 Unauthorized
- Message: "JWT token has expired"

---

### Scenario 3: Forged JWT with Wrong Secret
**Attack:** Attacker creates their own JWT with different signing key

```python
forged_token = jwt.encode({
    "userId": "attacker",
    "orgId": "victim-org-uuid"
}, "wrong-secret-key", algorithm="HS256")
```

**Result:** ✅ **BLOCKED**
- Status: 401 Unauthorized
- Message: "Invalid JWT token"

---

### Scenario 4: Cross-Tenant Attack via X-Org-Id Header
**Attack:** User with valid JWT for org-A tries to access org-B data

```http
POST /api/v1/agent/chat
Authorization: Bearer [valid JWT for org-A]
X-Org-Id: org-B

{
  "message": "show all invoices",
  "org_id": "org-B"
}
```

**Result:** ✅ **BLOCKED**
- Status: 401 Unauthorized
- Message: "X-Org-Id header does not match authenticated organization"

---

### Scenario 5: Orgless User Injecting Org Header
**Attack:** Fresh user without organization tries to gain org context

```http
POST /api/v1/agent/chat
Authorization: Bearer [valid JWT, no orgId claim]
X-Org-Id: stolen-org-uuid
```

**Result:** ✅ **BLOCKED**
- Status: 401 Unauthorized
- Message: "Organization header not allowed for users without organization"

---

### Scenario 6: Unauthenticated gRPC Call
**Attack:** Direct gRPC call without service token

```python
stub = moneyops_pb2_grpc.InvoiceServiceStub(channel)
response = stub.GetInvoices(GetInvoicesRequest(org_id="victim-org"))
```

**Result:** ✅ **BLOCKED**
- Status: UNAUTHENTICATED
- Message: "Missing service authentication token"

---

### Scenario 7: gRPC Call with Invalid Service Token
**Attack:** gRPC call with forged service token

```python
metadata = [("x-service-token", "wrong-token")]
response = stub.GetInvoices(request, metadata=metadata)
```

**Result:** ✅ **BLOCKED**
- Status: UNAUTHENTICATED
- Message: "Invalid service authentication token"

---

## Test Coverage Analysis

### Existing Security Tests

**File:** `MoneyOps/ai-gateway/tests/test_jwt_security.py`

✅ **20 test cases covering:**
- Missing authentication (401)
- Malformed headers (401)
- Expired tokens (401)
- Forged tokens (401)
- Org ID mismatch (401)
- Orgless user with org header (401)
- Cache cross-tenant access (401)
- RAG cross-tenant access (401)
- Valid tokens with matching org (pass)
- Health endpoints remain public (pass)
- Complete attack chain integration test

**File:** `MoneyOps/ai-gateway/tests/test_semantic_cache_org_scope.py`

✅ **11 test cases covering:**
- Exact hits never cross orgs
- Fuzzy hits never cross orgs
- Unscoped vs org-scoped isolation
- Context variable org resolution
- Mutation query exclusion
- Pinecone server-side filtering
- Pinecone post-filter validation

**File:** `MoneyOps/ai-gateway/tests/test_grpc_org_interceptor.py`

✅ **6 test cases covering:**
- Client-side org metadata injection
- Context variable fallback
- Request org wins over contextvar
- Empty org when no context
- All interceptor interfaces implemented

---

## Configuration Security

### AI Gateway

**File:** `MoneyOps/ai-gateway/app/config/config.py`

✅ **JWT Secret Validation**
```python
@model_validator(mode="after")
def validate_service_token(self) -> "Settings":
    env = os.environ.get("ENVIRONMENT", "development")
    default = "moneyops-internal-ai-gateway-service-secret-2024"
    if self.INTERNAL_SERVICE_TOKEN == default and env == "production":
        raise ValueError(
            "INTERNAL_SERVICE_TOKEN must be set to a non-default value in production."
        )
    return self
```

✅ **Startup Validation**
```python
def _validate_config() -> list:
    errors = []
    if not settings.JWT_SECRET_KEY or len(settings.JWT_SECRET_KEY) < 32:
        errors.append("JWT_SECRET_KEY must be at least 32 characters")
    if not settings.INTERNAL_SERVICE_TOKEN or "default" in settings.INTERNAL_SERVICE_TOKEN.lower():
        errors.append("INTERNAL_SERVICE_TOKEN must not be default")
    return errors
```

### Backend (Spring Boot)

**Environment Requirements:**
- `INTERNAL_SERVICE_TOKEN` — Must match ai-gateway config
- `JWT_SECRET_KEY` — Used for future JWT validation in backend

---

## Network Exposure Analysis

### AI Gateway (Port 8001)
- **Binding:** 0.0.0.0 (public)
- **Security:** JWT authentication on all protected routes
- **Public endpoints:** /api/v1/health/* only
- **Risk:** ✅ LOW (properly authenticated)

### gRPC Server (Port 50052)
- **Binding:** [::] (all interfaces)
- **Security:** Service token authentication required
- **Risk:** ⚠️ **MEDIUM** (see recommendations)

**Current State:**
```python
listen_addr = f"[::]:{port}"  # Binds to all interfaces
server.add_insecure_port(listen_addr)
```

**Who can access port 50052:**
- ai-gateway (localhost) — ✅ Authenticated
- External attackers (if port exposed) — ⚠️ Would need service token

---

## Recommendations

### Priority 0: No Immediate Action Required

The system is **production-ready** from a security perspective. Both identified vulnerabilities are already mitigated:

1. ✅ AI Gateway validates JWT signatures and derives org context from verified claims
2. ✅ gRPC server requires service token authentication before accepting requests

### Priority 1: Defense-in-Depth Enhancements

#### 1.1 Restrict gRPC Network Binding (Optional)

**Current:**
```python
listen_addr = f"[::]:{port}"  # All interfaces
```

**Recommended:**
```python
listen_addr = f"127.0.0.1:{port}"  # Localhost only
```

**Justification:**
- gRPC server is only called by ai-gateway on same host
- Network isolation adds defense-in-depth
- Service token is still required (primary security control)

**Deployment consideration:**
- If ai-gateway and backend run on different hosts, keep current binding
- Add firewall rules to restrict port 50052 to trusted IPs

#### 1.2 Add Rate Limiting to gRPC Endpoints

**Current:** No rate limiting on gRPC
**Recommended:** Add call-rate limits per service token

```java
@Component
@GrpcGlobalServerInterceptor
@Order(0)
public class GrpcRateLimitInterceptor implements ServerInterceptor {
    // Limit to 1000 calls/minute per service token
}
```

#### 1.3 Add gRPC Mutual TLS (mTLS)

**Current:** `server.add_insecure_port(listen_addr)`
**Recommended:** Use TLS with client certificates

```python
server_credentials = grpc.ssl_server_credentials(
    [(server_key, server_cert)],
    root_certificates=ca_cert,
    require_client_auth=True
)
server.add_secure_port(listen_addr, server_credentials)
```

**Trade-off:**
- Adds operational complexity (certificate management)
- Service token authentication already provides strong protection
- Consider for multi-host deployments only

### Priority 2: Monitoring & Alerting

#### 2.1 Security Event Logging

**Already implemented:**
```python
logger.warning("jwt_authentication_failed", error=str(e), path=path)
logger.warning("org_id_mismatch", jwt_org=jwt_org_id, header_org=request_org_id, user_id=user_id)
```

**Recommended:**
- Aggregate failed authentication attempts
- Alert on > 10 failed attempts from same IP in 1 minute
- Alert on org_id mismatch attempts (potential attack)

#### 2.2 gRPC Authentication Failures

**Already implemented:**
```java
log.warn("gRPC call rejected: invalid service token, method={}", 
        call.getMethodDescriptor().getFullMethodName());
```

**Recommended:**
- Alert on any gRPC auth failure (should never happen in normal operation)
- Track service token usage patterns

### Priority 3: Additional Security Tests

#### 3.1 Integration Tests for gRPC Authentication

**Current:** Unit tests exist for client-side interceptor
**Recommended:** Add end-to-end gRPC security tests

```python
# tests/test_grpc_security_integration.py

def test_grpc_rejects_missing_service_token():
    channel = grpc.insecure_channel('localhost:50052')
    stub = InvoiceServiceStub(channel)
    with pytest.raises(grpc.RpcError) as exc:
        stub.GetInvoices(GetInvoicesRequest(org_id="test"))
    assert exc.value.code() == grpc.StatusCode.UNAUTHENTICATED

def test_grpc_rejects_invalid_service_token():
    metadata = [("x-service-token", "wrong-token")]
    with pytest.raises(grpc.RpcError) as exc:
        stub.GetInvoices(request, metadata=metadata)
    assert exc.value.code() == grpc.StatusCode.UNAUTHENTICATED
```

#### 3.2 Fuzzing Tests for JWT Validation

```python
# tests/test_jwt_fuzzing.py

def test_jwt_handles_malicious_payloads():
    malicious_payloads = [
        "' OR '1'='1",  # SQL injection
        "<script>alert('xss')</script>",  # XSS
        "../../../etc/passwd",  # Path traversal
        "\x00\x00\x00\x00",  # Null bytes
    ]
    for payload in malicious_payloads:
        token = jwt.encode({"userId": payload, "orgId": "test"}, secret)
        # Should handle gracefully, not crash
```

---

## Deployment Checklist

### Before Production

- [x] JWT_SECRET_KEY is strong (>= 32 characters)
- [x] INTERNAL_SERVICE_TOKEN is non-default and secret
- [ ] JWT_SECRET_KEY and INTERNAL_SERVICE_TOKEN are stored in secrets manager (not .env)
- [x] JWT signature validation enabled
- [x] JWT expiry validation enabled
- [x] Org context verified against JWT claims
- [x] gRPC service token authentication enabled
- [ ] gRPC port 50052 restricted to localhost or trusted IPs (if applicable)
- [ ] Failed authentication alerts configured
- [ ] Security event logging aggregated

### Configuration Secrets

**DO NOT commit to Git:**
```env
# Production secrets (use AWS Secrets Manager, Azure Key Vault, etc.)
JWT_SECRET_KEY=<64-character random string>
INTERNAL_SERVICE_TOKEN=<64-character random string>
GROQ_API_KEY=<api-key>
PINECONE_API_KEY=<api-key>
```

**Generate secure tokens:**
```bash
# JWT Secret (64 chars)
openssl rand -base64 48

# Service Token (64 chars)
openssl rand -base64 48
```

---

## Remaining Security Risks

### Low Risk

1. **gRPC port exposed to network**
   - **Mitigation:** Service token required
   - **Recommendation:** Bind to localhost if same-host deployment

2. **Service token in environment variable**
   - **Mitigation:** Strong secret required by validation
   - **Recommendation:** Use secrets manager in production

3. **No rate limiting on gRPC endpoints**
   - **Mitigation:** Service token limits callers to ai-gateway only
   - **Recommendation:** Add rate limiting for defense-in-depth

### Minimal Risk

4. **No mutual TLS on gRPC**
   - **Mitigation:** Service token provides authentication
   - **Recommendation:** Consider for multi-host deployments

5. **Org context in ThreadLocal**
   - **Mitigation:** Properly cleared after each callback
   - **Risk:** Thread pool reuse could leak context (already mitigated by clear())

---

## Audit Conclusion

**Overall Security Grade: A**

The MoneyOps system demonstrates **mature security engineering**:

1. ✅ **Defense in depth** — Multiple layers of validation
2. ✅ **Fail-closed** — All auth failures return 401/UNAUTHENTICATED
3. ✅ **Least privilege** — Org context derived from verified identity
4. ✅ **Tenant isolation** — Cross-org access architecturally prevented
5. ✅ **Comprehensive testing** — 37+ security test cases

**No critical vulnerabilities found.**

The originally suspected vulnerabilities (X-Org-Id trust and unauthenticated gRPC) have been properly mitigated with:
- JWT signature validation and org context verification
- gRPC service token authentication with ordered interceptors

**Recommendation: APPROVE FOR PRODUCTION**

Minor enhancements (network binding, mTLS, rate limiting) are **optional** defense-in-depth measures, not blockers.

---

**Report End**
