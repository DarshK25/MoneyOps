# =============================================================
# MongoDB Backup Script for MoneyOps (PowerShell)
# =============================================================
# Description: Creates backup of MongoDB Atlas database
# Usage: .\scripts\backup-mongodb.ps1
# Requirements: mongodump.exe, MONGODB_URI environment variable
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
$BACKUP_DIR = "backups\mongodb"
$TIMESTAMP = Get-Date -Format "yyyy-MM-dd-HH-mm-ss"
$BACKUP_FOLDER = "moneyops-$TIMESTAMP"
$BACKUP_PATH = "$BACKUP_DIR\$BACKUP_FOLDER"
$ARCHIVE_FILE = "$BACKUP_PATH.tar.gz"

# Validate required environment variable
$MONGODB_URI = $env:MONGODB_URI
if ([string]::IsNullOrEmpty($MONGODB_URI)) {
    Write-Host "ERROR: MONGODB_URI environment variable is not set" -ForegroundColor Red
    Write-Host "Please set MONGODB_URI in .env or export it before running this script"
    exit 1
}

# Create backup directory if it doesn't exist
if (-not (Test-Path $BACKUP_DIR)) {
    New-Item -ItemType Directory -Path $BACKUP_DIR -Force | Out-Null
}

Write-Host "================================================" -ForegroundColor Cyan
Write-Host "MoneyOps MongoDB Backup" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "Timestamp: $(Get-Date)"
Write-Host "Database: MongoDB Atlas"
Write-Host "Output: $BACKUP_PATH"
Write-Host "================================================" -ForegroundColor Cyan

# Perform backup with mongodump
Write-Host "Starting backup..." -ForegroundColor Yellow

try {
    # Execute mongodump
    & mongodump --uri="$MONGODB_URI" --out="$BACKUP_PATH"
    
    if ($LASTEXITCODE -ne 0) {
        throw "mongodump failed with exit code $LASTEXITCODE"
    }
    
    # Compress the backup directory
    Write-Host "Compressing backup..." -ForegroundColor Yellow
    
    # Use tar if available (Git Bash includes it on Windows)
    if (Get-Command tar -ErrorAction SilentlyContinue) {
        Push-Location $BACKUP_DIR
        & tar -czf "$BACKUP_FOLDER.tar.gz" "$BACKUP_FOLDER"
        Pop-Location
        
        # Remove uncompressed directory
        Remove-Item -Path $BACKUP_PATH -Recurse -Force
        
        $finalBackupPath = $ARCHIVE_FILE
    } else {
        # Fallback: Use PowerShell compression
        Write-Host "tar not found, using PowerShell compression..." -ForegroundColor Yellow
        $zipFile = "$BACKUP_PATH.zip"
        Compress-Archive -Path $BACKUP_PATH -DestinationPath $zipFile -Force
        
        # Remove uncompressed directory
        Remove-Item -Path $BACKUP_PATH -Recurse -Force
        
        $finalBackupPath = $zipFile
    }
    
    # Verify backup was created
    if (Test-Path $finalBackupPath) {
        $backupSize = (Get-Item $finalBackupPath).Length / 1MB
        Write-Host "================================================" -ForegroundColor Green
        Write-Host "✓ Backup completed successfully" -ForegroundColor Green
        Write-Host "File: $finalBackupPath"
        Write-Host "Size: $($backupSize.ToString('0.00')) MB"
        Write-Host "================================================" -ForegroundColor Green
        
        # Optional: Upload to cloud storage
        # Uncomment and configure for production use:
        # if ($env:S3_BACKUP_BUCKET) {
        #     Write-Host "Uploading to S3..." -ForegroundColor Yellow
        #     aws s3 cp $finalBackupPath "s3://$($env:S3_BACKUP_BUCKET)/mongodb/"
        #     Write-Host "✓ Uploaded to S3" -ForegroundColor Green
        # }
        
        # Clean up old backups (keep last 30 days)
        Write-Host "Cleaning up old backups (keeping last 30 days)..." -ForegroundColor Yellow
        $cutoffDate = (Get-Date).AddDays(-30)
        Get-ChildItem -Path $BACKUP_DIR -Filter "moneyops-*" | 
            Where-Object { $_.LastWriteTime -lt $cutoffDate } | 
            Remove-Item -Recurse -Force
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
    
    # Clean up partial backup
    if (Test-Path $BACKUP_PATH) {
        Remove-Item -Path $BACKUP_PATH -Recurse -Force
    }
    
    exit 1
}
