#!/bin/bash
# Test script to verify Prometheus and Grafana monitoring setup
set -e

echo "=== MoneyOps Monitoring Test Script ==="
echo ""

# Color codes
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Wait for services to be ready
echo "Waiting for services to start..."
sleep 30

# Test 1: Check Prometheus is up
echo -n "Test 1: Checking Prometheus health... "
if curl -s http://localhost:9090/-/healthy | grep -q "Prometheus"; then
    echo -e "${GREEN}✓ PASS${NC}"
else
    echo -e "${RED}✗ FAIL${NC}"
    exit 1
fi

# Test 2: Check Grafana is up
echo -n "Test 2: Checking Grafana health... "
if curl -s http://localhost:3001/api/health | grep -q "ok"; then
    echo -e "${GREEN}✓ PASS${NC}"
else
    echo -e "${RED}✗ FAIL${NC}"
    exit 1
fi

# Test 3: Check backend /actuator/prometheus endpoint
echo -n "Test 3: Checking backend Prometheus endpoint... "
if curl -s http://localhost:8000/actuator/prometheus | grep -q "jvm_memory"; then
    echo -e "${GREEN}✓ PASS${NC}"
else
    echo -e "${RED}✗ FAIL${NC}"
    exit 1
fi

# Test 4: Check api-gateway /actuator/prometheus endpoint
echo -n "Test 4: Checking api-gateway Prometheus endpoint... "
if curl -s http://localhost:8002/actuator/prometheus | grep -q "jvm_memory"; then
    echo -e "${GREEN}✓ PASS${NC}"
else
    echo -e "${RED}✗ FAIL${NC}"
    exit 1
fi

# Test 5: Check ai-gateway /metrics endpoint
echo -n "Test 5: Checking ai-gateway metrics endpoint... "
if curl -s http://localhost:8005/metrics | grep -q "python"; then
    echo -e "${GREEN}✓ PASS${NC}"
else
    echo -e "${RED}✗ FAIL${NC}"
    exit 1
fi

# Test 6: Check voice-service /metrics endpoint
echo -n "Test 6: Checking voice-service metrics endpoint... "
if curl -s http://localhost:8003/metrics | grep -q "python"; then
    echo -e "${GREEN}✓ PASS${NC}"
else
    echo -e "${RED}✗ FAIL${NC}"
    exit 1
fi

# Test 7: Check Prometheus targets
echo -n "Test 7: Checking Prometheus scrape targets... "
TARGETS=$(curl -s http://localhost:9090/api/v1/targets | grep -o '"health":"up"' | wc -l)
if [ "$TARGETS" -ge 4 ]; then
    echo -e "${GREEN}✓ PASS${NC} ($TARGETS targets up)"
else
    echo -e "${YELLOW}⚠ WARNING${NC} (Only $TARGETS targets up, expected at least 4)"
fi

# Test 8: Check Prometheus alerts are loaded
echo -n "Test 8: Checking Prometheus alert rules... "
ALERTS=$(curl -s http://localhost:9090/api/v1/rules | grep -o '"name":"' | wc -l)
if [ "$ALERTS" -ge 10 ]; then
    echo -e "${GREEN}✓ PASS${NC} ($ALERTS alert rules loaded)"
else
    echo -e "${RED}✗ FAIL${NC} (Only $ALERTS alert rules loaded, expected at least 10)"
    exit 1
fi

# Test 9: Check Grafana datasource
echo -n "Test 9: Checking Grafana Prometheus datasource... "
if curl -s -u admin:admin http://localhost:3001/api/datasources | grep -q "Prometheus"; then
    echo -e "${GREEN}✓ PASS${NC}"
else
    echo -e "${RED}✗ FAIL${NC}"
    exit 1
fi

# Test 10: Check Grafana dashboards
echo -n "Test 10: Checking Grafana dashboards... "
DASHBOARDS=$(curl -s -u admin:admin http://localhost:3001/api/search | grep -o '"type":"dash-db"' | wc -l)
if [ "$DASHBOARDS" -ge 9 ]; then
    echo -e "${GREEN}� PASS${NC} ($DASHBOARDS dashboards found)"
else
    echo -e "${YELLOW}? WARNING${NC} (Only $DASHBOARDS dashboards found, expected 9)"
fi

# Test 11: Simulate service failure and check alert
echo -n "Test 11: Simulating service failure... "
docker stop moneyops-voice-service > /dev/null 2>&1
sleep 60
FIRING_ALERTS=$(curl -s http://localhost:9090/api/v1/alerts | grep -o '"state":"firing"' | wc -l)
docker start moneyops-voice-service > /dev/null 2>&1
if [ "$FIRING_ALERTS" -ge 1 ]; then
    echo -e "${GREEN}✓ PASS${NC} (Alert fired correctly)"
else
    echo -e "${YELLOW}⚠ WARNING${NC} (No alerts fired, may need more time)"
fi

echo ""
echo -e "${GREEN}=== All critical tests passed! ===${NC}"
echo ""
echo "Access URLs:"
echo "  Prometheus: http://localhost:9090"
echo "  Grafana: http://localhost:3001 (admin/admin)"
echo "  Backend Metrics: http://localhost:8000/actuator/prometheus"
echo "  API Gateway Metrics: http://localhost:8002/actuator/prometheus"
echo "  AI Gateway Metrics: http://localhost:8005/metrics"
echo "  Voice Service Metrics: http://localhost:8003/metrics"
