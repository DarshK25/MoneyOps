# =============================================================
# MongoDB Restore Script for MoneyOps (PowerShell)
# =============================================================
# Description: Restores MongoDB database from backup
# Usage: .\scripts\restore-mongodb.ps1 [-BackupFile <path>]
# If no backup file specified, uses the most recent backup
# Requirements: mongorestore.exe, MONGODB_URI environment variable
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
$BACKUP_DIR = "backups\mongodb"

# Validate required environment variable
$MONGODB_URI = $env:MONGODB_URI
if ([string]::IsNullOrEmpty($MONGODB_URI)) {
    Write-Host "ERROR: MONGODB_URI environment variable is not set" -ForegroundColor Red
    Write-Host "Please set MONGODB_URI in .env or export it before running this script"
    exit 1
}

# Determine which backup file to use
if ([string]::IsNullOrEmpty($BackupFile)) {
    # Find the most recent backup (tar.gz or zip)
    $backupFiles = Get-ChildItem -Path $BACKUP_DIR -Filter "moneyops-*" -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -match '\.(tar\.gz|zip)$' } |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    
    if ($null -eq $backupFiles) {
        Write-Host "ERROR: No backup files found in $BACKUP_DIR" -ForegroundColor Red
        Write-Host "Usage: .\scripts\restore-mongodb.ps1 [-BackupFile <path>]"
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
Write-Host "MoneyOps MongoDB Restore" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "Timestamp: $(Get-Date)"
Write-Host "Database: MongoDB Atlas"
Write-Host "Backup file: $BackupFile"
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "⚠️  WARNING: This will OVERWRITE existing data in MongoDB!" -ForegroundColor Red
Write-Host "Press Ctrl+C within 5 seconds to cancel..." -ForegroundColor Yellow
Start-Sleep -Seconds 5

Write-Host "Starting restore..." -ForegroundColor Yellow

try {
    # Create temp directory for extraction
    $tempDir = Join-Path $env:TEMP "moneyops-restore-mongodb"
    if (Test-Path $tempDir) {
        Remove-Item -Path $tempDir -Recurse -Force
    }
    New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
    
    # Extract the backup
    Write-Host "Extracting backup..." -ForegroundColor Yellow
    
    $backupExt = [System.IO.Path]::GetExtension($BackupFile)
    
    if ($backupExt -eq ".gz" -or $BackupFile -match '\.tar\.gz$') {
        # Extract tar.gz using tar (Git Bash includes it)
        if (Get-Command tar -ErrorAction SilentlyContinue) {
            & tar -xzf $BackupFile -C $tempDir
        } else {
            Write-Host "ERROR: tar command not found. Please install Git for Windows or extract manually." -ForegroundColor Red
            exit 1
        }
    } elseif ($backupExt -eq ".zip") {
        # Extract zip using PowerShell
        Expand-Archive -Path $BackupFile -DestinationPath $tempDir -Force
    } else {
        Write-Host "ERROR: Unsupported backup file format: $backupExt" -ForegroundColor Red
        exit 1
    }
    
    # Find the extracted backup directory
    $extractedDir = Get-ChildItem -Path $tempDir -Directory | Select-Object -First 1
    if ($null -eq $extractedDir) {
        Write-Host "ERROR: Could not find extracted backup directory" -ForegroundColor Red
        exit 1
    }
    
    # Restore using mongorestore
    Write-Host "Restoring database..." -ForegroundColor Yellow
    & mongorestore --uri="$MONGODB_URI" --drop $extractedDir.FullName
    
    if ($LASTEXITCODE -ne 0) {
        throw "mongorestore failed with exit code $LASTEXITCODE"
    }
    
    # Clean up temp directory
    Remove-Item -Path $tempDir -Recurse -Force
    
    # Verify restore
    Write-Host ""
    Write-Host "================================================" -ForegroundColor Cyan
    Write-Host "Verifying restore..." -ForegroundColor Cyan
    Write-Host "================================================" -ForegroundColor Cyan
    
    # Note: MongoDB verification would require mongo shell or driver
    # For now, we'll just confirm the restore completed
    
    Write-Host ""
    Write-Host "================================================" -ForegroundColor Green
    Write-Host "✓ Restore completed successfully" -ForegroundColor Green
    Write-Host "================================================" -ForegroundColor Green
    Write-Host "Next steps:"
    Write-Host "1. Test application connectivity to MongoDB"
    Write-Host "2. Verify critical collections have data"
    Write-Host "3. Run application smoke tests"
    Write-Host "4. Check document counts in key collections"
    Write-Host "================================================" -ForegroundColor Green
    
    exit 0
} catch {
    Write-Host "================================================" -ForegroundColor Red
    Write-Host "✗ ERROR: Restore failed" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "================================================" -ForegroundColor Red
    
    # Clean up temp directory
    if (Test-Path $tempDir) {
        Remove-Item -Path $tempDir -Recurse -Force
    }
    
    exit 1
}
