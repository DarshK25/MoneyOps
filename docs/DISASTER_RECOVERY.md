# MoneyOps Disaster Recovery Plan

**Version:** 1.0  
**Last Updated:** January 2025  
**Owner:** Infrastructure Team  
**Review Cycle:** Quarterly

---

## Table of Contents

1. [Overview](#overview)
2. [Backup Strategy](#backup-strategy)
3. [Recovery Objectives](#recovery-objectives)
4. [Data Stores](#data-stores)
5. [Backup Procedures](#backup-procedures)
6. [Restore Procedures](#restore-procedures)
7. [Disaster Scenarios & Recovery Steps](#disaster-scenarios--recovery-steps)
8. [Testing & Validation](#testing--validation)
9. [Contacts & Escalation](#contacts--escalation)
10. [Appendix](#appendix)

---

## 1. Overview

This document outlines the disaster recovery procedures for MoneyOps, including backup strategies, restore procedures, and step-by-step recovery plans for various failure scenarios.

### 1.1 Purpose

- Ensure business continuity in the event of data loss or system failure
- Minimize downtime and data loss
- Provide clear procedures for recovery operations
- Meet compliance and audit requirements

### 1.2 Scope

This plan covers:
- PostgreSQL database (Neon) - User accounts, organizations, clients
- MongoDB Atlas - Invoices, transactions, payments, audit logs
- Redis - Session cache (ephemeral, no backup required)

---

## 2. Backup Strategy

### 2.1 Backup Types

| Backup Type | Frequency | Retention | Storage |
|-------------|-----------|-----------|---------|
| **Automated Cloud Backups** | Continuous (Neon), Daily (Atlas) | 30 days | Cloud provider |
| **Manual Backups** | Daily 2:00 AM UTC | 30 days | Local + S3 (optional) |
| **Pre-deployment Backups** | Before each deployment | 7 days | Local + S3 |
| **Monthly Archive** | 1st of each month | 12 months | S3 Glacier |

### 2.2 Backup Retention Policy

- **Daily backups:** 30 days
- **Weekly backups:** 12 weeks
- **Monthly backups:** 12 months
- **Annual backups:** 7 years (compliance)

### 2.3 Backup Verification

All backups are verified through:
- Automated integrity checks (checksums)
- Monthly restore tests to staging environment
- Quarterly disaster recovery drills

---

## 3. Recovery Objectives

### 3.1 Recovery Time Objective (RTO)

**Target:** Less than 2 hours for critical services

| Service | RTO Target | Priority |
|---------|------------|----------|
| PostgreSQL | 1 hour | Critical |
| MongoDB | 1 hour | Critical |
| Redis | 15 minutes | High (auto-recovery) |
| Application Services | 30 minutes | Critical |

### 3.2 Recovery Point Objective (RPO)

**Target:** Maximum 24 hours of data loss

| Data Store | RPO Target | Backup Frequency |
|------------|------------|------------------|
| PostgreSQL | 15 minutes | Point-in-time (Neon) |
| MongoDB | 1 hour | Continuous (Atlas) |
| Redis | N/A | Ephemeral cache only |

### 3.3 Service Dependencies

```
Frontend (React)
    ↓
Backend (Spring Boot)
    ↓
PostgreSQL (financial core: users, orgs, clients, invoices, transactions, budgets)
    + MongoDB (audit logs, documents, agent/orchestrator data, config collections)
    ↓
Redis (Session Cache)
```

---

## 4. Data Stores

### 4.1 PostgreSQL (Neon)

**Purpose:** Relational data for users, organizations, clients  
**Provider:** Neon (serverless PostgreSQL)  
**Connection:** `DATABASE_URL` environment variable

**Automated Backups:**
- **Schedule:** Continuous point-in-time backups
- **Retention:** 30 days
- **Location:** Neon cloud storage (US-East)
- **Restore:** Point-in-time recovery via Neon dashboard

**Manual Backups:**
- **Script:** `scripts/backup-postgres.sh` or `scripts/backup-postgres.ps1`
- **Format:** Compressed SQL dump (`.sql.gz`)
- **Location:** `backups/postgres/moneyops-YYYY-MM-DD-HH-MM-SS.sql.gz`

### 4.2 MongoDB Atlas

**Purpose:** Document store for invoices, transactions, payments, audit logs  
**Provider:** MongoDB Atlas (M10 cluster, US-East)  
**Connection:** `MONGODB_URI` environment variable

**Automated Backups:**
- **Schedule:** Continuous cloud backups
- **Retention:** 30 days
- **Location:** Atlas backup storage (same region)
- **Restore:** Download via Atlas dashboard

**Manual Backups:**
- **Script:** `scripts/backup-mongodb.sh` or `scripts/backup-mongodb.ps1`
- **Format:** Compressed BSON dump (`.tar.gz`)
- **Location:** `backups/mongodb/moneyops-YYYY-MM-DD-HH-MM-SS.tar.gz`

### 4.3 Redis

**Purpose:** Session cache, rate limiting, temporary data  
**Provider:** Redis Cloud or self-hosted  
**Connection:** `REDIS_HOST` and `REDIS_PORT` environment variables

**Backup Strategy:**
- **Type:** No backups (ephemeral cache)
- **Recovery:** Data automatically repopulates from PostgreSQL/MongoDB on cache miss
- **Persistence:** None required (all critical data stored in PostgreSQL/MongoDB)

**Note:** If Redis is used for critical data (e.g., job queues), enable AOF (Append-Only File) persistence:
```
redis-cli CONFIG SET appendonly yes
```

---

## 5. Backup Procedures

### 5.1 PostgreSQL Manual Backup

**Prerequisites:**
- `pg_dump` installed (included with PostgreSQL client)
- `DATABASE_URL` environment variable set
- Write access to `backups/postgres/` directory

**Procedure:**

```bash
# Linux/macOS
./scripts/backup-postgres.sh

# Windows (PowerShell)
.\scripts\backup-postgres.ps1
```

**Verification:**
```bash
# Check backup file exists and has size > 0
ls -lh backups/postgres/

# Test decompression
gunzip -t backups/postgres/moneyops-YYYY-MM-DD-HH-MM-SS.sql.gz
```

**Automated Schedule (Cron):**
```cron
# Run daily at 2:00 AM UTC
0 2 * * * /path/to/moneyops/scripts/backup-postgres.sh >> /var/log/moneyops-backup.log 2>&1
```

**Windows Task Scheduler:**
```powershell
$action = New-ScheduledTaskAction -Execute "PowerShell.exe" -Argument "-File C:\MoneyOps\scripts\backup-postgres.ps1"
$trigger = New-ScheduledTaskTrigger -Daily -At 2:00AM
Register-ScheduledTask -Action $action -Trigger $trigger -TaskName "MoneyOps PostgreSQL Backup" -Description "Daily backup of MoneyOps PostgreSQL database"
```

### 5.2 MongoDB Manual Backup

**Prerequisites:**
- `mongodump` installed (MongoDB Database Tools)
- `MONGODB_URI` environment variable set
- Write access to `backups/mongodb/` directory

**Procedure:**

```bash
# Linux/macOS
./scripts/backup-mongodb.sh

# Windows (PowerShell)
.\scripts\backup-mongodb.ps1
```

**Verification:**
```bash
# Check backup file exists
ls -lh backups/mongodb/

# Test extraction
tar -tzf backups/mongodb/moneyops-YYYY-MM-DD-HH-MM-SS.tar.gz | head
```

**Automated Schedule (Cron):**
```cron
# Run daily at 2:30 AM UTC (after PostgreSQL backup)
30 2 * * * /path/to/moneyops/scripts/backup-mongodb.sh >> /var/log/moneyops-backup.log 2>&1
```

### 5.3 Pre-Deployment Backup

**Always create backups before deployments:**

```bash
# Create tagged backup with deployment info
export BACKUP_TAG="pre-deploy-v$(git describe --tags)"
./scripts/backup-postgres.sh
./scripts/backup-mongodb.sh

# Commit deployment marker
echo "$(date): Backup created for deployment $BACKUP_TAG" >> backups/DEPLOYMENT_LOG.txt
```

---

## 6. Restore Procedures

### 6.1 PostgreSQL Restore

**Prerequisites:**
- `psql` installed (PostgreSQL client)
- `DATABASE_URL` environment variable set (target database)
- Backup file available

**⚠️ WARNING:** Restore will DROP and RECREATE all database objects!

**Procedure:**

```bash
# Linux/macOS
# Restore latest backup
./scripts/restore-postgres.sh

# Restore specific backup
./scripts/restore-postgres.sh backups/postgres/moneyops-2025-01-15-02-00-00.sql.gz

# Windows (PowerShell)
# Restore latest backup
.\scripts\restore-postgres.ps1

# Restore specific backup
.\scripts\restore-postgres.ps1 -BackupFile "backups\postgres\moneyops-2025-01-15-02-00-00.sql.gz"
```

**Verification:**

```bash
# Connect to database
psql $DATABASE_URL

# Check table counts
SELECT schemaname, tablename, pg_total_relation_size(schemaname||'.'||tablename) AS size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY tablename;

# Check row counts for critical tables
SELECT 'users' AS table_name, COUNT(*) FROM users
UNION ALL
SELECT 'organizations', COUNT(*) FROM organizations
UNION ALL
SELECT 'clients', COUNT(*) FROM clients;

# Verify recent data
SELECT * FROM users ORDER BY created_at DESC LIMIT 5;
```

### 6.2 MongoDB Restore

**Prerequisites:**
- `mongorestore` installed (MongoDB Database Tools)
- `MONGODB_URI` environment variable set (target database)
- Backup file available

**⚠️ WARNING:** Restore will OVERWRITE existing data in MongoDB!

**Procedure:**

```bash
# Linux/macOS
# Restore latest backup
./scripts/restore-mongodb.sh

# Restore specific backup
./scripts/restore-mongodb.sh backups/mongodb/moneyops-2025-01-15-02-30-00.tar.gz

# Windows (PowerShell)
# Restore latest backup
.\scripts\restore-mongodb.ps1

# Restore specific backup
.\scripts\restore-mongodb.ps1 -BackupFile "backups\mongodb\moneyops-2025-01-15-02-30-00.tar.gz"
```

**Verification:**

```javascript
// Connect using mongosh
mongosh "$MONGODB_URI"

// Check collections
show collections

// Check document counts
db.invoices.countDocuments()
db.transactions.countDocuments()
db.payments.countDocuments()

// Verify recent data
db.invoices.find().sort({createdAt: -1}).limit(5)

// Check data integrity
db.invoices.aggregate([
  { $lookup: {
      from: "clients",
      localField: "clientId",
      foreignField: "id",
      as: "client"
  }},
  { $match: { client: { $size: 0 } } },
  { $count: "orphaned_invoices" }
])
```

### 6.3 Restore from Cloud Provider Backups

#### Neon PostgreSQL Point-in-Time Restore

1. Log in to [Neon Console](https://console.neon.tech/)
2. Navigate to your project
3. Go to **Backups** tab
4. Select restore point (up to 30 days ago)
5. Choose restore option:
   - **Restore to new branch** (recommended for testing)
   - **Restore to existing branch** (overwrites current data)
6. Update `DATABASE_URL` to point to restored database
7. Verify data integrity
8. Update application connection string

#### MongoDB Atlas Restore

1. Log in to [MongoDB Atlas](https://cloud.mongodb.com/)
2. Navigate to your cluster
3. Click **Backups** tab
4. Select snapshot to restore
5. Choose restore method:
   - **Automated Restore** (restores to same cluster)
   - **Download** (manual mongorestore)
   - **Query** (restore specific documents)
6. For automated restore:
   - Confirm cluster will be overwritten
   - Wait for restore to complete (10-30 minutes)
   - Verify data integrity
7. For download method:
   - Download snapshot archive
   - Extract and restore using `mongorestore`

---

## 7. Disaster Scenarios & Recovery Steps

### Scenario 1: PostgreSQL Data Corruption

**Symptoms:**
- Application errors querying users/orgs/clients
- Database connection failures
- Corrupted table data

**Impact:** High - User authentication and tenant data unavailable

**Recovery Steps:**

1. **Assess Damage** (5 minutes)
   ```bash
   # Connect to database
   psql $DATABASE_URL
   
   # Check for corrupted tables
   SELECT * FROM pg_stat_database WHERE datname = 'moneyops';
   ```

2. **Stop Application** (2 minutes)
   ```bash
   # Stop backend services
   systemctl stop moneyops-backend
   # or
   docker-compose down backend
   ```

3. **Restore from Latest Backup** (20-30 minutes)
   ```bash
   # Restore latest backup
   ./scripts/restore-postgres.sh
   ```

4. **Verify Data Integrity** (10 minutes)
   ```bash
   # Check row counts
   psql $DATABASE_URL -c "SELECT 'users', COUNT(*) FROM users;"
   
   # Test critical queries
   psql $DATABASE_URL -c "SELECT * FROM users LIMIT 1;"
   ```

5. **Restart Application** (5 minutes)
   ```bash
   systemctl start moneyops-backend
   ```

6. **Smoke Tests** (10 minutes)
   - Test user login
   - Verify organization access
   - Check client data retrieval

**Total Estimated RTO:** 60 minutes

**Data Loss:** Maximum 15 minutes (Neon point-in-time recovery)

---

### Scenario 2: MongoDB Data Loss

**Symptoms:**
- Missing invoices or transactions
- Empty collections
- Document query failures

**Impact:** Critical - Financial data unavailable

**Recovery Steps:**

1. **Assess Impact** (5 minutes)
   ```javascript
   // Connect to MongoDB
   mongosh "$MONGODB_URI"
   
   // Check collections
   show collections
   db.invoices.countDocuments()
   ```

2. **Stop Application** (2 minutes)
   ```bash
   # Stop services that write to MongoDB
   systemctl stop moneyops-backend moneyops-ai-gateway
   ```

3. **Restore from Latest Backup** (20-40 minutes)
   ```bash
   # Option 1: Restore from local backup
   ./scripts/restore-mongodb.sh
   
   # Option 2: Restore from Atlas (if more recent)
   # Follow Atlas restore procedure in Section 6.3
   ```

4. **Verify Data Integrity** (15 minutes)
   ```javascript
   // Check document counts
   db.invoices.countDocuments()
   db.transactions.countDocuments()
   db.payments.countDocuments()
   
   // Verify relationships
   db.invoices.aggregate([
     { $lookup: {
         from: "clients",
         localField: "clientId",
         foreignField: "id",
         as: "client"
     }},
     { $match: { client: { $size: 0 } } },
     { $limit: 1 }
   ])
   
   // Check recent data
   db.invoices.find().sort({createdAt: -1}).limit(10)
   ```

5. **Clear Redis Cache** (1 minute)
   ```bash
   redis-cli FLUSHDB
   ```

6. **Restart Application** (5 minutes)
   ```bash
   systemctl start moneyops-backend moneyops-ai-gateway
   ```

7. **Smoke Tests** (15 minutes)
   - Create test invoice
   - Process test payment
   - Verify invoice retrieval
   - Check transaction history

**Total Estimated RTO:** 70 minutes

**Data Loss:** Maximum 1 hour (Atlas continuous backup)

---

### Scenario 3: Complete Datacenter Failure

**Symptoms:**
- All services unreachable
- Cloud provider outage
- Regional infrastructure failure

**Impact:** Critical - Complete service unavailability

**Recovery Steps:**

1. **Confirm Outage Scope** (10 minutes)
   - Check cloud provider status pages
   - Verify regional outage vs. local issue
   - Contact support if necessary

2. **Activate Disaster Recovery** (Immediate)
   ```bash
   # Alert team
   # Trigger incident response plan
   # Update status page
   ```

3. **Deploy to Secondary Region** (30-60 minutes)
   
   **If using multi-region deployment:**
   ```bash
   # Failover to secondary region
   # Update DNS to point to DR site
   # Traffic automatically routes to available region
   ```
   
   **If single region (recovery steps):**
   ```bash
   # Option A: Wait for region recovery (if ETA < 2 hours)
   # Option B: Deploy to new region
   
   # Provision new infrastructure
   terraform apply -var="region=us-west-2"
   
   # Restore databases (parallel operations)
   ./scripts/restore-postgres.sh &
   ./scripts/restore-mongodb.sh &
   wait
   
   # Deploy application
   docker-compose up -d
   
   # Update DNS
   # Point domain to new infrastructure
   ```

4. **Verify Services** (20 minutes)
   - Health checks pass
   - Database connectivity
   - API endpoints responding
   - Frontend accessible

5. **Data Verification** (30 minutes)
   - PostgreSQL row counts match
   - MongoDB document counts match
   - Spot-check critical data
   - Verify user authentication

6. **Enable Traffic** (10 minutes)
   ```bash
   # Update DNS TTL to 60s
   # Update load balancer
   # Monitor traffic patterns
   ```

7. **Post-Recovery Validation** (60 minutes)
   - Run full test suite
   - User acceptance testing
   - Performance baseline verification
   - Logging and monitoring active

**Total Estimated RTO:** 2-3 hours (worst case)

**Data Loss:** Maximum 24 hours (last nightly backup)

---

### Scenario 4: Accidental Data Deletion

**Symptoms:**
- User reports missing data
- Audit logs show DELETE operations
- Soft-delete flag set incorrectly

**Impact:** Medium - Specific data unavailable

**Recovery Steps:**

1. **Identify Deleted Data** (10 minutes)
   ```sql
   -- PostgreSQL: Check soft-deleted records
   SELECT * FROM users WHERE deleted_at IS NOT NULL AND deleted_at > NOW() - INTERVAL '24 hours';
   ```
   
   ```javascript
   // MongoDB: Check deleted documents
   db.invoices.find({ deletedAt: { $ne: null } }).sort({ deletedAt: -1 }).limit(10)
   ```

2. **Soft Delete Recovery** (5 minutes)
   ```sql
   -- PostgreSQL: Undelete records
   UPDATE users SET deleted_at = NULL WHERE id = 'user-id';
   ```
   
   ```javascript
   // MongoDB: Undelete documents
   db.invoices.updateOne(
     { _id: ObjectId("invoice-id") },
     { $unset: { deletedAt: "" } }
   )
   ```

3. **Hard Delete Recovery** (30-60 minutes)
   ```bash
   # Restore to temporary database
   export DATABASE_URL="postgresql://localhost:5432/moneyops_temp"
   ./scripts/restore-postgres.sh backups/postgres/moneyops-2025-01-15-02-00-00.sql.gz
   
   # Extract deleted records
   psql $DATABASE_URL -c "COPY (SELECT * FROM users WHERE id = 'user-id') TO '/tmp/recovered-user.csv' CSV HEADER;"
   
   # Import to production
   export DATABASE_URL="postgresql://production-host/moneyops"
   psql $DATABASE_URL -c "COPY users FROM '/tmp/recovered-user.csv' CSV HEADER;"
   ```

4. **Verify Recovery** (10 minutes)
   - Check recovered records exist
   - Verify data integrity
   - Test application access

**Total Estimated RTO:** 30-60 minutes

**Data Loss:** Depends on backup freshness (< 24 hours)

---

### Scenario 5: Ransomware or Compromised Credentials

**Symptoms:**
- Unexpected mass deletes/encryption, ransom note, or anomalous database writes
- Unexpected admin logins, API keys used from new locations, or disabled logging
- Backup files deleted or altered

**Impact:** Critical - data confidentiality and availability at risk

**Recovery Steps:**

1. **Isolate** (immediately)
   - Revoke the compromised credentials and rotate database, Redis, Kafka, JWT,
     Razorpay, SMTP, Firebase, LLM, and cloud provider keys.
   - Remove public network access from the affected data stores and stop
     application containers to prevent further writes.
   - Preserve logs, snapshots, and the affected hosts for investigation; do not
     wipe evidence before capturing it.

2. **Assess** (15-30 minutes)
   - Determine the first anomalous write and the blast radius using audit logs,
     `processed_events`, and database PITR timestamps.
   - Confirm which backups predate the compromise and are integrity-verified.
     Prefer backups stored in a separate account/region with immutability enabled.

3. **Restore clean state** (1-3 hours)
   - Restore PostgreSQL to a point-in-time before the first malicious write using
     Neon PITR (see 6.1).
   - Restore MongoDB from Atlas snapshots (see 6.2) and Redis from a clean RDB/AOF
     or start empty, since Redis holds only cache/queues.
   - Rebuild application containers from verified images; never reuse a host that
     may be compromised without reimaging.

4. **Verify and harden**
   - Run the restore verification checks in 6.1/6.2 and confirm audit log
     continuity.
   - Re-enable traffic only after key rotation, secret scanning, and a review of
     IAM/permission changes.
   - File a security incident report and, where required, notify affected parties
     and regulators within the contractual/legal window.

**Total Estimated RTO:** 2-4 hours (clean restore and verification)

**Data Loss:** Up to the last verified clean backup; RPO target 24 hours

**Prevention:** Immutable/offsite backups, MFA on cloud consoles, least-privilege
keys, secret rotation, and the incident runbooks in `docs/runbooks/`.

---

## 8. Testing & Validation

### 8.1 Monthly Restore Tests

**Schedule:** 1st Sunday of each month, 10:00 AM

**Procedure:**

1. **Create Test Environment**
   ```bash
   # Spin up test database
   docker run -d --name postgres-test -e POSTGRES_PASSWORD=test postgres:15
   docker run -d --name mongo-test mongo:7
   ```

2. **Restore Latest Backups**
   ```bash
   export DATABASE_URL="postgresql://localhost:5432/test"
   export MONGODB_URI="mongodb://localhost:27017/test"
   
   ./scripts/restore-postgres.sh
   ./scripts/restore-mongodb.sh
   ```

3. **Verification Checklist**
   - [ ] All tables restored
   - [ ] Row counts match production (±5%)
   - [ ] All collections restored
   - [ ] Document counts match production (±5%)
   - [ ] Sample queries execute successfully
   - [ ] No data corruption detected
   - [ ] Foreign key relationships intact

4. **Performance Baseline**
   - Measure restore time for PostgreSQL
   - Measure restore time for MongoDB
   - Record total time to full recovery

5. **Document Results**
   ```bash
   echo "$(date): Monthly restore test - PostgreSQL: 15m, MongoDB: 20m, Status: PASSED" >> backups/TEST_LOG.txt
   ```

### 8.2 Quarterly Disaster Recovery Drills

**Schedule:** End of each quarter

**Objectives:**
- Test complete infrastructure failover
- Validate team readiness
- Update procedures based on findings

**Procedure:**

1. **Simulate Complete Outage**
   - Take down all production services
   - Block access to primary region

2. **Execute Recovery Plan**
   - Follow Scenario 3 procedures
   - Document time for each step
   - Identify bottlenecks

3. **Measure Results**
   - Total recovery time vs. RTO target
   - Data loss vs. RPO target
   - Team response effectiveness

4. **Post-Drill Review**
   - What went well?
   - What needs improvement?
   - Update procedures
   - Schedule training if needed

### 8.3 Automated Backup Verification

**Daily Verification:**

```bash
#!/bin/bash
# Check backup files exist and have size > 0

POSTGRES_BACKUP=$(ls -t backups/postgres/moneyops-*.sql.gz 2>/dev/null | head -n 1)
MONGODB_BACKUP=$(ls -t backups/mongodb/moneyops-*.tar.gz 2>/dev/null | head -n 1)

if [ ! -s "$POSTGRES_BACKUP" ]; then
    echo "ERROR: PostgreSQL backup missing or empty"
    # Send alert
    exit 1
fi

if [ ! -s "$MONGODB_BACKUP" ]; then
    echo "ERROR: MongoDB backup missing or empty"
    # Send alert
    exit 1
fi

# Test decompression
gunzip -t "$POSTGRES_BACKUP" || { echo "ERROR: PostgreSQL backup corrupted"; exit 1; }
tar -tzf "$MONGODB_BACKUP" > /dev/null || { echo "ERROR: MongoDB backup corrupted"; exit 1; }

echo "✓ Backup verification passed"
```

---

## 9. Contacts & Escalation

### 9.1 Emergency Contacts

| Role | Name | Phone | Email |
|------|------|-------|-------|
| **Infrastructure Lead** | TBD | +1-XXX-XXX-XXXX | infra@moneyops.com |
| **Backend Lead** | TBD | +1-XXX-XXX-XXXX | backend@moneyops.com |
| **On-Call Engineer** | Rotation | +1-XXX-XXX-XXXX | oncall@moneyops.com |
| **CTO** | TBD | +1-XXX-XXX-XXXX | cto@moneyops.com |

### 9.2 Vendor Support

| Vendor | Support Type | Contact | SLA |
|--------|--------------|---------|-----|
| **Neon** | PostgreSQL | support@neon.tech | 4 hours |
| **MongoDB Atlas** | Database | support@mongodb.com | 2 hours (Priority) |
| **AWS** | Infrastructure | Support Portal | 1 hour (Business Critical) |

### 9.3 Escalation Path

1. **Level 1:** On-call engineer attempts recovery (0-30 minutes)
2. **Level 2:** Infrastructure lead engaged (30-60 minutes)
3. **Level 3:** Vendor support contacted (60-90 minutes)
4. **Level 4:** CTO and executive team notified (90+ minutes)

---

## 10. Appendix

### 10.1 Backup File Naming Convention

```
moneyops-YYYY-MM-DD-HH-MM-SS.{sql.gz|tar.gz}

Examples:
- moneyops-2025-01-15-02-00-00.sql.gz  (PostgreSQL)
- moneyops-2025-01-15-02-30-00.tar.gz  (MongoDB)
```

### 10.2 Environment Variables

Required for backup/restore operations:

```bash
# PostgreSQL
DATABASE_URL=postgresql://user:password@host:5432/moneyops

# MongoDB
MONGODB_URI=mongodb+srv://user:password@cluster.mongodb.net/moneyops

# Redis (optional)
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_PASSWORD=

# S3 (optional for cloud uploads)
S3_BACKUP_BUCKET=moneyops-backups
AWS_ACCESS_KEY_ID=AKIAXXXXXXXXXXXXXXXX
AWS_SECRET_ACCESS_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
AWS_REGION=us-east-1
```

### 10.3 Monitoring & Alerts

**Backup Monitoring:**
- Alert if backup fails
- Alert if backup file size < threshold
- Alert if backup older than 25 hours

**Database Monitoring:**
- Alert if database unavailable
- Alert if connection pool exhausted
- Alert if disk usage > 80%

**Example Alert Configuration (Prometheus):**
```yaml
groups:
  - name: backup_alerts
    rules:
      - alert: BackupFailed
        expr: backup_success{job="moneyops"} == 0
        for: 15m
        annotations:
          summary: "Backup failed for {{ $labels.database }}"
          
      - alert: BackupTooOld
        expr: (time() - backup_timestamp{job="moneyops"}) > 90000
        annotations:
          summary: "Backup older than 25 hours for {{ $labels.database }}"
```

### 10.4 Compliance & Audit

**Audit Requirements:**
- Backup completion logs retained for 7 years
- Restore test results documented quarterly
- Access logs for backup storage retained for 3 years

**Compliance Standards:**
- SOC 2 Type II (annual audit)
- GDPR data protection requirements
- Financial data retention policies

### 10.5 Change Log

| Date | Version | Changes | Author |
|------|---------|---------|--------|
| 2025-01-15 | 1.0 | Initial disaster recovery plan | Infrastructure Team |

---

## Document Review & Approval

**Next Review Date:** April 2025

**Approved By:**
- [ ] Infrastructure Lead
- [ ] Backend Lead
- [ ] CTO
- [ ] Security Officer

---

**End of Document**
