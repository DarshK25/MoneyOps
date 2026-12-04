# MoneyOps Performance Benchmarking Suite

Comprehensive performance testing and benchmarking suite for MoneyOps system.

## Overview

This suite consolidates all performance benchmarks (GAP-008, 010, 011, 012) and implements load testing scenarios to validate system performance under various conditions.

## Components

### 1. Load Testing (`locustfile.py` + `run_load_tests.py`)

Implements three critical load testing scenarios using Locust:

#### Scenario 1: 100 Concurrent Users
- **Goal**: Measure throughput, latency, and error rate under concurrent load
- **Configuration**: 100 users, realistic usage patterns
- **Duration**: 2 minutes (60s in quick mode)
- **Success Criteria**:
  - Error rate < 5%
  - P95 latency < 2000ms
  - Throughput > 50 req/s

#### Scenario 2: Sustained Load (1000 req/min)
- **Goal**: Measure system stability over extended period
- **Configuration**: 1000 requests/minute sustained
- **Duration**: 10 minutes (3 minutes in quick mode)
- **Success Criteria**:
  - Error rate < 2%
  - P99 latency < 3000ms
  - Consistent performance over time

#### Scenario 3: Spike Test (500 → 2000 req/min)
- **Goal**: Measure system recovery during traffic spikes
- **Configuration**: 
  - Phase 1: 500 req/min baseline
  - Phase 2: 2000 req/min spike
  - Phase 3: Return to baseline
- **Success Criteria**:
  - Error rate during spike < 10%
  - System recovers to baseline performance

### 2. Consolidated Benchmarks (`consolidated_benchmarks.py`)

Unifies existing performance benchmarks:

#### GAP-008: Semantic Cache Performance
- Cache hit rate measurement
- Cold vs hot latency comparison
- Token savings calculation
- Cost optimization metrics

#### GAP-010: RAG Chunking Performance
- Document processing throughput
- Chunk generation efficiency
- Fragmentation analysis
- Strategy comparison

#### GAP-011: Intelligence Service Performance
- Benchmark comparison accuracy
- Multi-industry support
- Response time optimization

#### GAP-012: System Resource Utilization
- CPU usage monitoring
- Memory consumption tracking
- Disk and network I/O metrics

## Installation

```bash
cd MoneyOps/tests/performance
pip install -r requirements.txt
```

## Usage

### Run All Load Tests

```bash
# Full test suite (may take 20+ minutes)
python run_load_tests.py --host http://localhost:8002

# Quick validation mode (5-10 minutes)
python run_load_tests.py --host http://localhost:8002 --quick

# Custom output location
python run_load_tests.py --host http://localhost:8002 --report /path/to/report.json
```

### Run Consolidated Benchmarks

```bash
# Run all performance benchmarks
python consolidated_benchmarks.py --output-dir ./benchmark_results
```

### Run Individual Locust Tests

```bash
# Interactive web UI
locust -f locustfile.py --host http://localhost:8002

# Headless mode with specific parameters
locust -f locustfile.py --host http://localhost:8002 --headless -u 100 -r 10 -t 60s
```

## Output

### Load Test Report Format

The load test generates a JSON report at `c:/MoneyOps/.agents/tasks/milestone-2/LOAD_TEST_REPORT.json`:

```json
{
  "scenarios": [
    {
      "name": "100_concurrent_users",
      "throughput_rps": 75.5,
      "latency_p50_ms": 150,
      "latency_p95_ms": 450,
      "latency_p99_ms": 650,
      "error_rate": 2.3,
      "passed": true
    },
    {
      "name": "sustained_load_1000rpm",
      "throughput_rps": 16.8,
      "latency_p50_ms": 100,
      "latency_p95_ms": 300,
      "latency_p99_ms": 500,
      "error_rate": 0.5,
      "passed": true
    },
    {
      "name": "spike_test_500_to_2000rpm",
      "throughput_rps": 33.2,
      "latency_p50_ms": 200,
      "latency_p95_ms": 800,
      "latency_p99_ms": 1200,
      "error_rate": 5.1,
      "passed": true
    }
  ],
  "system_stable": true,
  "timestamp": "2024-01-15 10:30:00",
  "host": "http://localhost:8002"
}
```

### Benchmark Report Format

Consolidated benchmarks generate individual reports for each GAP requirement plus a summary:

- `cache_benchmark_report.json` - GAP-008 results
- `rag_benchmark_report.json` - GAP-010 results
- `intelligence_benchmark_report.json` - GAP-011 results
- `system_benchmark_report.json` - GAP-012 results
- `CONSOLIDATED_BENCHMARK_REPORT.json` - Summary of all benchmarks

## Metrics Measured

### Throughput
- Requests per second (req/s)
- Documents/chunks processed per second

### Latency
- P50 (median) response time
- P95 (95th percentile) response time
- P99 (99th percentile) response time

### Reliability
- Error rate (%)
- Cache hit rate (%)
- System stability over time

### Resource Utilization
- CPU usage (%)
- Memory consumption (MB/%)
- Disk and network I/O

### Recovery
- Recovery time after spike (ms)
- Latency normalization rate

## Integration with CI/CD

The test suite is designed for automated execution:

```bash
# Exit code 0 if all tests pass, 1 if any fail
python run_load_tests.py --host http://staging.example.com --quick
echo $?  # Check exit code

# Run benchmarks
python consolidated_benchmarks.py
echo $?  # Check exit code
```

## Prerequisites

Before running load tests:

1. **System must be running**: Start all services via docker-compose
   ```bash
   cd MoneyOps
   docker-compose up -d
   ```

2. **Wait for health checks**: Ensure all services are healthy
   ```bash
   docker-compose ps
   ```

3. **Redis and dependencies**: Cache and queue services must be operational

## Troubleshooting

### Locust not found
```bash
pip install locust
```

### Connection refused
- Verify services are running: `docker-compose ps`
- Check API Gateway is on port 8002: `curl http://localhost:8002/actuator/health`

### High error rates
- Check service logs: `docker-compose logs ai-gateway backend`
- Verify Redis connection: `docker-compose logs redis`
- Check resource constraints: `docker stats`

### Import errors in consolidated benchmarks
- Ensure you're running from the correct directory
- Verify ai-gateway dependencies are installed
- Check Python path includes ai-gateway module

## Performance Targets

Based on Milestone 2 requirements:

- **Throughput**: > 50 req/s sustained
- **Latency P95**: < 2 seconds for API calls
- **Latency P99**: < 3 seconds for API calls
- **Error Rate**: < 5% under load
- **System Stability**: < 2% error rate sustained
- **Cache Hit Rate**: > 70%
- **Recovery**: < 20% latency increase post-spike

## Related Documentation

- [Milestone 2 Requirements](../../../docs/MILESTONE_2_SPEC.md)
- [GAP Tracker](../../../.planning/GAP_TRACKER.md)
- [OpenTelemetry Tracing](../../../MoneyOps/OPENTELEMETRY_TRACING.md)
- [Docker Compose Setup](../../../MoneyOps/docker-compose.yml)
