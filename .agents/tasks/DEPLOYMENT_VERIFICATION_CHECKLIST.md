# MoneyOps Production Deployment Verification Checklist

## Document Purpose

This checklist ensures all security remediations for CVE-2024-MONEYOPS-001 (AI Gateway X-Org-Id spoofing) and CVE-2024-MONEYOPS-002 (unauthenticated gRPC access) are properly deployed and validated before production release.

**Use this checklist**:
1. Before deploying to production
2. After any security configuration change
3. During security audits
4. As part of incident response validation

---

## Pre-Deployment Checklist

### 1. Code Verification

#### ✅ Security Implementations Present

- [ ] **AI Gateway JWT Middleware** exists at `ai-gateway/app/middleware/jwt_auth.py`
  - [ ] File is 308 lines (approximate)
  - [ ] Contains `jwt_auth_middleware` function
  - [ ] Uses PyJWT library for validation
  - [ ] Validates JWT signature with JWT_SECRET_KEY
  - [ ] Validates token expiration
  - [ ] Derives org_id from JWT claims only (never from headers)
  - [ ] Returns 401 for missing/invalid tokens

- [ ] **Backend gRPC Auth Interceptor** exists at `backend/src/main/java/com/moneyops/grpc/GrpcAuthInterceptor.java`
  - [ ] File is approximately 92 lines
  - [ ] Annotated with `@Order(1)`
  - [ ] Validates `x-service-token` metadata
  - [ ] Compares token with `INTERNAL_SERVICE_TOKEN` environment variable
  - [ ] Returns `UNAUTHENTICATED` status for missing/invalid tokens

- [ ] **Org Context Interceptor Order** correct at `backend/src/main/java/com/moneyops/grpc/OrgContextServerInterceptor.java`
  - [ ] Annotated with `@Order(2)` (must execute AFTER auth interceptor)

#### ✅ Middleware Registration Order

- [ ] **AI Gateway** `ai-gateway/app/main.py`:
  ```python
  app.middleware("http")(jwt_auth_middleware)  # MUST BE FIRST
  app.middleware("http")(create_org_context_middleware)  # MUST BE SECOND
  ```
  - [ ] JWT middleware is registered BEFORE org context middleware
  - [ ] No other middleware can execute before JWT validation

#### ✅ All gRPC Services Use OrgContext

Verify these files call `OrgContext.getOrgId()` at the start of every RPC method:

- [ ] `InvoiceGrpcService.java` - getInvoices, createInvoice, updateInvoice, deleteInvoice
- [ ] `TransactionGrpcService.java` - all RPC methods
- [ ] `BudgetGrpcService.java` - all RPC methods  
- [ ] `UserGrpcService.java` - all RPC methods
- [ ] `AnalyticsGrpcService.java` - all RPC methods
- [ ] Any other gRPC service files

**Verification command**:
```bash
cd backend/src/main/java/com/moneyops/grpc
grep -l "OrgContext.getOrgId()" *Service.java
# All service files should be listed
```

### 2. Configuration Verification

#### ✅ Environment Variables

- [ ] **.env file exists** at `MoneyOps/.env` (copied from `.env.example`)

- [ ] **JWT Secrets Match**:
  - [ ] `JWT_SECRET` is set (backend)
  - [ ] `JWT_SECRET_KEY` is set (ai-gateway)
  - [ ] Both values are IDENTICAL
  - [ ] Values are NOT default/example values
  - [ ] Secret is at least 32 characters (256 bits recommended)

**Verification command**:
```bash
# Check secrets match
JWT_SECRET=$(grep "^JWT_SECRET=" .env | cut -d= -f2)
JWT_SECRET_KEY=$(grep "^JWT_SECRET_KEY=" .env | cut -d= -f2)
if [ "$JWT_SECRET" = "$JWT_SECRET_KEY" ]; then
  echo "✅ JWT secrets match"
else
  echo "❌ JWT secrets DO NOT match"
fi
```

- [ ] **Service Token Set**:
  - [ ] `INTERNAL_SERVICE_TOKEN` is set
  - [ ] Value is NOT `moneyops-internal-ai-gateway-service-secret-2024` (default)
  - [ ] Value is at least 32 characters

**Verification command**:
```bash
SERVICE_TOKEN=$(grep "^INTERNAL_SERVICE_TOKEN=" .env | cut -d= -f2)
if [ "$SERVICE_TOKEN" = "moneyops-internal-ai-gateway-service-secret-2024" ]; then
  echo "❌ Service token is still default value - MUST ROTATE"
else
  echo "✅ Service token has been rotated"
fi
```

- [ ] **Database Configuration**:
  - [ ] `DATABASE_URL` set (PostgreSQL Neon)
  - [ ] `DB_USERNAME` set
  - [ ] `DB_PASSWORD` set
  - [ ] `MONGODB_URI` set (Atlas)

- [ ] **External Services**:
  - [ ] `GROQ_API_KEY` set
  - [ ] `ANTHROPIC_API_KEY` set
  - [ ] `LIVEKIT_URL` set
  - [ ] `LIVEKIT_API_KEY` set
  - [ ] `LIVEKIT_API_SECRET` set

- [ ] **Logging Configuration**:
  - [ ] `LOG_LEVEL=info` (or appropriate level for production)
  - [ ] `LOG_FORMAT=json` (for structured logging)

#### ✅ Dependencies

- [ ] **AI Gateway** `requirements.txt` includes:
  - [ ] `PyJWT>=2.8.0`

**Verification command**:
```bash
cd ai-gateway
grep "PyJWT" requirements.txt
# Should output: PyJWT>=2.8.0
```

### 3. Build Verification

#### ✅ Backend Compilation

```bash
cd backend
./gradlew clean build
```

- [ ] Build completes successfully: `BUILD SUCCESSFUL`
- [ ] No compilation errors
- [ ] No test failures

#### ✅ Backend Tests Pass

```bash
cd backend
./gradlew test --tests "com.moneyops.security.AuthHeaderSpoofingTest"
```

- [ ] All 9 tests pass:
  - [ ] `testMissingServiceToken()`
  - [ ] `testInvalidServiceToken()`
  - [ ] `testValidServiceToken()`
  - [ ] `testMissingOrgContext()`
  - [ ] `testValidOrgContext()`
  - [ ] `testMultipleOrgsIsolation()`
  - [ ] `testConcurrentRequests()`
  - [ ] `testTokenCaseSensitivity()`
  - [ ] `testEmptyServiceToken()`

**Expected output**: `BUILD SUCCESSFUL` with `9 tests completed, 9 passed`

---

## Deployment Checklist

### 4. Docker Deployment

#### ✅ Build Images

```bash
cd MoneyOps
docker-compose build
```

- [ ] All service images build successfully
- [ ] No build errors

#### ✅ Start Services

```bash
docker-compose up -d
```

- [ ] All containers start: `docker-compose ps` shows all services as "Up"

#### ✅ Health Checks Pass

```bash
# Backend
curl http://localhost:8000/actuator/health
# Expected: {"status":"UP"}

# AI Gateway
curl http://localhost:8005/api/v1/health
# Expected: {"status":"healthy"}

# Voice Service
curl http://localhost:8003/health/ready
# Expected: {"ready":true}
```

- [ ] Backend health check returns `UP`
- [ ] AI Gateway health check returns `healthy`
- [ ] Voice Service health check returns `ready`

### 5. Network Security Verification

#### ✅ Port Accessibility

**Publicly Accessible** (should be reachable):
- [ ] API Gateway: port 8002
- [ ] Frontend: port 3000

**Internal Only** (should NOT be publicly accessible):
- [ ] Backend HTTP: port 8000
- [ ] Backend gRPC: port 50051 ⚠️ **CRITICAL**
- [ ] AI Gateway HTTP: port 8005
- [ ] AI Gateway gRPC: port 50052 ⚠️ **CRITICAL**
- [ ] Redis: port 6379
- [ ] Kafka: port 9092

**Verification command** (from external network):
```bash
# These should FAIL
nc -zv <production-ip> 50051  # Backend gRPC - should timeout
nc -zv <production-ip> 50052  # AI Gateway gRPC - should timeout
```

---

## Security Testing Checklist

### 6. JWT Authentication Testing (AI Gateway)

#### ✅ Test 1: Missing Authorization Header (Expected: REJECT)

```bash
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Content-Type: application/json" \
  -v
```

- [ ] Response status: `401 Unauthorized`
- [ ] Response body: `{"detail":"Authorization header missing"}`
- [ ] Security log entry created

#### ✅ Test 2: Invalid JWT Token (Expected: REJECT)

```bash
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer invalid.token.here" \
  -H "Content-Type: application/json" \
  -v
```

- [ ] Response status: `401 Unauthorized`
- [ ] Response body: `{"detail":"Invalid token"}` or similar
- [ ] Security log entry created

#### ✅ Test 3: Malformed JWT (Expected: REJECT)

```bash
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer notajwt" \
  -H "Content-Type: application/json" \
  -v
```

- [ ] Response status: `401 Unauthorized`
- [ ] Security log entry created

#### ✅ Test 4: Valid JWT (Expected: ACCEPT)

**Generate valid JWT**:
```python
import jwt
import datetime

payload = {
    "user_id": "test_user_123",
    "org_id": "test_org_456",
    "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=1)
}
secret = "<your-JWT_SECRET_KEY>"
token = jwt.encode(payload, secret, algorithm="HS256")
print(token)
```

**Test**:
```bash
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer <generated-token>" \
  -H "Content-Type: application/json" \
  -v
```

- [ ] Response status: `200 OK`
- [ ] Response contains data for org_id from JWT (test_org_456)

#### ✅ Test 5: X-Org-Id Header Spoofing (Expected: IGNORED)

```bash
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer <valid-jwt-for-org-123>" \
  -H "X-Org-Id: org-456" \
  -H "Content-Type: application/json" \
  -v
```

- [ ] Response status: `200 OK`
- [ ] Response contains data for org-123 (from JWT), NOT org-456 (from header)
- [ ] **CRITICAL**: Verify org-456 data is NOT returned

### 7. gRPC Authentication Testing (Backend)

#### ✅ Test 1: Missing Service Token (Expected: REJECT)

```bash
grpcurl -plaintext localhost:50051 list
```

- [ ] Connection rejected or returns `UNAUTHENTICATED` error
- [ ] Backend logs show: `gRPC authentication failed: Invalid or missing service token`

#### ✅ Test 2: Invalid Service Token (Expected: REJECT)

```bash
grpcurl -plaintext \
  -H "x-service-token: wrong-token-value" \
  localhost:50051 list
```

- [ ] Returns `UNAUTHENTICATED` error
- [ ] Backend logs show: `gRPC authentication failed: Invalid or missing service token`

#### ✅ Test 3: Valid Service Token (Expected: ACCEPT)

```bash
SERVICE_TOKEN=$(grep "^INTERNAL_SERVICE_TOKEN=" .env | cut -d= -f2)
grpcurl -plaintext \
  -H "x-service-token: $SERVICE_TOKEN" \
  localhost:50051 list
```

- [ ] Returns list of gRPC services
- [ ] No authentication errors in logs

#### ✅ Test 4: gRPC Call Without Org Context (Expected: REJECT)

**Note**: This should be impossible if interceptor order is correct, but verify:

```bash
SERVICE_TOKEN=$(grep "^INTERNAL_SERVICE_TOKEN=" .env | cut -d= -f2)
grpcurl -plaintext \
  -H "x-service-token: $SERVICE_TOKEN" \
  -d '{}' \
  localhost:50051 moneyops.InvoiceService/GetInvoices
```

- [ ] If org context is missing: Returns `UNAUTHENTICATED` or `FAILED_PRECONDITION`
- [ ] Service logs: `Organization context not set`

### 8. Security Logging Verification

#### ✅ AI Gateway Logs

**Generate auth failure**:
```bash
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer invalid.token"
```

**Check logs**:
```bash
docker-compose logs ai-gateway | grep "jwt_validation_failed"
```

- [ ] Log entry contains `"event": "jwt_validation_failed"`
- [ ] Log format is JSON
- [ ] Log includes: `reason`, `path`, `method`, `ip`, `timestamp`

#### ✅ Backend gRPC Logs

**Generate auth failure**:
```bash
grpcurl -plaintext \
  -H "x-service-token: wrong-token" \
  localhost:50051 list
```

**Check logs**:
```bash
docker-compose logs backend | grep "gRPC authentication failed"
```

- [ ] Log entry contains: `gRPC authentication failed: Invalid or missing service token`
- [ ] Log includes: method, remote IP

### 9. Performance Validation

#### ✅ JWT Validation Performance

**Measure response time with valid JWT**:
```bash
time curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer <valid-jwt>" \
  -s -o /dev/null -w "%{time_total}\n"
```

- [ ] Response time < 500ms (including network overhead)
- [ ] JWT validation does not cause significant latency

#### ✅ gRPC Authentication Performance

**Measure gRPC call time with valid token**:
```bash
SERVICE_TOKEN=$(grep "^INTERNAL_SERVICE_TOKEN=" .env | cut -d= -f2)
time grpcurl -plaintext \
  -H "x-service-token: $SERVICE_TOKEN" \
  localhost:50051 list
```

- [ ] Response time < 100ms
- [ ] Authentication does not cause significant overhead

---

## Monitoring Setup Checklist

### 10. Log Collection Verification

- [ ] **AI Gateway logs** are collected:
  - [ ] stdout logs visible: `docker-compose logs ai-gateway`
  - [ ] File logs created: `logs/ai-gateway-runtime.log` exists
  - [ ] Log rotation configured

- [ ] **Backend logs** are collected:
  - [ ] stdout logs visible: `docker-compose logs backend`

- [ ] **Log aggregation configured** (if using ELK, CloudWatch, etc.):
  - [ ] Logs are being shipped to aggregation system
  - [ ] Logs are searchable in aggregation UI

### 11. Alert Configuration Verification

- [ ] **High JWT failure rate alert** configured (threshold: >10/min)
- [ ] **gRPC auth failure alert** configured (threshold: >5/min)
- [ ] **Org ID spoofing alert** configured (threshold: >0)
- [ ] **Alert channels tested** (email, Slack, PagerDuty, etc.)

**Test alert**:
```bash
# Generate 15 JWT failures to trigger alert
for i in {1..15}; do
  curl -X GET http://localhost:8005/api/v1/chat/history \
    -H "Authorization: Bearer invalid.token.$i" &
done
wait
```

- [ ] Alert triggered within 5 minutes
- [ ] Alert received on configured channel
- [ ] Alert includes relevant context (count, source IPs, timeframe)

---

## Final Security Validation

### 12. Security Posture Review

#### ✅ Authentication Mechanisms

- [ ] **JWT authentication** is enforced on all AI Gateway endpoints
- [ ] **gRPC service authentication** is enforced on all backend gRPC calls
- [ ] **No authentication bypass** paths exist

#### ✅ Authorization Mechanisms

- [ ] **Org-based data isolation** enforced via OrgContext
- [ ] **X-Org-Id headers** are never trusted without JWT validation
- [ ] **User identity** is derived from JWT only

#### ✅ Secret Management

- [ ] **All secrets rotated** from default/development values
- [ ] **JWT_SECRET** is strong (≥32 characters)
- [ ] **INTERNAL_SERVICE_TOKEN** is strong (≥32 characters)
- [ ] **Secrets not committed** to version control

**Verification command**:
```bash
# Check if .env is in .gitignore
grep "^\.env$" .gitignore
# Expected: .env

# Check git history for secrets
git log --all -p | grep -i "jwt_secret\|internal_service_token"
# Expected: No matches (or only .env.example)
```

#### ✅ Network Security

- [ ] **gRPC ports** (50051, 50052) are NOT publicly accessible
- [ ] **Internal services** (Redis, Kafka, MongoDB) are NOT publicly accessible
- [ ] **Firewall rules** configured correctly
- [ ] **TLS/SSL** configured for public endpoints (if production)

### 13. Compliance Verification

- [ ] **Audit logging** is enabled and working
- [ ] **Log retention** policy configured (90 days for security events)
- [ ] **Incident response** procedures documented
- [ ] **Security monitoring** dashboard operational

---

## Post-Deployment Checklist

### 14. Continuous Monitoring

#### ✅ First 24 Hours

- [ ] Monitor authentication failure rates
- [ ] Check for unexpected authentication patterns
- [ ] Review security event logs hourly
- [ ] Verify no service degradation due to auth overhead

#### ✅ First Week

- [ ] Review daily security reports
- [ ] Analyze authentication success rates
- [ ] Check alert accuracy (false positives/negatives)
- [ ] Tune alert thresholds if needed

#### ✅ First Month

- [ ] Conduct security audit
- [ ] Review incident response effectiveness
- [ ] Update security documentation
- [ ] Plan next secret rotation

---

## Rollback Checklist

### If Critical Issues Arise

#### ✅ Immediate Rollback

```bash
# Stop services
docker-compose down

# Revert to previous version
git checkout <previous-commit>

# Rebuild and restart
docker-compose build
docker-compose up -d
```

- [ ] Services restored to previous version
- [ ] Health checks pass
- [ ] Functionality verified

#### ✅ Post-Rollback Actions

- [ ] Document reason for rollback
- [ ] Analyze root cause of failure
- [ ] Update deployment checklist with lessons learned
- [ ] Plan remediation for next deployment attempt

---

## Sign-Off

### Deployment Approval

This checklist must be completed and signed off before production deployment.

**Security Engineer**: _______________________ Date: __________

**DevOps Engineer**: _______________________ Date: __________

**Engineering Manager**: _______________________ Date: __________

### Critical Items Verified

- [ ] All 9 backend auth tests pass
- [ ] JWT middleware is first in AI Gateway
- [ ] gRPC interceptor order is correct (Auth @Order(1), Context @Order(2))
- [ ] All secrets rotated from defaults
- [ ] gRPC ports NOT publicly accessible
- [ ] X-Org-Id spoofing protection verified
- [ ] Security monitoring operational

**Final Approval**: _______________________ Date: __________

---

## Document Maintenance

**Last Updated**: 2024-01-15  
**Version**: 1.0  
**Next Review**: 2024-02-15

**Update Triggers**:
- After any security vulnerability discovery
- After authentication mechanism changes
- Quarterly security review
- After incident response

---

## References

- **Security Report**: `.agents/tasks/PHASE5-FINAL-SECURITY-REPORT.md`
- **Deployment Guide**: `.agents/tasks/PRODUCTION_DEPLOYMENT_GUIDE.md`
- **Monitoring Guide**: `.agents/tasks/SECURITY_MONITORING_AND_ALERTING.md`
- **JWT Middleware**: `ai-gateway/app/middleware/jwt_auth.py`
- **gRPC Interceptor**: `backend/src/main/java/com/moneyops/grpc/GrpcAuthInterceptor.java`
