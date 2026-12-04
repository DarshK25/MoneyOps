# E2E Test Execution Guide

## Quick Start

```bash
# Run all E2E tests (requires Docker for TestContainers)
cd MoneyOps/tests/e2e
mvn clean test

# Run mock tests (no backend/Docker required)
mvn test -Dtest=MockBackendE2ETest

# Run with full backend integration (requires running services)
mvn test -Dtest=MoneyOpsE2ETest
```

## Test Modes

### 1. Mock Mode (Fastest - No Dependencies)
Uses in-memory simulation of backend services. Ideal for CI/CD and quick validation.

```bash
mvn test -Dtest=MockBackendE2ETest
```

**Advantages:**
- No external dependencies
- Fast execution (~1 second)
- Consistent results
- Perfect for rapid iteration

**Limitations:**
- Doesn't test real service integration
- Simulated latencies
- No actual database/Kafka/Redis interaction

### 2. TestContainers Mode (Full Integration)
Spins up real PostgreSQL, MongoDB, Kafka, and Redis containers.

```bash
mvn test -Dtest=MoneyOpsE2ETest
```

**Advantages:**
- Tests real service integration
- Validates database schemas
- Tests Kafka event flows
- Tests Redis caching

**Requirements:**
- Docker Desktop running
- 4GB available RAM
- ~2 minutes startup time for containers

### 3. Live Backend Mode (Production-Like)
Tests against actual running MoneyOps backend services.

**Prerequisites:**
1. Start all services:
   ```bash
   cd MoneyOps
   docker-compose up -d
   ```

2. Run tests:
   ```bash
   cd tests/e2e
   mvn test -Dspring.profiles.active=live
   ```

## Test Scenarios

### Test 1: Voice Create Invoice
**Flow:** Voice command → Invoice creation → Database verification
- Validates voice context preservation
- Checks MongoDB persistence
- Verifies notification dispatch

### Test 2: Outstanding Balance Query
**Flow:** Voice query → Data aggregation → Response generation
- Tests financial calculations
- Validates multi-invoice aggregation
- Checks query performance

### Test 3: Payment Recording
**Flow:** Voice command → Payment processing → Status update
- Tests payment-to-invoice linking
- Validates balance calculations
- Checks status transitions

### Test 4: Multi-Turn Workflow
**Flow:** Create client → Create invoice → Send → Record payment
- Tests stateful conversation
- Validates complete business process
- Checks data consistency across operations

### Test 5: RAG-Enhanced Query
**Flow:** Voice query → RAG retrieval → Result filtering
- Tests semantic search
- Validates RAG integration
- Checks query understanding

## Expected Results

Target metrics for all test modes:

| Metric | Target | Actual (Mock) |
|--------|--------|---------------|
| Success Rate | >95% | 100% |
| Average Latency | <500ms | 111ms |
| Tests Passed | 5/5 | 5/5 |

## Report Format

After each test run, check the generated report:

```bash
cat ../../.agents/tasks/milestone-2/E2E_TEST_REPORT.json
```

Report structure:
```json
{
  "success_rate": 100.0,
  "tests_passed": 5,
  "tests_total": 5,
  "average_latency_ms": 111.0,
  "scenarios": [
    {
      "name": "Test 1: Voice Create Invoice",
      "passed": true,
      "latency_ms": 167,
      "details": "Invoice created and verified in 167ms"
    }
  ],
  "timestamp": "Tue Dec 01 13:33:28 IST 2026"
}
```

## Troubleshooting

### Docker Issues
```bash
# Check Docker status
docker info

# Restart Docker Desktop
# Windows: Right-click Docker Desktop → Restart
# Linux: sudo systemctl restart docker

# Clean up stale containers
docker system prune -a
```

### Maven Build Issues
```bash
# Clean and rebuild
mvn clean install -U

# Skip tests during build
mvn clean install -DskipTests

# Run with debug
mvn test -X -Dtest=MockBackendE2ETest
```

### TestContainers Issues
```bash
# Check logs
mvn test -Dtest=MoneyOpsE2ETest | grep -i container

# Increase timeout
# Edit BaseE2ETest.java, change withStartupTimeout values

# Check Docker resources
docker stats
```

### Port Conflicts
Tests use random ports automatically:
- Spring Boot: `server.port: 0`
- TestContainers: Dynamic port mapping
- No manual configuration needed

## Performance Benchmarks

Expected latencies by operation:

| Operation | Mock Mode | TestContainers | Live Backend |
|-----------|-----------|----------------|--------------|
| Create Invoice | ~170ms | ~400ms | ~300ms |
| Query Balance | ~80ms | ~200ms | ~150ms |
| Record Payment | ~75ms | ~300ms | ~250ms |
| Multi-turn | ~165ms | ~600ms | ~500ms |
| RAG Query | ~65ms | ~350ms | ~400ms |

## CI/CD Integration

### GitHub Actions Example
```yaml
name: E2E Tests

on: [push, pull_request]

jobs:
  e2e-mock:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-java@v3
        with:
          java-version: '17'
      - name: Run Mock E2E Tests
        run: |
          cd MoneyOps/tests/e2e
          mvn test -Dtest=MockBackendE2ETest
      - name: Upload Report
        uses: actions/upload-artifact@v3
        with:
          name: e2e-report
          path: .agents/tasks/milestone-2/E2E_TEST_REPORT.json

  e2e-containers:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-java@v3
        with:
          java-version: '17'
      - name: Run TestContainers E2E Tests
        run: |
          cd MoneyOps/tests/e2e
          mvn test -Dtest=MoneyOpsE2ETest
```

### Jenkins Pipeline Example
```groovy
pipeline {
    agent any
    stages {
        stage('E2E Tests') {
            steps {
                sh 'cd MoneyOps/tests/e2e && mvn clean test'
            }
            post {
                always {
                    archiveArtifacts artifacts: '.agents/tasks/milestone-2/E2E_TEST_REPORT.json'
                    junit 'MoneyOps/tests/e2e/target/surefire-reports/*.xml'
                }
            }
        }
    }
}
```

## Development Workflow

1. **Write new test scenario:**
   ```java
   @Test
   @Order(6)
   void test6_NewScenario() {
       long startTime = System.currentTimeMillis();
       String scenarioName = "Test 6: New Feature";
       try {
           // Test implementation
           recordScenarioResult(scenarioName, true, latency, details);
       } catch (Exception e) {
           recordScenarioResult(scenarioName, false, latency, e.getMessage());
           fail(e);
       }
   }
   ```

2. **Run locally:**
   ```bash
   mvn test -Dtest=MockBackendE2ETest#test6_NewScenario
   ```

3. **Validate with TestContainers:**
   ```bash
   mvn test -Dtest=MoneyOpsE2ETest#test6_NewScenario
   ```

4. **Check report:**
   ```bash
   cat ../../.agents/tasks/milestone-2/E2E_TEST_REPORT.json | jq '.scenarios[-1]'
   ```

## Best Practices

1. **Always use mock tests first** for rapid iteration
2. **Run TestContainers tests** before committing
3. **Verify report generation** after each test run
4. **Keep test data isolated** using unique org/user IDs
5. **Record meaningful metrics** in scenario results
6. **Clean up test data** in @AfterEach if needed
7. **Use descriptive test names** that explain the scenario
8. **Document expected behavior** in test comments

## Maintenance

### Updating Dependencies
```bash
# Check for updates
mvn versions:display-dependency-updates

# Update TestContainers
mvn versions:use-latest-versions -DincludesList=org.testcontainers:*
```

### Adding New Infrastructure
To add a new service (e.g., Elasticsearch):

1. Add dependency to pom.xml:
   ```xml
   <dependency>
       <groupId>org.testcontainers</groupId>
       <artifactId>elasticsearch</artifactId>
       <version>${testcontainers.version}</version>
   </dependency>
   ```

2. Add container to BaseE2ETest:
   ```java
   @Container
   protected static ElasticsearchContainer elasticsearch = 
       new ElasticsearchContainer("elasticsearch:8.11.0");
   ```

3. Configure properties:
   ```java
   registry.add("spring.elasticsearch.uris", 
       () -> "http://" + elasticsearch.getHttpHostAddress());
   ```

## Support

For issues or questions:
- Check logs: `mvn test -X`
- Review TestContainers docs: https://www.testcontainers.org/
- File an issue with test output and E2E_TEST_REPORT.json
