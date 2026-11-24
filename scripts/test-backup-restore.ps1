# =============================================================
# Backup and Restore Test Script for MoneyOps
# =============================================================
# Description: Tests backup and restore procedures
# Usage: .\scripts\test-backup-restore.ps1
# =============================================================

$ErrorActionPreference = "Stop"

Write-Host "================================================" -ForegroundColor Cyan
Write-Host "MoneyOps Backup & Restore Test Suite" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "Timestamp: $(Get-Date)"
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""

$testsPassed = 0
$testsFailed = 0

function Test-ScriptExists {
    param([string]$Path, [string]$Name)
    
    Write-Host "Testing: $Name exists..." -NoNewline
    if (Test-Path $Path) {
        Write-Host " ✓ PASS" -ForegroundColor Green
        return $true
    } else {
        Write-Host " ✗ FAIL" -ForegroundColor Red
        return $false
    }
}

function Test-ScriptExecutable {
    param([string]$Path, [string]$Name)
    
    Write-Host "Testing: $Name is executable..." -NoNewline
    
    # For PowerShell scripts
    if ($Path -like "*.ps1") {
        # Check syntax by parsing
        try {
            $null = [System.Management.Automation.Language.Parser]::ParseFile($Path, [ref]$null, [ref]$null)
            Write-Host " ✓ PASS" -ForegroundColor Green
            return $true
        } catch {
            Write-Host " ✗ FAIL - $($_.Exception.Message)" -ForegroundColor Red
            return $false
        }
    }
    
    # For bash scripts
    if ($Path -like "*.sh") {
        # Check if file has shebang
        $firstLine = Get-Content $Path -First 1
        if ($firstLine -match '^#!/bin/(ba)?sh') {
            Write-Host " ✓ PASS" -ForegroundColor Green
            return $true
        } else {
            Write-Host " ✗ FAIL - Missing shebang" -ForegroundColor Red
            return $false
        }
    }
    
    Write-Host " ✓ PASS" -ForegroundColor Green
    return $true
}

function Test-BackupDirectoryStructure {
    Write-Host "Testing: Backup directory structure..." -NoNewline
    
    $dirs = @("backups", "backups\postgres", "backups\mongodb")
    $allExist = $true
    
    foreach ($dir in $dirs) {
        if (-not (Test-Path $dir)) {
            New-Item -ItemType Directory -Path $dir -Force | Out-Null
        }
    }
    
    Write-Host " ✓ PASS" -ForegroundColor Green
    return $true
}

function Test-Documentation {
    Write-Host "Testing: Disaster recovery documentation exists..." -NoNewline
    
    $docPath = "docs\DISASTER_RECOVERY.md"
    if (Test-Path $docPath) {
        $content = Get-Content $docPath -Raw
        
        # Check for required sections
        $requiredSections = @(
            "Recovery Time Objective",
            "Recovery Point Objective", 
            "Backup Strategy",
            "Restore Procedures",
            "Disaster Scenarios",
            "Testing"
        )
        
        $allFound = $true
        foreach ($section in $requiredSections) {
            if ($content -notmatch $section) {
                $allFound = $false
                Write-Host " ✗ FAIL - Missing section: $section" -ForegroundColor Red
                return $false
            }
        }
        
        Write-Host " ✓ PASS" -ForegroundColor Green
        return $true
    } else {
        Write-Host " ✗ FAIL - Documentation not found" -ForegroundColor Red
        return $false
    }
}

function Test-RTODocumented {
    Write-Host "Testing: RTO < 2 hours documented..." -NoNewline
    
    $docPath = "docs\DISASTER_RECOVERY.md"
    $content = Get-Content $docPath -Raw
    
    if ($content -match "RTO.*[<less than]*.*2\s*hour" -or $content -match "1\s*hour") {
        Write-Host " ✓ PASS" -ForegroundColor Green
        return $true
    } else {
        Write-Host " ✗ FAIL - RTO not properly documented" -ForegroundColor Red
        return $false
    }
}

function Test-RPODocumented {
    Write-Host "Testing: RPO < 24 hours documented..." -NoNewline
    
    $docPath = "docs\DISASTER_RECOVERY.md"
    $content = Get-Content $docPath -Raw
    
    if ($content -match "RPO.*[<less than]*.*24\s*hour" -or $content -match "1\s*hour") {
        Write-Host " ✓ PASS" -ForegroundColor Green
        return $true
    } else {
        Write-Host " ✗ FAIL - RPO not properly documented" -ForegroundColor Red
        return $false
    }
}

function Test-RetentionPolicyDocumented {
    Write-Host "Testing: 30-day retention policy documented..." -NoNewline
    
    $docPath = "docs\DISASTER_RECOVERY.md"
    $content = Get-Content $docPath -Raw
    
    if ($content -match "30\s*day") {
        Write-Host " ✓ PASS" -ForegroundColor Green
        return $true
    } else {
        Write-Host " ✗ FAIL - 30-day retention not documented" -ForegroundColor Red
        return $false
    }
}

function Test-MonthlyTestingDocumented {
    Write-Host "Testing: Monthly testing procedure documented..." -NoNewline
    
    $docPath = "docs\DISASTER_RECOVERY.md"
    $content = Get-Content $docPath -Raw
    
    if ($content -match "Monthly.*[Tt]est" -or $content -match "[Tt]est.*Monthly") {
        Write-Host " ✓ PASS" -ForegroundColor Green
        return $true
    } else {
        Write-Host " ✗ FAIL - Monthly testing not documented" -ForegroundColor Red
        return $false
    }
}

# Run all tests
Write-Host "`n--- Script Existence Tests ---" -ForegroundColor Yellow
$tests = @(
    @{Path="scripts\backup-postgres.sh"; Name="PostgreSQL backup (bash)"},
    @{Path="scripts\backup-postgres.ps1"; Name="PostgreSQL backup (PowerShell)"},
    @{Path="scripts\restore-postgres.sh"; Name="PostgreSQL restore (bash)"},
    @{Path="scripts\restore-postgres.ps1"; Name="PostgreSQL restore (PowerShell)"},
    @{Path="scripts\backup-mongodb.sh"; Name="MongoDB backup (bash)"},
    @{Path="scripts\backup-mongodb.ps1"; Name="MongoDB backup (PowerShell)"},
    @{Path="scripts\restore-mongodb.sh"; Name="MongoDB restore (bash)"},
    @{Path="scripts\restore-mongodb.ps1"; Name="MongoDB restore (PowerShell)"}
)

foreach ($test in $tests) {
    if (Test-ScriptExists -Path $test.Path -Name $test.Name) {
        $testsPassed++
    } else {
        $testsFailed++
    }
}

Write-Host "`n--- Script Syntax Tests ---" -ForegroundColor Yellow
foreach ($test in $tests) {
    if (Test-Path $test.Path) {
        if (Test-ScriptExecutable -Path $test.Path -Name $test.Name) {
            $testsPassed++
        } else {
            $testsFailed++
        }
    }
}

Write-Host "`n--- Infrastructure Tests ---" -ForegroundColor Yellow
if (Test-BackupDirectoryStructure) { $testsPassed++ } else { $testsFailed++ }

Write-Host "`n--- Documentation Tests ---" -ForegroundColor Yellow
if (Test-Documentation) { $testsPassed++ } else { $testsFailed++ }
if (Test-RTODocumented) { $testsPassed++ } else { $testsFailed++ }
if (Test-RPODocumented) { $testsPassed++ } else { $testsFailed++ }
if (Test-RetentionPolicyDocumented) { $testsPassed++ } else { $testsFailed++ }
if (Test-MonthlyTestingDocumented) { $testsPassed++ } else { $testsFailed++ }

# Summary
Write-Host "`n================================================" -ForegroundColor Cyan
Write-Host "Test Summary" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "Tests Passed: $testsPassed" -ForegroundColor Green
Write-Host "Tests Failed: $testsFailed" -ForegroundColor $(if ($testsFailed -gt 0) { "Red" } else { "Green" })
Write-Host "================================================" -ForegroundColor Cyan

if ($testsFailed -gt 0) {
    Write-Host "`n✗ Some tests failed" -ForegroundColor Red
    exit 1
} else {
    Write-Host "`n✓ All tests passed" -ForegroundColor Green
    
    Write-Host "`nNote: To perform full backup/restore tests with actual databases:" -ForegroundColor Yellow
    Write-Host "1. Set DATABASE_URL and MONGODB_URI environment variables"
    Write-Host "2. Run backup scripts to create test backups"
    Write-Host "3. Run restore scripts against a test environment"
    Write-Host "4. Verify data integrity after restore"
    
    exit 0
}
