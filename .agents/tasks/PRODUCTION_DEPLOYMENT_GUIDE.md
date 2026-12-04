# MoneyOps Production Deployment Guide

## Overview

This guide provides step-by-step instructions for deploying MoneyOps to production with the security fixes implemented for:
- JWT authentication in AI Gateway (CVE-2024-MONEYOPS-001)
- gRPC service authentication (CVE-2024-MONEYOPS-002)

**Critical:** This guide assumes you have already reviewed and approved the security remediations documented in `PHASE5-FINAL-SECURITY-REPORT.md`.

---

## Pre-Deployment Checklist

### 1. Environment Preparation

#### Required Secrets (MUST be rotated from development values)

```bash
# JWT Secret - MUST match between backend and ai-gateway
JWT_SECRET=<generate-strong-secret-256-bits>
JWT_SECRET_KEY=<same-as-JWT_SECRET>

# Service Authentication Token
INTERNAL_SERVICE_TOKEN=<generate-strong-token>
# DO NOT use default: moneyops-internal-ai-gateway-service-secret-2024

# External Services
GROQ_API_KEY=<production-key>
ANTHROPIC_API_KEY=<production-key>
LIVEKIT_URL=<production-url>
LIVEKIT_API_KEY=<production-key>
LIVEKIT_API_SECRET=<production-secret>

# Database Credentials
DATABASE_URL=<neon-postgres-url>
DB_USERNAME=<postgres-user>
DB_PASSWORD=<postgres-password>
MONGODB_URI=<atlas-mongodb-uri>

# Redis
REDIS_HOST=<production-redis-host>
REDIS_PORT=6379
```

#### Generate Strong Secrets

```bash
# JWT Secret (256-bit)
openssl rand -base64 32

# Service Token (256-bit)
openssl rand -hex 32
```

### 2. Infrastructure Components

#### Service Architecture

| Service | Port | Health Endpoint | Purpose |
|---------|------|----------------|---------|
| Backend | 8000 | `/actuator/health` | Java Spring Boot, gRPC server on 50051 |
| AI Gateway | 8005 | `/api/v1/health` | Python FastAPI, gRPC server on 50052 |
| API Gateway | 8002 | - | Spring Cloud Gateway routing |
| Voice Service | 8003 | `/health/ready` | LiveKit integration |
| Frontend | 3000 | - | React/Vite (5173 in dev) |
| Email Worker | - | - | Background job processor |
| Notification Worker | - | - | Background job processor |

#### External Dependencies

- **PostgreSQL**: Neon (managed, external)
- **MongoDB**: Atlas (managed, external)
- **Redis**: Port 6379 (caching, session storage)
- **Kafka**: Port 9092 (event streaming)
- **Zookeeper**: Port 2181 (Kafka coordination)

### 3. Docker Compose Configuration

#### Verified Services (from docker-compose.yml)

```yaml
services:
  - redis
  - kafka
  - zookeeper
  - backend
  - api-gateway
  - ai-gateway
  - voice-service
  - frontend
  - email-worker
  - notification-worker
```

#### Network Configuration

All services run on `moneyops-network` bridge network. Ensure firewall rules allow:
- Internal service-to-service communication
- External access only to API Gateway (8002) and Frontend (3000)
- **BLOCK external access to**: Backend gRPC (50051), AI Gateway gRPC (50052)

---

## Deployment Steps

### Phase 1: Pre-Deployment Validation

#### 1.1 Verify Code Compilation

```bash
# Backend - Java Spring Boot
cd backend
./gradlew clean build
# Expected: BUILD SUCCESSFUL
```

#### 1.2 Verify Security Tests Pass

```bash
# Backend gRPC authentication tests
cd backend
./gradlew test --tests "com.moneyops.security.AuthHeaderSpoofingTest"
# Expected: 9/9 tests passing
```

#### 1.3 Verify Dependencies

```bash
# AI Gateway - Python
cd ai-gateway
pip install -r requirements.txt
# Verify PyJWT>=2.8.0 is installed

# Check for security vulnerabilities
pip check
```

### Phase 2: Environment Configuration

#### 2.1 Create Production .env File

**Location**: `MoneyOps/.env` (root directory)

**Base from**: `.env.example`

**Critical Modifications**:

```bash
# Environment
NODE_ENV=production
ENVIRONMENT=production

# Logging
LOG_LEVEL=info
LOG_FORMAT=json

# JWT Configuration (MUST MATCH)
JWT_SECRET=<your-production-secret>
JWT_SECRET_KEY=<same-as-JWT_SECRET>
JWT_ALGORITHM=HS256
JWT_EXPIRY_HOURS=24

# Service Authentication
INTERNAL_SERVICE_TOKEN=<your-production-token>

# Database - Neon PostgreSQL
DATABASE_URL=postgresql://<username>:<password>@<neon-host>/<database>?sslmode=require
DB_USERNAME=<postgres-username>
DB_PASSWORD=<postgres-password>
DB_HOST=<neon-hostname>
DB_PORT=5432
DB_NAME=<database-name>

# MongoDB Atlas
MONGODB_URI=mongodb+srv://<username>:<password>@<cluster>.mongodb.net/<database>?retryWrites=true&w=majority

# Redis
REDIS_HOST=<production-redis>
REDIS_PORT=6379

# AI Services
GROQ_API_KEY=<production-key>
ANTHROPIC_API_KEY=<production-key>

# LiveKit
LIVEKIT_URL=<production-url>
LIVEKIT_API_KEY=<production-key>
LIVEKIT_API_SECRET=<production-secret>

# Kafka
KAFKA_BOOTSTRAP_SERVERS=kafka:9092
```

#### 2.2 Validate Environment Variables

```bash
# Check all required variables are set
cd MoneyOps
powershell -Command "Get-Content .env | Select-String -Pattern '^[A-Z_]+=' | ForEach-Object { $_.Line.Split('=')[0] }"

# Verify no placeholder values remain
powershell -Command "Get-Content .env | Select-String -Pattern '<|>|your-|example-|change-me'"
# Expected: No matches
```

### Phase 3: Security Configuration Validation

#### 3.1 Verify JWT Middleware Registration

**File**: `ai-gateway/app/main.py`

```python
# MUST be registered FIRST (before all other middleware)
app.middleware("http")(jwt_auth_middleware)
```

**Verification**:

```bash
cd ai-gateway
grep -A 5 "jwt_auth_middleware" app/main.py
# Confirm it's registered before create_org_context_middleware
```

#### 3.2 Verify gRPC Interceptor Order

**File**: `backend/src/main/java/com/moneyops/grpc/GrpcAuthInterceptor.java`

```java
@Order(1)  // MUST execute before OrgContextServerInterceptor
public class GrpcAuthInterceptor implements ServerInterceptor
```

**File**: `backend/src/main/java/com/moneyops/grpc/OrgContextServerInterceptor.java`

```java
@Order(2)  // MUST execute after GrpcAuthInterceptor
public class OrgContextServerInterceptor implements ServerInterceptor
```

**Verification**:

```bash
cd backend
grep -n "@Order" src/main/java/com/moneyops/grpc/*Interceptor.java
# Expected: GrpcAuthInterceptor @Order(1), OrgContextServerInterceptor @Order(2)
```

#### 3.3 Verify Service Uses OrgContext

**Files**: All gRPC service implementations

```java
// Example: InvoiceGrpcService.java
String orgId = OrgContext.getOrgId();
if (orgId == null) {
    responseObserver.onError(Status.UNAUTHENTICATED
        .withDescription("Organization context not set")
        .asRuntimeException());
    return;
}
```

**Verification**:

```bash
cd backend/src/main/java/com/moneyops/grpc
grep -l "OrgContext.getOrgId()" *Service.java
# Expected: All service files listed
```

### Phase 4: Build and Deploy

#### 4.1 Build Docker Images

```bash
cd MoneyOps

# Build all services
docker-compose build

# Verify images created
docker images | grep moneyops
```

#### 4.2 Deploy Services

```bash
# Start all services
docker-compose up -d

# Verify all containers running
docker-compose ps
# Expected: All services in "Up" state
```

#### 4.3 Verify Service Health

```bash
# Backend health check
curl http://localhost:8000/actuator/health
# Expected: {"status":"UP"}

# AI Gateway health check
curl http://localhost:8005/api/v1/health
# Expected: {"status":"healthy"}

# Voice Service health check
curl http://localhost:8003/health/ready
# Expected: {"ready":true}
```

### Phase 5: Security Validation

#### 5.1 Test JWT Authentication (AI Gateway)

**Test 1: Reject missing JWT**

```bash
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Content-Type: application/json"
# Expected: 401 Unauthorized
# Response: {"detail":"Authorization header missing"}
```

**Test 2: Reject invalid JWT**

```bash
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer invalid.token.here" \
  -H "Content-Type: application/json"
# Expected: 401 Unauthorized
# Response: {"detail":"Invalid token"}
```

**Test 3: Accept valid JWT**

```bash
# Generate valid JWT (use your production JWT_SECRET)
# Then test:
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer <valid-jwt>" \
  -H "Content-Type: application/json"
# Expected: 200 OK with chat history
```

#### 5.2 Test gRPC Authentication (Backend)

**Test 1: Reject missing service token**

```bash
# Use grpcurl to test
grpcurl -plaintext localhost:50051 list
# Expected: Connection rejected or authentication error
```

**Test 2: Reject invalid service token**

```bash
grpcurl -plaintext \
  -H "x-service-token: invalid-token" \
  localhost:50051 list
# Expected: UNAUTHENTICATED error
```

**Test 3: Accept valid service token**

```bash
grpcurl -plaintext \
  -H "x-service-token: <your-INTERNAL_SERVICE_TOKEN>" \
  localhost:50051 list
# Expected: List of available gRPC services
```

#### 5.3 Test X-Org-Id Header Spoofing Protection

**Test: Verify X-Org-Id headers are ignored**

```bash
# Attempt to spoof org ID
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer <valid-jwt-for-org-123>" \
  -H "X-Org-Id: org-456" \
  -H "Content-Type: application/json"
# Expected: Response should contain data for org-123 (from JWT), NOT org-456
```

### Phase 6: Monitoring Setup

#### 6.1 Verify Logging Configuration

**AI Gateway** (`ai-gateway/app/main.py`):

```python
# Structlog JSON logging enabled
# Output: stdout + logs/ai-gateway-runtime.log
```

**Backend** (Spring Boot Actuator):

```yaml
# application.properties or application.yml
logging.level.root=INFO
logging.pattern.console=%d{ISO8601} %-5level [%thread] %logger{36} - %msg%n
```

#### 6.2 Test Security Event Logging

**Generate authentication failures**:

```bash
# AI Gateway - Invalid JWT
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer invalid.token"

# Check logs
docker-compose logs ai-gateway | grep "JWT validation failed"
```

**Expected log entry** (AI Gateway):

```json
{
  "event": "jwt_validation_failed",
  "reason": "Invalid token",
  "path": "/api/v1/chat/history",
  "timestamp": "2024-01-15T10:30:45Z",
  "level": "warning"
}
```

**Expected log entry** (Backend gRPC):

```
2024-01-15 10:30:45 WARN  [grpc-default-executor-0] c.m.grpc.GrpcAuthInterceptor - gRPC authentication failed: Invalid or missing service token
```

---

## Post-Deployment Verification

### Security Checklist

- [ ] JWT_SECRET and JWT_SECRET_KEY match between backend and ai-gateway
- [ ] INTERNAL_SERVICE_TOKEN is NOT the default value
- [ ] All secrets are rotated from development values
- [ ] Backend gRPC port 50051 is NOT publicly accessible
- [ ] AI Gateway gRPC port 50052 is NOT publicly accessible
- [ ] Only API Gateway (8002) and Frontend (3000) are publicly accessible
- [ ] JWT middleware is registered FIRST in AI Gateway
- [ ] gRPC interceptor order is correct (Auth @Order(1), Context @Order(2))
- [ ] All gRPC services use OrgContext.getOrgId()
- [ ] Health checks return success for all services
- [ ] Authentication tests pass (JWT rejection, gRPC rejection)
- [ ] X-Org-Id header spoofing is prevented
- [ ] Security event logging is working
- [ ] All 9 backend auth tests pass

### Performance Validation

```bash
# Check container resource usage
docker stats --no-stream

# Check database connections
# PostgreSQL
psql $DATABASE_URL -c "SELECT count(*) FROM pg_stat_activity;"

# Check Redis connections
redis-cli -h $REDIS_HOST info clients
```

### Rollback Plan

**If deployment issues occur**:

```bash
# Stop all services
docker-compose down

# Restore previous version
git checkout <previous-commit>

# Rebuild and restart
docker-compose build
docker-compose up -d
```

**If authentication issues occur**:

1. Verify JWT_SECRET matches in both services
2. Verify INTERNAL_SERVICE_TOKEN is set correctly
3. Check logs for specific authentication errors
4. Confirm interceptor @Order annotations are correct

---

## Maintenance

### Regular Security Checks

**Weekly**:
- Review authentication failure logs
- Check for unusual patterns in JWT validation failures
- Monitor gRPC authentication rejections

**Monthly**:
- Rotate INTERNAL_SERVICE_TOKEN
- Review and update JWT expiry policy
- Audit service-to-service communication logs

### Updating Security Components

**Updating JWT Secret**:

1. Generate new secret: `openssl rand -base64 32`
2. Update both `JWT_SECRET` (backend) and `JWT_SECRET_KEY` (ai-gateway)
3. Restart both services simultaneously to prevent mismatch
4. All existing JWTs will be invalidated (users must re-authenticate)

**Updating Service Token**:

1. Generate new token: `openssl rand -hex 32`
2. Update `INTERNAL_SERVICE_TOKEN` in .env
3. Restart ai-gateway (consumer) and backend (validator)
4. Test gRPC communication after restart

---

## Troubleshooting

### Issue: 401 Unauthorized on all AI Gateway requests

**Cause**: JWT_SECRET mismatch or JWT validation error

**Solution**:

```bash
# Verify secrets match
docker-compose exec backend env | grep JWT_SECRET
docker-compose exec ai-gateway env | grep JWT_SECRET_KEY

# Check AI Gateway logs
docker-compose logs ai-gateway | grep jwt_auth_middleware
```

### Issue: gRPC UNAUTHENTICATED errors

**Cause**: Missing or invalid INTERNAL_SERVICE_TOKEN

**Solution**:

```bash
# Verify token is set
docker-compose exec ai-gateway env | grep INTERNAL_SERVICE_TOKEN
docker-compose exec backend env | grep INTERNAL_SERVICE_TOKEN

# Check backend logs
docker-compose logs backend | grep GrpcAuthInterceptor
```

### Issue: Services showing "healthy" but authentication not working

**Cause**: Middleware/interceptor order incorrect

**Solution**:

```bash
# Verify ai-gateway middleware order
docker-compose exec ai-gateway grep -A 10 "jwt_auth_middleware" app/main.py

# Verify backend interceptor order
docker-compose exec backend grep "@Order" -r src/main/java/com/moneyops/grpc/
```

### Issue: X-Org-Id headers being trusted

**Cause**: JWT middleware not registered first, or org context derived from headers

**Solution**:

```bash
# Verify middleware registration order in main.py
# jwt_auth_middleware MUST be first

# Verify org context is never read from request.headers["x-org-id"]
docker-compose exec ai-gateway grep -r "x-org-id" app/
# Should ONLY appear in jwt_auth.py as a JWT claim extraction
```

---

## Security Contacts

**For security issues in production**:
- Review `PHASE5-FINAL-SECURITY-REPORT.md` for vulnerability details
- Review `SECURITY_MONITORING_AND_ALERTING.md` for incident response procedures

**Emergency Response**:
1. Document the issue with logs and reproduction steps
2. If authentication is compromised, rotate all secrets immediately
3. Review security event logs for indicators of compromise
4. Follow incident response procedures in monitoring guide

---

## References

- Security Remediation Summary: `.agents/tasks/PHASE5-FINAL-SECURITY-REPORT.md`
- Security Monitoring Guide: `.agents/tasks/SECURITY_MONITORING_AND_ALERTING.md`
- Environment Variables: `.env.example`
- Docker Compose: `docker-compose.yml`
- Backend Auth Tests: `backend/src/test/java/com/moneyops/security/AuthHeaderSpoofingTest.java`

---

**Document Version**: 1.0  
**Last Updated**: 2024-01-15  
**Security Fixes**: CVE-2024-MONEYOPS-001, CVE-2024-MONEYOPS-002
