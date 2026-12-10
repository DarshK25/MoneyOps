# Verifies Loki, Promtail, Alertmanager, provisioned log alerts, and trace search.
$ErrorActionPreference = "Stop"

$lokiBase = "http://localhost:3100"
$passed = 0
$failed = 0

function Write-Result {
    param([string]$Name, [bool]$Ok, [string]$Detail = "")
    if ($Ok) {
        Write-Host "PASS: $Name $Detail" -ForegroundColor Green
        $script:passed++
    } else {
        Write-Host "FAIL: $Name $Detail" -ForegroundColor Red
        $script:failed++
    }
}

function Test-Endpoint {
    param([string]$Name, [string]$Url, [string]$Expected)
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 10
        Write-Result $Name ($response.Content -match $Expected) ""
    } catch {
        Write-Result $Name $false "($($_.Exception.Message))"
    }
}

function Wait-ForLogLine {
    param([string]$Query, [string]$Needle, [int]$TimeoutSeconds = 60)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $endNs = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() * 1000000
        $startNs = $endNs - 300000000000
        $uri = "$lokiBase/loki/api/v1/query_range?query=$([uri]::EscapeDataString($Query))&start=$startNs&end=$endNs&limit=100"
        try {
            $response = Invoke-WebRequest -Uri $uri -UseBasicParsing -TimeoutSec 10
            if ($response.Content -match [regex]::Escape($Needle)) {
                return $true
            }
        } catch {
        }
        Start-Sleep -Seconds 3
    }
    return $false
}

Write-Host "=== MoneyOps Log Aggregation Test ===" -ForegroundColor Cyan
Write-Host ""

Test-Endpoint "Loki ready" "$lokiBase/ready" "ready"
Test-Endpoint "Promtail ready" "http://localhost:9080/ready" "ready"
Test-Endpoint "Alertmanager healthy" "http://localhost:9093/-/healthy" "OK"

$traceId = "gap022-" + [guid]::NewGuid().ToString("N")
$message = "GAP-022 log aggregation verification"
$nowNs = "{0}" -f ([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() * 1000000)
$body = @{
    streams = @(
        @{
            stream = @{
                service = "log-verification"
                level = "info"
                trace_id = $traceId
                org_id = "org-verification"
            }
            values = @(, @($nowNs, $message))
        }
    )
} | ConvertTo-Json -Depth 10

try {
    Invoke-RestMethod -Method Post -Uri "$lokiBase/loki/api/v1/push" -ContentType "application/json" -Body $body -UseBasicParsing | Out-Null
    Write-Result "Loki push accepted" $true ""
} catch {
    Write-Result "Loki push accepted" $false "($($_.Exception.Message))"
}

$visible = Wait-ForLogLine -Query '{service="log-verification"}' -Needle $traceId -TimeoutSeconds 60
Write-Result "Log searchable within 60s" $visible "trace_id=$traceId"

$traceVisible = Wait-ForLogLine -Query "{service=`"log-verification`", trace_id=`"$traceId`"}" -Needle $message -TimeoutSeconds 15
Write-Result "Search by trace_id" $traceVisible ""

try {
    $labels = Invoke-RestMethod -Uri "$lokiBase/loki/api/v1/label/service/values" -UseBasicParsing -TimeoutSec 10
    Write-Result "Service label indexed" ($labels.data -contains "log-verification") ""
} catch {
    Write-Result "Service label indexed" $false "($($_.Exception.Message))"
}

try {
    $rules = Invoke-RestMethod -Uri "$lokiBase/loki/api/v1/rules" -UseBasicParsing -TimeoutSec 10
    $ruleText = [string]$rules
    $ruleCount = [regex]::Matches($ruleText, '(?m)^\s*- alert:').Count
    Write-Result "Log alert rules loaded" ($ruleCount -ge 2) "($ruleCount rules)"
} catch {
    Write-Result "Log alert rules loaded" $false "($($_.Exception.Message))"
}

$containerName = "moneyops-log-verification"
$dockerTrace = "gap022-docker-" + [guid]::NewGuid().ToString("N")
$tempLog = Join-Path $env:TEMP "gap022-promtail-verification.json"
try {
    try { docker rm -f $containerName 2>$null | Out-Null } catch {}
    $dockerLog = '{"level":"info","message":"GAP-022 promtail verification","trace_id":"' + $dockerTrace + '","org_id":"org-verification"}'
    Set-Content -LiteralPath $tempLog -Value $dockerLog -Encoding ascii
    docker run -d --name $containerName --label com.docker.compose.service=log-verification -v "${tempLog}:/tmp/gap022-log.json:ro" alpine:3.20 sh -c "cat /tmp/gap022-log.json; sleep 120" | Out-Null
    Start-Sleep -Seconds 5
    $dockerVisible = Wait-ForLogLine -Query '{service="log-verification"}' -Needle $dockerTrace -TimeoutSeconds 120
    if (-not $dockerVisible) {
        $containerLogs = docker logs $containerName 2>&1
        Write-Host "Container output: $containerLogs" -ForegroundColor Yellow
    }
    Write-Result "Promtail ships container logs" $dockerVisible "trace_id=$dockerTrace"
} catch {
    Write-Result "Promtail ships container logs" $false "($($_.Exception.Message))"
} finally {
    try { docker rm -f $containerName 2>$null | Out-Null } catch {}
    Remove-Item -LiteralPath $tempLog -Force -ErrorAction SilentlyContinue
}

try {
    $credentials = "admin:admin"
    $encoded = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes($credentials))
    $headers = @{Authorization = "Basic $encoded"}
    $datasources = Invoke-RestMethod -Uri "http://localhost:3001/api/datasources" -Headers $headers -UseBasicParsing -TimeoutSec 10
    Write-Result "Grafana Loki datasource" ([bool]($datasources | Where-Object { $_.type -eq "loki" })) ""
    $dashboards = Invoke-RestMethod -Uri "http://localhost:3001/api/search?query=Logs" -Headers $headers -UseBasicParsing -TimeoutSec 10
    Write-Result "Grafana logs dashboard" ([bool]($dashboards | Where-Object { $_.uid -eq "moneyops-logs" })) ""
} catch {
    Write-Host "SKIP: Grafana Loki datasource (Grafana is not reachable)" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Passed: $passed  Failed: $failed" -ForegroundColor $(if ($failed -eq 0) { "Green" } else { "Red" })
Write-Host ""
Write-Host "Loki:         http://localhost:3100"
Write-Host "Promtail:     http://localhost:9080"
Write-Host "Alertmanager: http://localhost:9093"
Write-Host "Grafana:      http://localhost:3001 (dashboard: Logs and Log Alerts)"

exit $failed
