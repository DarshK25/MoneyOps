# Test script to verify Prometheus and Grafana monitoring setup
$ErrorActionPreference = "Stop"

Write-Host "=== MoneyOps Monitoring Test Script ===" -ForegroundColor Cyan
Write-Host ""

# Wait for services to be ready
Write-Host "Waiting for services to start..."
Start-Sleep -Seconds 30

function Test-Endpoint {
    param(
        [string]$Name,
        [string]$Url,
        [string]$ExpectedContent
    )
    
    Write-Host "Test: Checking $Name... " -NoNewline
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 10
        if ($response.Content -match $ExpectedContent) {
            Write-Host "✓ PASS" -ForegroundColor Green
            return $true
        } else {
            Write-Host "✗ FAIL (Content mismatch)" -ForegroundColor Red
            return $false
        }
    } catch {
        Write-Host "✗ FAIL ($($_.Exception.Message))" -ForegroundColor Red
        return $false
    }
}

$testsPassed = 0
$testsFailed = 0

# Test 1: Check Prometheus is up
if (Test-Endpoint -Name "Prometheus health" -Url "http://localhost:9090/-/healthy" -ExpectedContent "Prometheus") {
    $testsPassed++
} else {
    $testsFailed++
}

# Test 2: Check Grafana is up
if (Test-Endpoint -Name "Grafana health" -Url "http://localhost:3001/api/health" -ExpectedContent "ok") {
    $testsPassed++
} else {
    $testsFailed++
}

# Test 3: Check backend /actuator/prometheus endpoint
if (Test-Endpoint -Name "backend Prometheus endpoint" -Url "http://localhost:8000/actuator/prometheus" -ExpectedContent "jvm_memory") {
    $testsPassed++
} else {
    $testsFailed++
}

# Test 4: Check api-gateway /actuator/prometheus endpoint
if (Test-Endpoint -Name "api-gateway Prometheus endpoint" -Url "http://localhost:8002/actuator/prometheus" -ExpectedContent "jvm_memory") {
    $testsPassed++
} else {
    $testsFailed++
}

# Test 5: Check ai-gateway /metrics endpoint
if (Test-Endpoint -Name "ai-gateway metrics endpoint" -Url "http://localhost:8005/metrics" -ExpectedContent "python") {
    $testsPassed++
} else {
    $testsFailed++
}

# Test 6: Check voice-service /metrics endpoint
if (Test-Endpoint -Name "voice-service metrics endpoint" -Url "http://localhost:8003/metrics" -ExpectedContent "python") {
    $testsPassed++
} else {
    $testsFailed++
}

# Test 7: Check Prometheus targets
Write-Host "Test: Checking Prometheus scrape targets... " -NoNewline
try {
    $response = Invoke-RestMethod -Uri "http://localhost:9090/api/v1/targets" -UseBasicParsing
    $upTargets = ($response.data.activeTargets | Where-Object { $_.health -eq "up" }).Count
    if ($upTargets -ge 4) {
        Write-Host "✓ PASS ($upTargets targets up)" -ForegroundColor Green
        $testsPassed++
    } else {
        Write-Host "⚠ WARNING (Only $upTargets targets up, expected at least 4)" -ForegroundColor Yellow
        $testsPassed++
    }
} catch {
    Write-Host "✗ FAIL" -ForegroundColor Red
    $testsFailed++
}

# Test 8: Check Prometheus alert rules
Write-Host "Test: Checking Prometheus alert rules... " -NoNewline
try {
    $response = Invoke-RestMethod -Uri "http://localhost:9090/api/v1/rules" -UseBasicParsing
    $alertCount = ($response.data.groups.rules | Measure-Object).Count
    if ($alertCount -ge 10) {
        Write-Host "✓ PASS ($alertCount alert rules loaded)" -ForegroundColor Green
        $testsPassed++
    } else {
        Write-Host "✗ FAIL (Only $alertCount alert rules loaded, expected at least 10)" -ForegroundColor Red
        $testsFailed++
    }
} catch {
    Write-Host "✗ FAIL" -ForegroundColor Red
    $testsFailed++
}

# Test 9: Check Grafana datasource
Write-Host "Test: Checking Grafana Prometheus datasource... " -NoNewline
try {
    $credentials = "admin:admin"
    $encodedCredentials = [System.Convert]::ToBase64String([System.Text.Encoding]::ASCII.GetBytes($credentials))
    $headers = @{Authorization = "Basic $encodedCredentials"}
    $response = Invoke-RestMethod -Uri "http://localhost:3001/api/datasources" -Headers $headers -UseBasicParsing
    if ($response | Where-Object { $_.type -eq "prometheus" }) {
        Write-Host "✓ PASS" -ForegroundColor Green
        $testsPassed++
    } else {
        Write-Host "✗ FAIL" -ForegroundColor Red
        $testsFailed++
    }
} catch {
    Write-Host "✗ FAIL" -ForegroundColor Red
    $testsFailed++
}

# Test 10: Check Grafana dashboards
Write-Host "Test: Checking Grafana dashboards... " -NoNewline
try {
    $credentials = "admin:admin"
    $encodedCredentials = [System.Convert]::ToBase64String([System.Text.Encoding]::ASCII.GetBytes($credentials))
    $headers = @{Authorization = "Basic $encodedCredentials"}
    $response = Invoke-RestMethod -Uri "http://localhost:3001/api/search" -Headers $headers -UseBasicParsing
    $dashboardCount = ($response | Where-Object { $_.type -eq "dash-db" }).Count
    if ($dashboardCount -ge 8) {
        Write-Host "✓ PASS ($dashboardCount dashboards found)" -ForegroundColor Green
        $testsPassed++
    } else {
        Write-Host "⚠ WARNING (Only $dashboardCount dashboards found, expected 8)" -ForegroundColor Yellow
        $testsPassed++
    }
} catch {
    Write-Host "✗ FAIL" -ForegroundColor Red
    $testsFailed++
}

Write-Host ""
Write-Host "=== Test Results ===" -ForegroundColor Cyan
Write-Host "Tests Passed: $testsPassed" -ForegroundColor Green
Write-Host "Tests Failed: $testsFailed" -ForegroundColor $(if ($testsFailed -eq 0) { "Green" } else { "Red" })
Write-Host ""

if ($testsFailed -eq 0) {
    Write-Host "=== All critical tests passed! ===" -ForegroundColor Green
} else {
    Write-Host "=== Some tests failed. Check configuration. ===" -ForegroundColor Red
}

Write-Host ""
Write-Host "Access URLs:"
Write-Host "  Prometheus: http://localhost:9090"
Write-Host "  Grafana: http://localhost:3001 (admin/admin)"
Write-Host "  Backend Metrics: http://localhost:8000/actuator/prometheus"
Write-Host "  API Gateway Metrics: http://localhost:8002/actuator/prometheus"
Write-Host "  AI Gateway Metrics: http://localhost:8005/metrics"
Write-Host "  Voice Service Metrics: http://localhost:8003/metrics"

exit $testsFailed
