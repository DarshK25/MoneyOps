# OpenTelemetry Distributed Tracing

This document describes the OpenTelemetry distributed tracing implementation across all MoneyOps services.

## Overview

All 5 MoneyOps backend services now emit OpenTelemetry traces that propagate across service boundaries:
- **Backend** (Java Spring Boot)
- **API Gateway** (Java Spring Cloud Gateway)
- **AI Gateway** (Python FastAPI)
- **Voice Service** (Python)

Traces are exported to Jaeger via OTLP (OpenTelemetry Protocol) and can be viewed at http://localhost:16686

## Architecture

```
Voice Service → AI Gateway → Backend → PostgreSQL
      ↓             ↓           ↓
   [spans]      [spans]     [spans]
      ↓             ↓           ↓
      └─────────────┴───────────┘
                    ↓
            Jaeger Collector (OTLP)
                    ↓
              Jaeger UI (16686)
```

## Implementation Details

### 1. Backend (Java Spring Boot)

**Dependencies** (`pom.xml`):
- `micrometer-tracing-bridge-otel` - Micrometer to OpenTelemetry bridge
- `opentelemetry-exporter-otlp` - OTLP exporter
- `opentelemetry-instrumentation-annotations` - Custom span annotations
- `logstash-logback-encoder` - Structured logging with trace IDs

**Configuration**:
- `OpenTelemetryConfig.java` - OpenTelemetry SDK configuration
- `TracingFilter.java` - Inject trace_id and span_id into MDC for logging
- `logback-spring.xml` - Structured logging with trace context
- `application.yml` - OTLP endpoint and sampling configuration

**Features**:
- Auto-instrumentation for HTTP, JDBC, Redis, Kafka
- W3C Trace Context propagation
- Trace IDs in all log statements
- Custom span support via `@WithSpan` annotation

### 2. API Gateway (Java Spring Cloud Gateway)

**Dependencies** (`pom.xml`):
- `micrometer-tracing-bridge-otel` - Micrometer to OpenTelemetry bridge
- `opentelemetry-exporter-otlp` - OTLP exporter

**Configuration**:
- `OpenTelemetryConfig.java` - OpenTelemetry SDK configuration
- `TracingFilter.java` - WebFlux-compatible global filter for trace context
- `application.yml` - OTLP endpoint and sampling configuration

**Features**:
- Auto-instrumentation for HTTP requests
- Trace context propagation through gateway routes
- Trace IDs in response headers (`X-Trace-Id`)

### 3. AI Gateway (Python FastAPI)

**Dependencies** (`requirements.txt`):
- `opentelemetry-api` - OpenTelemetry API
- `opentelemetry-sdk` - OpenTelemetry SDK
- `opentelemetry-exporter-otlp` - OTLP exporter
- `opentelemetry-instrumentation-fastapi` - FastAPI auto-instrumentation
- `opentelemetry-instrumentation-httpx` - HTTP client instrumentation
- `opentelemetry-instrumentation-redis` - Redis instrumentation
- `opentelemetry-instrumentation-grpc` - gRPC instrumentation

**Configuration**:
- `app/utils/otel_config.py` - OpenTelemetry setup and helpers
- `app/utils/logger.py` - Trace ID injection into structured logs
- `app/main.py` - Initialize tracing at startup

**Features**:
- Auto-instrumentation for FastAPI, HTTP, Redis, gRPC
- W3C Trace Context propagation
- Trace IDs in all log statements
- Custom span helpers for LLM operations

### 4. Voice Service (Python)

**Dependencies** (`requirements.txt`):
- `opentelemetry-api` - OpenTelemetry API
- `opentelemetry-sdk` - OpenTelemetry SDK
- `opentelemetry-exporter-otlp` - OTLP exporter
- `opentelemetry-instrumentation-httpx` - HTTP client instrumentation
- `opentelemetry-instrumentation-aiohttp` - Async HTTP instrumentation

**Configuration**:
- `app/utils/otel_config.py` - OpenTelemetry setup and helpers
- `app/utils/logger.py` - Trace ID injection into structured logs
- `app/agent/entrypoint.py` - Initialize tracing at startup

**Features**:
- Auto-instrumentation for HTTP clients
- W3C Trace Context propagation
- Trace IDs in all log statements
- Custom span support for voice operations

## Configuration

### Environment Variables

All services support the following environment variables:

- `OTEL_SERVICE_NAME` - Service identifier (default: `moneyops-{service}`)
- `OTEL_EXPORTER_OTLP_ENDPOINT` - OTLP endpoint (default: `http://localhost:4318/v1/traces`)
- `OTEL_SAMPLING_PROBABILITY` - Sampling rate 0.0-1.0 (default: `1.0` for 100%)

### Docker Compose Configuration

The `docker-compose.yml` includes:
- Jaeger all-in-one container with OTLP support
- Environment variables for all services pointing to Jaeger
- Health checks for Jaeger

**Jaeger Endpoints**:
- UI: http://localhost:16686
- OTLP gRPC: localhost:4317
- OTLP HTTP: localhost:4318

## Usage

### Starting Services with Tracing

```bash
# Start all services including Jaeger
docker-compose up -d

# View Jaeger UI
open http://localhost:16686
```

### Viewing Traces

1. Open Jaeger UI at http://localhost:16686
2. Select a service from the dropdown (e.g., `moneyops-backend`)
3. Click "Find Traces"
4. Click on a trace to view the full span tree

### Trace Propagation Example

```
Request: Voice Service → AI Gateway → Backend
Trace ID: 4bf92f3577b34da6a3ce929d0e0e4736

Spans:
├─ moneyops-voice-service: HTTP POST /voice/process (100ms)
│  └─ moneyops-ai-gateway: HTTP POST /api/v1/voice/process (95ms)
│     └─ moneyops-backend: gRPC GetAccountBalance (90ms)
│        └─ postgres: SELECT * FROM accounts (5ms)
```

### Log Correlation

All log statements include `trace_id` and `span_id` fields:

```json
{
  "timestamp": "2024-01-15T10:30:45.123Z",
  "level": "INFO",
  "message": "Processing voice request",
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
  "span_id": "00f067aa0ba902b7",
  "service": "moneyops-ai-gateway"
}
```

### Custom Spans

**Java (Backend/API Gateway)**:
```java
import io.opentelemetry.instrumentation.annotations.WithSpan;

@WithSpan("process_payment")
public void processPayment(Payment payment) {
    // Your code here
}
```

**Python (AI Gateway/Voice Service)**:
```python
from app.utils.otel_config import create_span

with create_span("llm_invocation", {"model": "gpt-4", "tokens": 150}):
    response = await llm.generate(prompt)
```

## Testing

### Integration Tests

**Backend**:
```bash
cd MoneyOps/backend
mvn test -Dtest=TracingIntegrationTest
```

**AI Gateway**:
```bash
cd MoneyOps/ai-gateway
pytest tests/test_tracing.py -v
```

### Manual Testing

1. Start all services with docker-compose
2. Make a request through the API Gateway:
   ```bash
   curl -H "Authorization: Bearer $TOKEN" \
        http://localhost:8002/api/clients
   ```
3. View the trace in Jaeger UI
4. Verify trace context in logs:
   ```bash
   docker logs moneyops-backend 2>&1 | grep trace_id
   ```

## Sampling Strategy

- **Development/Staging**: 100% sampling (`OTEL_SAMPLING_PROBABILITY=1.0`)
- **Production**: Configurable (recommended: 0.1 = 10% for high-volume systems)

## Troubleshooting

### No traces appearing in Jaeger

1. Check Jaeger is running: `curl http://localhost:14269/`
2. Check service logs for OpenTelemetry initialization messages
3. Verify OTLP endpoint configuration
4. Check network connectivity between services and Jaeger

### Trace context not propagating

1. Verify W3C Trace Context headers are present (`traceparent`)
2. Check instrumentation is enabled for HTTP clients
3. Verify no middleware is stripping headers

### High memory usage

1. Reduce sampling probability
2. Adjust batch span processor settings
3. Monitor span export latency

## References

- [OpenTelemetry Documentation](https://opentelemetry.io/docs/)
- [Jaeger Documentation](https://www.jaegertracing.io/docs/)
- [W3C Trace Context Specification](https://www.w3.org/TR/trace-context/)
- [Spring Boot Observability Guide](https://docs.spring.io/spring-boot/docs/current/reference/html/actuator.html#actuator.observability)
