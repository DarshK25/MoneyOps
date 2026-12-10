# MoneyOps Monitoring & Alerting

This directory contains the Prometheus + Grafana + Loki observability setup for MoneyOps.

## Components

### Prometheus
- **Port**: 9090
- **Config**: `prometheus/prometheus.yml`
- **Alert Rules**: `prometheus/alerts.yml`
- **Scrapes**: backend, api-gateway, ai-gateway, voice-service, redis, kafka

### Grafana
- **Port**: 3001
- **Default Credentials**: admin/admin
- **Provisioning**: `grafana/provisioning/`
- **Datasources**: Prometheus, Loki
- **Dashboards**: `grafana-dashboards/`

### Loki + Promtail
- **Loki Port**: 3100
- **Promtail Port**: 9080
- **Config**: `loki/loki-config.yml`, `promtail/promtail-config.yml`
- **Log Alerts**: `loki/rules/fake/moneyops-logs.yml`
- **Shipping**: Promtail tails Docker container stdout for every compose service
- **Labels**: `service`, `container`, `project`, `level`, `org_id`, `trace_id`
- **Retention**: 30 days for all logs, 90 days for `level=error|critical|fatal`

### Alertmanager
- **Port**: 9093
- **Config**: `alertmanager/alertmanager.yml`
- **Receives**: Prometheus metric alerts and Loki log alerts
- **Receivers**: default no-op receiver; add Slack/PagerDuty/webhook in `alertmanager.yml`

### Exporters
- **Redis Exporter**: Port 9121
- **Kafka Exporter**: Port 9308

## Dashboards

1. **System Overview** (`01-system-overview.json`)
   - Request rate, error rate, latency across all services

2. **Business Metrics** (`02-business-metrics.json`)
   - Invoices created, payments recorded, AI agent executions

3. **API Performance** (`03-api-performance.json`)
   - Per-endpoint metrics, response times

4. **Database** (`04-database.json`)
   - PostgreSQL connection pool, query performance, MongoDB metrics

5. **Kafka** (`05-kafka.json`)
   - Consumer lag, producer metrics, topic metrics

6. **Cache** (`06-cache.json`)
   - Redis metrics, semantic cache hit rate

7. **AI/RAG** (`07-ai-rag.json`)
   - RAG query performance, embedding operations, agent execution time

8. **Outbox** (`08-outbox.json`)
   - Unpublished event count, publishing lag, retry metrics

9. **Logs and Log Alerts** (`09-logs.json`)
   - Error count, log volume by service, error/critical stream, trace-correlated search

## Log Search

- By service: `{service="ai-gateway"}`
- By org: `{service="ai-gateway", org_id="<uuid>"}`
- By trace: `{service="ai-gateway", trace_id="<trace-id>"}`
- Errors: `{level=~"(?i)error|critical|fatal"}`

## Alert Rules

### P0 (Critical)
- Service down (> 1 minute)
- Error rate > 5% (> 5 minutes)
- Database connection pool exhausted (> 90% for 2 minutes)
- Outbox lag > 30 seconds (> 5 minutes)
- Kafka consumer lag > 100 messages (> 5 minutes)

### P1 (Warning)
- High latency (p95 > 1s for 10 minutes)
- Low cache hit rate (< 70% for 10 minutes)
- High memory usage (> 85% for 5 minutes)
- High CPU usage (> 80% for 10 minutes)
- Outbox events accumulating (> 50 for 10 minutes)
- High LLM error rate (> 10% for 5 minutes)

### P2 (Info)
- Disk space low (< 20% for 15 minutes)
- Slow database queries (p95 > 2s for 15 minutes)
- Slow RAG retrieval (p95 > 3s for 15 minutes)

## Custom Metrics

### Backend (Java/Spring Boot)
Exposed at `/actuator/prometheus`:
- `outbox_unpublished_count` - Number of unpublished events
- `outbox_publishing_lag_seconds` - Time since oldest unpublished event
- `redis_cache_hits_total` - Cache hits
- `redis_cache_misses_total` - Cache misses
- `semantic_cache_hit_rate` - Semantic cache hit rate (0-100)
- `business_invoices_created_total` - Invoices created
- `business_payments_recorded_total` - Payments recorded
- `agent_execution_total` - AI agent executions
- `agent_execution_duration_seconds` - Agent execution time

### Python Services (ai-gateway, voice-service)
Exposed at `/metrics`:
- `llm_invocation_total` - LLM invocations
- `llm_invocation_errors_total` - LLM errors
- `llm_invocation_duration_seconds` - LLM latency
- `rag_query_total` - RAG queries
- `rag_retrieval_latency_seconds` - RAG retrieval latency
- `embedding_operations_total` - Embedding operations
- `agent_execution_total` - Agent executions
- `agent_execution_duration_seconds` - Agent execution time
- `redis_cache_hits_total` - Cache hits
- `redis_cache_misses_total` - Cache misses

## Health Checks

All services expose health checks with dependency status:

### Backend
- **Endpoint**: `/actuator/health`
- **Checks**: PostgreSQL, MongoDB, Redis, Kafka

### API Gateway
- **Endpoint**: `/actuator/health`
- **Checks**: Redis, Circuit breakers

### AI Gateway
- **Endpoint**: `/api/v1/health`
- **Checks**: Redis, MongoDB, Backend gRPC

### Voice Service
- **Endpoint**: `/health/ready`
- **Checks**: STT ready, TTS ready, AI Gateway reachable

## Testing

Run the monitoring test script to verify setup:

```bash
# Linux/Mac
bash monitoring/test-monitoring.sh

# Windows
powershell -File monitoring/test-monitoring.ps1
```

The test script verifies:
1. Prometheus is running
2. Grafana is running
3. All service metrics endpoints are accessible
4. Prometheus is scraping all targets
5. Alert rules are loaded
6. Grafana datasource is configured
7. Grafana dashboards are loaded
8. Alerts fire correctly (simulates failure)

## Accessing the UI

- **Prometheus**: http://localhost:9090
- **Grafana**: http://localhost:3001 (admin/admin)

## Scrape Configuration

Prometheus scrapes every 15 seconds:
- `backend:8000/actuator/prometheus`
- `api-gateway:8002/actuator/prometheus`
- `ai-gateway:8005/metrics`
- `voice-service:8003/metrics`
- `redis-exporter:9121`
- `kafka-exporter:9308`

## Data Retention

- Prometheus: 15 days
- Grafana: Persistent volume

## Troubleshooting

### Services not showing in Prometheus targets
1. Check service is running: `docker ps`
2. Check service logs: `docker logs <container>`
3. Test metrics endpoint: `curl http://localhost:<port>/actuator/prometheus`

### Grafana dashboards not loading
1. Check provisioning config: `grafana/provisioning/dashboards/dashboards.yml`
2. Check dashboard files in: `grafana-dashboards/`
3. Check Grafana logs: `docker logs moneyops-grafana`

### Alerts not firing
1. Check alert rules: `prometheus/alerts.yml`
2. View alerts in Prometheus UI: http://localhost:9090/alerts
3. Check Prometheus logs: `docker logs moneyops-prometheus`

### Metrics not appearing
1. Verify service is exposing metrics endpoint
2. Check Prometheus scrape config: `prometheus/prometheus.yml`
3. View targets in Prometheus UI: http://localhost:9090/targets
