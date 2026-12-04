# MoneyOps E2E Test Suite

End-to-End tests for MoneyOps full user workflows using TestContainers for infrastructure.

## Overview

This test suite validates complete user workflows from voice commands through the entire system stack to database persistence and notifications.

## Test Scenarios

### Test 1: Voice Create Invoice
- **Flow**: Voice → "Create invoice for ABC Corp, $5000" → Database verification → Notification check
- **Validates**: Voice command processing, invoice creation, MongoDB persistence, voice context preservation

### Test 2: Voice Query Outstanding Balance
- **Flow**: Voice → "What's my outstanding balance?" → Financial data retrieval → Response verification
- **Validates**: Query processing, financial calculations, data aggregation

### Test 3: Voice Record Payment
- **Flow**: Voice → "Record payment of $2000 for invoice #123" → Payment recording → Status update
- **Validates**: Payment processing, invoice updates, balance calculations

### Test 4: Multi-turn Conversation
- **Flow**: Create client → Create invoice → Send invoice → Record payment
- **Validates**: Complete workflow, state management, multi-step transactions

### Test 5: RAG-Enhanced Query
- **Flow**: Voice → "Show me all overdue invoices" → RAG retrieval → Response generation
- **Validates**: RAG integration, semantic search, query understanding

## Infrastructure

Uses TestContainers to spin up real service instances:
- **PostgreSQL**: User data, transactions
- **MongoDB**: Invoices, clients, documents
- **Kafka**: Event streaming
- **Redis**: Caching, sessions

## Running Tests

```bash
# From the e2e directory
mvn clean test

# Run specific test
mvn test -Dtest=MoneyOpsE2ETest#test1_VoiceCreateInvoice_VerifyDatabaseAndNotification

# Generate report only
mvn test -Dtest=MoneyOpsE2ETest
```

## Test Report

After running tests, a JSON report is generated at:
```
c:\MoneyOps\.agents\tasks\milestone-2\E2E_TEST_REPORT.json
```

Report format:
```json
{
  "success_rate": 95.0,
  "tests_passed": 19,
  "tests_total": 20,
  "average_latency_ms": 450.0,
  "scenarios": [
    {
      "name": "Test 1: Voice Create Invoice",
      "passed": true,
      "latency_ms": 523,
      "details": "Invoice created and verified in 523ms"
    }
  ],
  "timestamp": "2024-01-15T10:30:45",
  "org_id": "test-org-uuid"
}
```

## Metrics Tracked

- **Success Rate**: Percentage of tests passed (target: >95%)
- **Latency**: End-to-end latency per workflow
- **Service Interactions**: Verification of all service calls
- **Data Consistency**: Database state validation

## Requirements

- Java 17+
- Maven 3.8+
- Docker (for TestContainers)
- 4GB RAM minimum (for containers)

## Configuration

Test configuration is in `src/test/resources/application-test.yml`.

TestContainers will automatically:
- Download required Docker images
- Start containers
- Configure connection properties
- Clean up after tests

## Troubleshooting

### Containers not starting
- Ensure Docker is running
- Check available disk space
- Increase Docker memory limit

### Tests timing out
- Increase `@SpringBootTest` timeout
- Check network connectivity
- Review container logs

### Port conflicts
- Tests use random ports via `server.port: 0`
- TestContainers manages container ports automatically

## CI/CD Integration

The test suite is designed for CI/CD pipelines:
- No manual setup required
- Automatic cleanup
- JSON report for parsing
- Exit codes for pass/fail

```yaml
# Example GitHub Actions
- name: Run E2E Tests
  run: |
    cd MoneyOps/tests/e2e
    mvn clean test
    cat ../../.agents/tasks/milestone-2/E2E_TEST_REPORT.json
```

## Notes

- Tests are order-dependent (using `@Order`)
- Each test is isolated with unique organization IDs
- Containers are shared across tests for performance
- Report is generated in `@AfterAll` hook
