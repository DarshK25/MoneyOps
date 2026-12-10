#!/bin/bash
# Verifies Loki, Promtail, Alertmanager, provisioned log alerts, and trace search.
set -u

LOKI=http://localhost:3100
PASSED=0
FAILED=0

pass() { echo -e "\033[0;32mPASS:\033[0m $1 $2"; PASSED=$((PASSED + 1)); }
fail() { echo -e "\033[0;31mFAIL:\033[0m $1 $2"; FAILED=$((FAILED + 1)); }

check() {
  local name=$1 url=$2 expected=$3
  if curl -fsS "$url" | grep -q "$expected"; then pass "$name"; else fail "$name"; fi
}

wait_for_line() {
  local query=$1 needle=$2 deadline=$((SECONDS + ${3:-60}))
  while [ $SECONDS -lt $deadline ]; do
    local end_ns=$(( $(date +%s) * 1000000000 ))
    local start_ns=$(( end_ns - 300000000000 ))
    local encoded
    encoded=$(python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "$query" 2>/dev/null || echo "$query")
    if curl -fsS "$LOKI/loki/api/v1/query_range?query=$encoded&start=$start_ns&end=$end_ns&limit=100" | grep -q "$needle"; then
      return 0
    fi
    sleep 3
  done
  return 1
}

echo "=== MoneyOps Log Aggregation Test ==="
check "Loki ready" "$LOKI/ready" "ready"
check "Promtail ready" "http://localhost:9080/ready" "ready"
check "Alertmanager healthy" "http://localhost:9093/-/healthy" "OK"

TRACE_ID="gap022-$(date +%s)-$RANDOM"
NOW_NS="$(( $(date +%s) * 1000000000 ))"
BODY=$(printf '{"streams":[{"stream":{"service":"log-verification","level":"info","trace_id":"%s","org_id":"org-verification"},"values":[["%s","GAP-022 log aggregation verification"]]}]}' "$TRACE_ID" "$NOW_NS")
if curl -fsS -X POST -H 'Content-Type: application/json' --data "$BODY" "$LOKI/loki/api/v1/push" >/dev/null; then
  pass "Loki push accepted"
else
  fail "Loki push accepted"
fi

if wait_for_line '{service="log-verification"}' "$TRACE_ID" 60; then
  pass "Log searchable within 60s" "trace_id=$TRACE_ID"
else
  fail "Log searchable within 60s" "trace_id=$TRACE_ID"
fi

if wait_for_line "{service=\"log-verification\", trace_id=\"$TRACE_ID\"}" "GAP-022 log aggregation verification" 15; then
  pass "Search by trace_id"
else
  fail "Search by trace_id"
fi

if curl -fsS "$LOKI/loki/api/v1/label/service/values" | grep -q "log-verification"; then
  pass "Service label indexed"
else
  fail "Service label indexed"
fi

RULES=$(curl -fsS "$LOKI/loki/api/v1/rules" | grep -c -- '- alert:')
if [ "$RULES" -ge 2 ]; then
  pass "Log alert rules loaded" "($RULES rules)"
else
  fail "Log alert rules loaded" "(found $RULES)"
fi

CONTAINER=moneyops-log-verification
DOCKER_TRACE="gap022-docker-$(date +%s)-$RANDOM"
docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
DOCKER_LOG="{\"level\":\"info\",\"message\":\"GAP-022 promtail verification\",\"trace_id\":\"$DOCKER_TRACE\",\"org_id\":\"org-verification\"}"
if docker run -d --name "$CONTAINER" --label com.docker.compose.service=log-verification alpine:3.20 sh -c "echo '$DOCKER_LOG'; sleep 120" >/dev/null 2>&1; then
  sleep 5
  if wait_for_line '{service="log-verification"}' "$DOCKER_TRACE" 120; then
    pass "Promtail ships container logs" "trace_id=$DOCKER_TRACE"
  else
    fail "Promtail ships container logs" "trace_id=$DOCKER_TRACE"
  fi
else
  fail "Promtail ships container logs" "(docker run failed)"
fi
docker rm -f "$CONTAINER" >/dev/null 2>&1 || true

GRAFANA_AUTH="${GRAFANA_ADMIN_USER:-admin}:${GRAFANA_ADMIN_PASSWORD:-admin}"
if curl -fsS -u "$GRAFANA_AUTH" http://localhost:3001/api/datasources 2>/dev/null | grep -q '"type":"loki"'; then
  pass "Grafana Loki datasource"
  if curl -fsS -u "$GRAFANA_AUTH" 'http://localhost:3001/api/search?query=Logs' 2>/dev/null | grep -q '"uid":"moneyops-logs"'; then
    pass "Grafana logs dashboard"
  else
    fail "Grafana logs dashboard"
  fi
else
  echo "SKIP: Grafana Loki datasource (Grafana is not reachable)"
fi

echo ""
echo "Passed: $PASSED  Failed: $FAILED"
exit "$FAILED"
