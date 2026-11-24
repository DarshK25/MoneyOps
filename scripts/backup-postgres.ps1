# =============================================================
# PostgreSQL Backup Script for MoneyOps (PowerShell)
# =============================================================
# Description: Creates compressed backup of PostgreSQL database
# Usage: .\scripts\backup-postgres.ps1
# Requirements: pg_dump.exe, DATABASE_URL environment variable
# =============================================================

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
$TIMESTAMP = Get-Date -Format "yyyy-MM-dd-HH-mm-ss"
$BACKUP_FILENAME = "moneyops-$TIMESTAMP.sql.gz"
$BACKUP_PATH = "$BACKUP_DIR\$BACKUP_FILENAME"
$TEMP_SQL = "$BACKUP_DIR\moneyops-$TIMESTAMP.sql"

# Validate required environment variable
$DATABASE_URL = $env:DATABASE_URL
if ([string]::IsNullOrEmpty($DATABASE_URL)) {
    Write-Host "ERROR: DATABASE_URL environment variable is not set" -ForegroundColor Red
    Write-Host "Please set DATABASE_URL in .env or export it before running this script"
    exit 1
}

# Create backup directory if it doesn't exist
if (-not (Test-Path $BACKUP_DIR)) {
    New-Item -ItemType Directory -Path $BACKUP_DIR -Force | Out-Null
}

Write-Host "================================================" -ForegroundColor Cyan
Write-Host "MoneyOps PostgreSQL Backup" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "Timestamp: $(Get-Date)"
Write-Host "Database: $DATABASE_URL"
Write-Host "Output: $BACKUP_PATH"
Write-Host "================================================" -ForegroundColor Cyan

# Perform backup with pg_dump
Write-Host "Starting backup..." -ForegroundColor Yellow

try {
    # Execute pg_dump and save to temp file
    & pg_dump $DATABASE_URL `
        --no-owner `
        --no-acl `
        --clean `
        --if-exists `
        --verbose `
        --file="$TEMP_SQL"
    
    # Compress the SQL file
    Write-Host "Compressing backup..." -ForegroundColor Yellow
    
    # Use .NET compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $sourceStream = [System.IO.File]::OpenRead($TEMP_SQL)
    $destStream = [System.IO.File]::Create($BACKUP_PATH)
    $gzipStream = New-Object System.IO.Compression.GZipStream($destStream, [System.IO.Compression.CompressionMode]::Compress)
    
    $sourceStream.CopyTo($gzipStream)
    
    $gzipStream.Close()
    $destStream.Close()
    $sourceStream.Close()
    
    # Remove temp SQL file
    Remove-Item $TEMP_SQL -Force
    
    # Verify backup was created
    if (Test-Path $BACKUP_PATH) {
        $backupSize = (Get-Item $BACKUP_PATH).Length / 1MB
        Write-Host "================================================" -ForegroundColor Green
        Write-Host "✓ Backup completed successfully" -ForegroundColor Green
        Write-Host "File: $BACKUP_PATH"
        Write-Host "Size: $($backupSize.ToString('0.00')) MB"
        Write-Host "================================================" -ForegroundColor Green
        
        # Optional: Upload to cloud storage
        # Uncomment and configure for production use:
        # if ($env:S3_BACKUP_BUCKET) {
        #     Write-Host "Uploading to S3..." -ForegroundColor Yellow
        #     aws s3 cp $BACKUP_PATH "s3://$($env:S3_BACKUP_BUCKET)/postgres/"
        #     Write-Host "✓ Uploaded to S3" -ForegroundColor Green
        # }
        
        # Clean up old backups (keep last 30 days)
        Write-Host "Cleaning up old backups (keeping last 30 days)..." -ForegroundColor Yellow
        $cutoffDate = (Get-Date).AddDays(-30)
        Get-ChildItem -Path $BACKUP_DIR -Filter "moneyops-*.sql.gz" | 
            Where-Object { $_.LastWriteTime -lt $cutoffDate } | 
            Remove-Item -Force
        Write-Host "✓ Cleanup completed" -ForegroundColor Green
        
        exit 0
    } else {
        Write-Host "================================================" -ForegroundColor Red
        Write-Host "✗ ERROR: Backup file was not created" -ForegroundColor Red
        Write-Host "================================================" -ForegroundColor Red
        exit 1
    }
} catch {
    Write-Host "================================================" -ForegroundColor Red
    Write-Host "✗ ERROR: Backup failed" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "================================================" -ForegroundColor Red
    
    # Clean up temp file if it exists
    if (Test-Path $TEMP_SQL) {
        Remove-Item $TEMP_SQL -Force
    }
    
    exit 1
}
