# =============================================================
# PostgreSQL Restore Script for MoneyOps (PowerShell)
# =============================================================
# Description: Restores PostgreSQL database from compressed backup
# Usage: .\scripts\restore-postgres.ps1 [-BackupFile <path>]
# If no backup file specified, uses the most recent backup
# Requirements: psql.exe, DATABASE_URL environment variable
# =============================================================

param(
    [string]$BackupFile = ""
)

$ErrorActionPreference = "Stop"

# Load environment variables from .env if exists
$envFile = ".env"
if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        if ($_ -match '^\s*([^#][^=]+)=(.*)$') {
            $key = $matches[1].Trim()
            $value = $matches[2].Trim()
            [Environment]::SetEnvironmentVariable($key, $value, "Process")
        }
    }
}

# Configuration
$BACKUP_DIR = "backups\postgres"

# Validate required environment variable
$DATABASE_URL = $env:DATABASE_URL
if ([string]::IsNullOrEmpty($DATABASE_URL)) {
    Write-Host "ERROR: DATABASE_URL environment variable is not set" -ForegroundColor Red
    Write-Host "Please set DATABASE_URL in .env or export it before running this script"
    exit 1
}

# Determine which backup file to use
if ([string]::IsNullOrEmpty($BackupFile)) {
    # Find the most recent backup
    $backupFiles = Get-ChildItem -Path $BACKUP_DIR -Filter "moneyops-*.sql.gz" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    
    if ($null -eq $backupFiles) {
        Write-Host "ERROR: No backup files found in $BACKUP_DIR" -ForegroundColor Red
        Write-Host "Usage: .\scripts\restore-postgres.ps1 [-BackupFile <path>]"
        exit 1
    }
    
    $BackupFile = $backupFiles.FullName
    Write-Host "No backup file specified, using most recent: $BackupFile" -ForegroundColor Yellow
}

# Verify backup file exists
if (-not (Test-Path $BackupFile)) {
    Write-Host "ERROR: Backup file not found: $BackupFile" -ForegroundColor Red
    exit 1
}

Write-Host "================================================" -ForegroundColor Cyan
Write-Host "MoneyOps PostgreSQL Restore" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "Timestamp: $(Get-Date)"
Write-Host "Database: $DATABASE_URL"
Write-Host "Backup file: $BackupFile"
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "⚠️  WARNING: This will DROP and RECREATE all database objects!" -ForegroundColor Red
Write-Host "Press Ctrl+C within 5 seconds to cancel..." -ForegroundColor Yellow
Start-Sleep -Seconds 5

Write-Host "Starting restore..." -ForegroundColor Yellow

try {
    # Create temp directory for decompression
    $tempDir = Join-Path $env:TEMP "moneyops-restore"
    if (-not (Test-Path $tempDir)) {
        New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
    }
    
    # Decompress the backup
    $tempSqlFile = Join-Path $tempDir "restore.sql"
    Write-Host "Decompressing backup..." -ForegroundColor Yellow
    
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $sourceStream = [System.IO.File]::OpenRead($BackupFile)
    $gzipStream = New-Object System.IO.Compression.GZipStream($sourceStream, [System.IO.Compression.CompressionMode]::Decompress)
    $destStream = [System.IO.File]::Create($tempSqlFile)
    
    $gzipStream.CopyTo($destStream)
    
    $destStream.Close()
    $gzipStream.Close()
    $sourceStream.Close()
    
    # Restore using psql
    Write-Host "Restoring database..." -ForegroundColor Yellow
    & psql $DATABASE_URL -f $tempSqlFile
    
    if ($LASTEXITCODE -ne 0) {
        throw "psql restore failed with exit code $LASTEXITCODE"
    }
    
    # Clean up temp file
    Remove-Item $tempSqlFile -Force
    
    # Verify restore
    Write-Host ""
    Write-Host "================================================" -ForegroundColor Cyan
    Write-Host "Verifying restore..." -ForegroundColor Cyan
    Write-Host "================================================" -ForegroundColor Cyan
    
    # Count tables
    $tableCountQuery = "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public';"
    $tableCount = & psql $DATABASE_URL -t -c $tableCountQuery
    Write-Host "Tables restored: $($tableCount.Trim())"
    
    # Show table information
    Write-Host ""
    Write-Host "Tables in database:"
    $tablesQuery = @"
SELECT 
    tablename,
    pg_size_pretty(pg_total_relation_size('public.'||tablename)) AS size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY tablename;
"@
    & psql $DATABASE_URL -c $tablesQuery
    
    Write-Host ""
    Write-Host "================================================" -ForegroundColor Green
    Write-Host "✓ Restore completed successfully" -ForegroundColor Green
    Write-Host "================================================" -ForegroundColor Green
    Write-Host "Next steps:"
    Write-Host "1. Test application connectivity"
    Write-Host "2. Verify critical data integrity"
    Write-Host "3. Run application smoke tests"
    Write-Host "================================================" -ForegroundColor Green
    
    exit 0
} catch {
    Write-Host "================================================" -ForegroundColor Red
    Write-Host "✗ ERROR: Restore failed" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "================================================" -ForegroundColor Red
    
    # Clean up temp files
    if (Test-Path $tempSqlFile) {
        Remove-Item $tempSqlFile -Force
    }
    
    exit 1
}
