# MoneyOps Security Monitoring and Alerting Guide

## Overview

This guide establishes security monitoring and alerting for the JWT authentication and gRPC authentication security fixes implemented in MoneyOps.

**Vulnerabilities Addressed**:
- **CVE-2024-MONEYOPS-001**: AI Gateway X-Org-Id header spoofing (CRITICAL)
- **CVE-2024-MONEYOPS-002**: Unauthenticated gRPC server access (CRITICAL)

**Monitoring Objectives**:
1. Detect authentication bypass attempts in real-time
2. Alert on unusual authentication failure patterns
3. Track security event trends for threat intelligence
4. Provide audit trail for compliance and incident response

---

## Architecture Overview

### Logging Infrastructure

#### AI Gateway (Python FastAPI)

**Framework**: `structlog` with JSON output  
**Configuration**: `ai-gateway/app/main.py`  
**Output Destinations**:
- **stdout**: Real-time streaming (captured by Docker)
- **File**: `logs/ai-gateway-runtime.log` (rotated)

**Log Format** (JSON):

```json
{
  "event": "jwt_validation_failed",
  "reason": "Token expired",
  "path": "/api/v1/chat/history",
  "method": "GET",
  "ip": "192.168.1.100",
  "user_agent": "Mozilla/5.0...",
  "timestamp": "2024-01-15T14:30:45.123Z",
  "level": "warning"
}
```

#### Backend (Java Spring Boot)

**Framework**: Spring Boot Actuator + Logback  
**Configuration**: `application.properties` or `application.yml`  
**Output Destinations**:
- **stdout**: Structured logs (captured by Docker)

**Log Format** (Text with structured fields):

```
2024-01-15 14:30:45.123 WARN  [grpc-default-executor-0] c.m.grpc.GrpcAuthInterceptor - gRPC authentication failed: Invalid or missing service token | method=getInvoices | ip=172.18.0.5
```

#### Environment Variables

```bash
# Production logging configuration
LOG_LEVEL=info           # Options: debug, info, warning, error
LOG_FORMAT=json          # Options: json, text
```

---

## Security Events to Monitor

### 1. JWT Authentication Events (AI Gateway)

#### Critical Events

| Event | Severity | Log Pattern | Action |
|-------|----------|-------------|--------|
| **JWT Validation Failed** | WARNING | `"event": "jwt_validation_failed"` | Alert after 10+ failures/min from same IP |
| **Missing Authorization Header** | WARNING | `"event": "missing_authorization"` | Alert after 50+ failures/min from same IP |
| **Token Signature Invalid** | CRITICAL | `"reason": "Signature verification failed"` | Immediate alert - possible attack |
| **Expired Token** | INFO | `"reason": "Token expired"` | Log only (normal user behavior) |
| **Malformed Token** | WARNING | `"reason": "Invalid token format"` | Alert after 20+ failures/min from same IP |

#### Log Examples

**JWT Validation Failed**:

```json
{
  "event": "jwt_validation_failed",
  "reason": "Signature verification failed",
  "path": "/api/v1/chat/history",
  "method": "GET",
  "ip": "203.0.113.42",
  "user_agent": "python-requests/2.31.0",
  "timestamp": "2024-01-15T14:30:45.123Z",
  "level": "warning"
}
```

**Missing Authorization Header**:

```json
{
  "event": "missing_authorization",
  "path": "/api/v1/chat/messages",
  "method": "POST",
  "ip": "198.51.100.10",
  "user_agent": "curl/7.68.0",
  "timestamp": "2024-01-15T14:31:12.456Z",
  "level": "warning"
}
```

**Successful JWT Validation** (DEBUG level):

```json
{
  "event": "jwt_validated",
  "user_id": "user_abc123",
  "org_id": "org_xyz789",
  "path": "/api/v1/chat/history",
  "method": "GET",
  "timestamp": "2024-01-15T14:32:00.789Z",
  "level": "debug"
}
```

### 2. gRPC Authentication Events (Backend)

#### Critical Events

| Event | Severity | Log Pattern | Action |
|-------|----------|-------------|--------|
| **Missing Service Token** | WARNING | `gRPC authentication failed: Invalid or missing service token` | Alert after 10+ failures/min |
| **Invalid Service Token** | CRITICAL | `gRPC authentication failed: Invalid or missing service token` | Immediate alert - check if token leaked |
| **Unauthorized Method Call** | WARNING | `Organization context not set` | Alert after 5+ failures/min |

#### Log Examples

**gRPC Authentication Failed**:

```
2024-01-15 14:30:45.123 WARN  [grpc-default-executor-0] c.m.grpc.GrpcAuthInterceptor - gRPC authentication failed: Invalid or missing service token | method=moneyops.InvoiceService/GetInvoices | remote=172.18.0.5:45678
```

**gRPC Authentication Succeeded** (DEBUG level):

```
2024-01-15 14:31:00.456 DEBUG [grpc-default-executor-1] c.m.grpc.GrpcAuthInterceptor - gRPC authentication successful | method=moneyops.InvoiceService/GetInvoices | remote=172.18.0.3:45680
```

**Organization Context Not Set** (should never happen with interceptor order correct):

```
2024-01-15 14:32:15.789 ERROR [grpc-default-executor-2] c.m.grpc.InvoiceGrpcService - Organization context not set for authenticated request | method=GetInvoices
```

### 3. X-Org-Id Header Spoofing Attempts

**Detection**: JWT org_id mismatch with X-Org-Id header (if logged)

**Note**: The current implementation does NOT log X-Org-Id headers. If you want to detect spoofing attempts, add logging:

**Add to** `ai-gateway/app/middleware/jwt_auth.py`:

```python
# After JWT validation, compare with header if present
x_org_id_header = request.headers.get("x-org-id")
if x_org_id_header and x_org_id_header != org_id:
    logger.warning(
        "org_id_spoofing_attempt",
        jwt_org_id=org_id,
        header_org_id=x_org_id_header,
        path=request.url.path,
        ip=request.client.host
    )
```

**Expected log**:

```json
{
  "event": "org_id_spoofing_attempt",
  "jwt_org_id": "org_123",
  "header_org_id": "org_456",
  "path": "/api/v1/chat/history",
  "ip": "203.0.113.42",
  "timestamp": "2024-01-15T14:33:00.123Z",
  "level": "warning"
}
```

**Action**: Immediate alert - this indicates an active attack attempt.

---

## Monitoring Implementation

### Option 1: Log Aggregation with ELK Stack

#### Architecture

```
AI Gateway → stdout → Docker → Filebeat → Elasticsearch → Kibana
Backend    → stdout → Docker → Filebeat → Elasticsearch → Kibana
```

#### Setup

**1. Deploy Elasticsearch and Kibana**:

```yaml
# docker-compose.monitoring.yml
version: '3.8'
services:
  elasticsearch:
    image: docker.elastic.co/elasticsearch/elasticsearch:8.11.0
    environment:
      - discovery.type=single-node
      - xpack.security.enabled=false
    ports:
      - "9200:9200"
    volumes:
      - elasticsearch-data:/usr/share/elasticsearch/data

  kibana:
    image: docker.elastic.co/kibana/kibana:8.11.0
    environment:
      - ELASTICSEARCH_HOSTS=http://elasticsearch:9200
    ports:
      - "5601:5601"
    depends_on:
      - elasticsearch

  filebeat:
    image: docker.elastic.co/beats/filebeat:8.11.0
    user: root
    volumes:
      - ./filebeat.yml:/usr/share/filebeat/filebeat.yml:ro
      - /var/lib/docker/containers:/var/lib/docker/containers:ro
      - /var/run/docker.sock:/var/run/docker.sock:ro
    depends_on:
      - elasticsearch

volumes:
  elasticsearch-data:
```

**2. Configure Filebeat** (`filebeat.yml`):

```yaml
filebeat.inputs:
  - type: container
    paths:
      - '/var/lib/docker/containers/*/*.log'
    processors:
      - add_docker_metadata:
          host: "unix:///var/run/docker.sock"
      - decode_json_fields:
          fields: ["message"]
          target: "json"
          overwrite_keys: true

output.elasticsearch:
  hosts: ["elasticsearch:9200"]
  index: "moneyops-logs-%{+yyyy.MM.dd}"

setup.ilm.enabled: false
setup.template.name: "moneyops-logs"
setup.template.pattern: "moneyops-logs-*"
```

**3. Start monitoring stack**:

```bash
docker-compose -f docker-compose.monitoring.yml up -d
```

**4. Access Kibana**: http://localhost:5601

#### Kibana Dashboards

**Dashboard 1: Authentication Failures**

**Query**: 
```
(event: "jwt_validation_failed" OR message: "gRPC authentication failed")
AND level: "warning"
```

**Visualizations**:
- Line chart: Authentication failures over time
- Pie chart: Failure reasons distribution
- Table: Top 10 IPs with failures
- Heatmap: Failures by hour of day

**Dashboard 2: Security Events**

**Query**:
```
event: "org_id_spoofing_attempt" OR 
reason: "Signature verification failed" OR
message: "Invalid or missing service token"
```

**Visualizations**:
- Count: Total security events (last 24h)
- Table: Recent security events with details
- Map: Geographic distribution of attacks (if GeoIP enabled)

### Option 2: Cloud-Native Monitoring (AWS CloudWatch)

#### Architecture

```
AI Gateway → CloudWatch Logs → CloudWatch Alarms → SNS → Email/Slack
Backend    → CloudWatch Logs → CloudWatch Alarms → SNS → Email/Slack
```

#### Setup

**1. Configure Docker logging driver** (docker-compose.yml):

```yaml
services:
  ai-gateway:
    logging:
      driver: awslogs
      options:
        awslogs-region: us-east-1
        awslogs-group: /moneyops/ai-gateway
        awslogs-create-group: "true"

  backend:
    logging:
      driver: awslogs
      options:
        awslogs-region: us-east-1
        awslogs-group: /moneyops/backend
        awslogs-create-group: "true"
```

**2. Create CloudWatch Log Metric Filters**:

**JWT Validation Failures**:

```bash
aws logs put-metric-filter \
  --log-group-name /moneyops/ai-gateway \
  --filter-name jwt-validation-failures \
  --filter-pattern '{ $.event = "jwt_validation_failed" }' \
  --metric-transformations \
      metricName=JWTValidationFailures,\
      metricNamespace=MoneyOps/Security,\
      metricValue=1
```

**gRPC Authentication Failures**:

```bash
aws logs put-metric-filter \
  --log-group-name /moneyops/backend \
  --filter-name grpc-auth-failures \
  --filter-pattern '"gRPC authentication failed"' \
  --metric-transformations \
      metricName=GrpcAuthFailures,\
      metricNamespace=MoneyOps/Security,\
      metricValue=1
```

**3. Create CloudWatch Alarms**:

**High JWT Failure Rate**:

```bash
aws cloudwatch put-metric-alarm \
  --alarm-name moneyops-high-jwt-failures \
  --alarm-description "Alert when JWT validation failures exceed threshold" \
  --metric-name JWTValidationFailures \
  --namespace MoneyOps/Security \
  --statistic Sum \
  --period 60 \
  --evaluation-periods 1 \
  --threshold 10 \
  --comparison-operator GreaterThanThreshold \
  --alarm-actions arn:aws:sns:us-east-1:123456789012:moneyops-security-alerts
```

**gRPC Authentication Failures**:

```bash
aws cloudwatch put-metric-alarm \
  --alarm-name moneyops-grpc-auth-failures \
  --alarm-description "Alert when gRPC auth failures detected" \
  --metric-name GrpcAuthFailures \
  --namespace MoneyOps/Security \
  --statistic Sum \
  --period 60 \
  --evaluation-periods 1 \
  --threshold 5 \
  --comparison-operator GreaterThanThreshold \
  --alarm-actions arn:aws:sns:us-east-1:123456789012:moneyops-security-alerts
```

### Option 3: Simple File-Based Monitoring

#### Architecture

```
AI Gateway → logs/ai-gateway-runtime.log → Logrotate → Local analysis
Backend    → Docker logs → Log files → Local analysis
```

#### Setup

**1. Configure log rotation** (`/etc/logrotate.d/moneyops`):

```
/var/log/moneyops/*.log {
    daily
    rotate 30
    compress
    delaycompress
    notifempty
    create 0640 moneyops moneyops
    sharedscripts
    postrotate
        docker-compose -f /opt/moneyops/docker-compose.yml restart
    endscript
}
```

**2. Create monitoring script** (`scripts/monitor-security-events.sh`):

```bash
#!/bin/bash

# Monitor JWT validation failures
JWT_FAILURES=$(docker-compose logs --since 5m ai-gateway 2>/dev/null | \
  grep "jwt_validation_failed" | wc -l)

if [ "$JWT_FAILURES" -gt 10 ]; then
  echo "ALERT: High JWT validation failures detected: $JWT_FAILURES in last 5 minutes"
  # Send alert (email, Slack, PagerDuty, etc.)
fi

# Monitor gRPC authentication failures
GRPC_FAILURES=$(docker-compose logs --since 5m backend 2>/dev/null | \
  grep "gRPC authentication failed" | wc -l)

if [ "$GRPC_FAILURES" -gt 5 ]; then
  echo "ALERT: gRPC authentication failures detected: $GRPC_FAILURES in last 5 minutes"
  # Send alert
fi

# Monitor X-Org-Id spoofing attempts
SPOOF_ATTEMPTS=$(docker-compose logs --since 5m ai-gateway 2>/dev/null | \
  grep "org_id_spoofing_attempt" | wc -l)

if [ "$SPOOF_ATTEMPTS" -gt 0 ]; then
  echo "CRITICAL: Organization ID spoofing attempts detected: $SPOOF_ATTEMPTS"
  # Send critical alert
fi
```

**3. Schedule with cron**:

```cron
# Run every 5 minutes
*/5 * * * * /opt/moneyops/scripts/monitor-security-events.sh >> /var/log/moneyops/security-monitor.log 2>&1
```

---

## Alerting Rules

### Alert Thresholds

| Event | Threshold | Window | Severity | Action |
|-------|-----------|--------|----------|--------|
| JWT validation failures | > 10 | 1 minute | WARNING | Notify security team |
| JWT signature invalid | > 5 | 1 minute | CRITICAL | Immediate investigation |
| gRPC auth failures | > 5 | 1 minute | WARNING | Check service token |
| Org ID spoofing attempt | > 0 | Any | CRITICAL | Block IP, investigate |
| Missing auth header | > 50 | 1 minute | WARNING | Possible scanner |

### Alert Channels

**Recommended Setup**:

1. **Critical Alerts** (signature invalid, spoofing attempts):
   - PagerDuty / Opsgenie (immediate)
   - Slack #security-alerts channel
   - Email to security@moneyops.com

2. **Warning Alerts** (high failure rates):
   - Slack #security-monitoring channel
   - Email to devops@moneyops.com

3. **Info Notifications** (trends, summaries):
   - Daily security digest email
   - Weekly trend reports

### Alert Templates

**Slack Webhook Payload** (JWT validation failure):

```json
{
  "text": "⚠️ MoneyOps Security Alert",
  "attachments": [
    {
      "color": "warning",
      "fields": [
        {
          "title": "Event Type",
          "value": "High JWT Validation Failures",
          "short": true
        },
        {
          "title": "Count",
          "value": "15 failures in 1 minute",
          "short": true
        },
        {
          "title": "Top Source IP",
          "value": "203.0.113.42",
          "short": true
        },
        {
          "title": "Action Required",
          "value": "Review logs and consider IP blocking",
          "short": false
        }
      ],
      "footer": "MoneyOps Security Monitoring",
      "ts": 1705328400
    }
  ]
}
```

**Email Template** (critical alert):

```
Subject: [CRITICAL] MoneyOps Security Event - Org ID Spoofing Detected

A critical security event has been detected in MoneyOps production:

Event: Organization ID Spoofing Attempt
Time: 2024-01-15 14:33:00 UTC
Source IP: 203.0.113.42
JWT Org ID: org_123
Header Org ID: org_456
Path: /api/v1/chat/history

ACTION REQUIRED:
1. Review attached logs for additional context
2. Block source IP if pattern continues
3. Investigate if attacker has valid JWT (credential compromise)
4. Update incident response log

Logs: https://kibana.moneyops.com/app/discover?query=ip:203.0.113.42

Runbook: https://docs.moneyops.com/security/incident-response
```

---

## Incident Response Procedures

### 1. JWT Token Compromise

**Indicators**:
- Valid JWT signature but unexpected org_id or user_id
- JWT usage from multiple geographic locations simultaneously
- High volume of requests from single JWT

**Response Steps**:

1. **Identify compromised token**:
   ```bash
   # Search logs for suspicious JWT
   docker-compose logs ai-gateway | grep "jwt_validated" | grep "<suspicious_user_id>"
   ```

2. **Revoke token** (implement token blacklist if not present):
   ```bash
   # Add token to Redis blacklist
   redis-cli SADD jwt:blacklist "<token_jti_claim>"
   ```

3. **Force user re-authentication**:
   - Notify user of potential compromise
   - Reset user password
   - Invalidate all user sessions

4. **Rotate JWT secret** (if widespread compromise):
   ```bash
   # Generate new secret
   NEW_SECRET=$(openssl rand -base64 32)
   
   # Update .env
   sed -i "s/JWT_SECRET=.*/JWT_SECRET=$NEW_SECRET/" .env
   sed -i "s/JWT_SECRET_KEY=.*/JWT_SECRET_KEY=$NEW_SECRET/" .env
   
   # Restart services
   docker-compose restart backend ai-gateway
   ```

5. **Audit and document**:
   - Review all actions taken with compromised token
   - Document timeline in incident log
   - Conduct post-mortem

### 2. Service Token Leak

**Indicators**:
- gRPC authentication failures spike then stop (attacker found token)
- Unusual gRPC call patterns from AI Gateway
- Service token visible in logs, commits, or error messages

**Response Steps**:

1. **Rotate service token immediately**:
   ```bash
   # Generate new token
   NEW_TOKEN=$(openssl rand -hex 32)
   
   # Update .env
   sed -i "s/INTERNAL_SERVICE_TOKEN=.*/INTERNAL_SERVICE_TOKEN=$NEW_TOKEN/" .env
   
   # Restart services
   docker-compose restart backend ai-gateway
   ```

2. **Scan for token exposure**:
   ```bash
   # Check git history
   git log -p | grep "INTERNAL_SERVICE_TOKEN"
   
   # Check logs
   docker-compose logs | grep "<old_token>"
   
   # Check error tracking (Sentry, etc.)
   ```

3. **If token was committed to git**:
   ```bash
   # Remove from history (if private repo)
   git filter-branch --force --index-filter \
     "git rm --cached --ignore-unmatch .env" \
     --prune-empty --tag-name-filter cat -- --all
   
   # Force push (DANGEROUS - coordinate with team)
   git push origin --force --all
   ```

4. **Audit gRPC calls made with leaked token**:
   ```bash
   # Review backend logs for suspicious patterns
   docker-compose logs backend | grep "gRPC authentication successful"
   ```

### 3. Mass Authentication Failure (DoS Attempt)

**Indicators**:
- Sudden spike in authentication failures (>100/sec)
- Failures from multiple IPs (distributed attack)
- Service performance degradation

**Response Steps**:

1. **Identify attack pattern**:
   ```bash
   # Analyze failure sources
   docker-compose logs ai-gateway | \
     grep "jwt_validation_failed" | \
     jq -r '.ip' | \
     sort | uniq -c | sort -rn | head -20
   ```

2. **Implement rate limiting** (if not present):
   ```python
   # Add to ai-gateway/app/main.py
   from slowapi import Limiter, _rate_limit_exceeded_handler
   from slowapi.util import get_remote_address
   from slowapi.errors import RateLimitExceeded
   
   limiter = Limiter(key_func=get_remote_address)
   app.state.limiter = limiter
   app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
   
   @app.get("/api/v1/chat/history")
   @limiter.limit("10/minute")
   async def get_chat_history(request: Request):
       # ...
   ```

3. **Block malicious IPs** (firewall or load balancer):
   ```bash
   # Example: AWS Security Group
   aws ec2 authorize-security-group-ingress \
     --group-id sg-xxxxx \
     --protocol tcp \
     --port 8005 \
     --cidr 203.0.113.0/24 \
     --rule-action deny
   ```

4. **Scale horizontally if legitimate traffic**:
   ```bash
   # Increase AI Gateway replicas
   docker-compose up -d --scale ai-gateway=3
   ```

---

## Metrics and KPIs

### Security Health Metrics

| Metric | Calculation | Target | Alert Threshold |
|--------|-------------|--------|----------------|
| **Authentication Success Rate** | Successful auths / Total attempts × 100 | > 95% | < 90% |
| **Average JWT Validation Time** | Sum(validation_time) / Count | < 50ms | > 100ms |
| **gRPC Auth Failure Rate** | gRPC failures / Total gRPC calls × 100 | < 1% | > 5% |
| **Unique Attack IPs** | Distinct IPs with failures > 10 | 0 | > 5/day |
| **Mean Time to Detect (MTTD)** | Attack start → Alert triggered | < 5 min | > 10 min |

### Queries for Metrics

**Authentication Success Rate** (Elasticsearch):

```json
{
  "query": {
    "bool": {
      "must": [
        { "range": { "@timestamp": { "gte": "now-1h" } } },
        { "term": { "container.name": "ai-gateway" } }
      ],
      "should": [
        { "term": { "event": "jwt_validated" } },
        { "term": { "event": "jwt_validation_failed" } }
      ]
    }
  },
  "aggs": {
    "success_rate": {
      "filters": {
        "filters": {
          "success": { "term": { "event": "jwt_validated" } },
          "total": { "match_all": {} }
        }
      }
    }
  }
}
```

**gRPC Auth Failure Rate** (CloudWatch Insights):

```
fields @timestamp, message
| filter message like /gRPC authentication/
| stats count(*) as total,
        sum(message like /failed/) as failures
  by bin(5m)
| fields failures / total * 100 as failure_rate
```

---

## Compliance and Audit

### Audit Log Retention

**Requirements**:
- Security events: Retain 90 days minimum
- Authentication logs: Retain 30 days minimum
- Compliance (SOC2, GDPR): May require 1-7 years

**Implementation**:

```yaml
# Elasticsearch Index Lifecycle Management
PUT _ilm/policy/moneyops-security-logs
{
  "policy": {
    "phases": {
      "hot": {
        "actions": {
          "rollover": {
            "max_age": "1d",
            "max_size": "50gb"
          }
        }
      },
      "warm": {
        "min_age": "7d",
        "actions": {
          "shrink": { "number_of_shards": 1 },
          "forcemerge": { "max_num_segments": 1 }
        }
      },
      "cold": {
        "min_age": "30d",
        "actions": {
          "freeze": {}
        }
      },
      "delete": {
        "min_age": "90d",
        "actions": {
          "delete": {}
        }
      }
    }
  }
}
```

### Regular Security Reports

**Daily Report** (automated):
- Total authentication attempts
- Failure breakdown by reason
- Top 10 IPs with failures
- New security events

**Weekly Report** (automated):
- Trend analysis (failures over time)
- Geographic distribution of attacks
- Performance metrics (validation times)
- Recommendations

**Monthly Report** (manual review):
- Incident summary
- Threat intelligence updates
- Security posture assessment
- Remediation tracking

---

## Testing and Validation

### Generate Test Security Events

**JWT Validation Failure**:

```bash
# Missing token
curl -X GET http://localhost:8005/api/v1/chat/history

# Invalid token
curl -X GET http://localhost:8005/api/v1/chat/history \
  -H "Authorization: Bearer invalid.token.here"

# Expired token (generate with past exp claim)
# ... (requires JWT generation script)
```

**gRPC Authentication Failure**:

```bash
# Missing service token
grpcurl -plaintext localhost:50051 list

# Invalid service token
grpcurl -plaintext \
  -H "x-service-token: wrong-token" \
  localhost:50051 list
```

### Verify Logging

**Check AI Gateway logs**:

```bash
docker-compose logs ai-gateway | grep "jwt_validation_failed"

# Verify JSON format
docker-compose logs ai-gateway | tail -1 | jq .
```

**Check Backend logs**:

```bash
docker-compose logs backend | grep "gRPC authentication failed"
```

### Verify Alerting

**Trigger alert threshold**:

```bash
# Generate 15 JWT failures (exceeds 10/min threshold)
for i in {1..15}; do
  curl -X GET http://localhost:8005/api/v1/chat/history \
    -H "Authorization: Bearer invalid.token.$i" &
done
wait

# Check alert fired
# (depends on alerting implementation)
```

---

## Maintenance

### Regular Tasks

**Daily**:
- Review security alerts
- Check monitoring dashboard
- Verify log collection working

**Weekly**:
- Analyze security event trends
- Review top attacking IPs
- Update threat intelligence

**Monthly**:
- Rotate service tokens
- Review and update alert thresholds
- Security posture assessment
- Update monitoring documentation

**Quarterly**:
- Conduct security drill (simulate attack)
- Review incident response procedures
- Audit log retention compliance
- Penetration testing

---

## References

- **JWT Middleware**: `ai-gateway/app/middleware/jwt_auth.py`
- **gRPC Auth Interceptor**: `backend/src/main/java/com/moneyops/grpc/GrpcAuthInterceptor.java`
- **Deployment Guide**: `.agents/tasks/PRODUCTION_DEPLOYMENT_GUIDE.md`
- **Security Report**: `.agents/tasks/PHASE5-FINAL-SECURITY-REPORT.md`

---

**Document Version**: 1.0  
**Last Updated**: 2024-01-15  
**Security Fixes**: CVE-2024-MONEYOPS-001, CVE-2024-MONEYOPS-002
