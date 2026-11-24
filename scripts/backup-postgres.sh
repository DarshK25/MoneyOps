#!/bin/bash
# =============================================================
# PostgreSQL Backup Script for MoneyOps
# =============================================================
# Description: Creates compressed backup of PostgreSQL database
# Usage: ./scripts/backup-postgres.sh
# Requirements: pg_dump, gzip, DATABASE_URL environment variable
# =============================================================

set -e  # Exit on any error

# Load environment variables if .env exists
if [ -f ".env" ]; then
    export $(grep -v '^#' .env | xargs)
fi

# Configuration
BACKUP_DIR="backups/postgres"
TIMESTAMP=$(date +"%Y-%m-%d-%H-%M-%S")
BACKUP_FILENAME="moneyops-${TIMESTAMP}.sql.gz"
BACKUP_PATH="${BACKUP_DIR}/${BACKUP_FILENAME}"

# Validate required environment variable
if [ -z "$DATABASE_URL" ]; then
    echo "ERROR: DATABASE_URL environment variable is not set"
    echo "Please set DATABASE_URL in .env or export it before running this script"
    exit 1
fi

# Create backup directory if it doesn't exist
mkdir -p "$BACKUP_DIR"

echo "================================================"
echo "MoneyOps PostgreSQL Backup"
echo "================================================"
echo "Timestamp: $(date)"
echo "Database: $DATABASE_URL"
echo "Output: $BACKUP_PATH"
echo "================================================"

# Perform backup with pg_dump
# --no-owner: Don't output commands to set ownership of objects
# --no-acl: Don't output commands to set access privileges
# --clean: Include DROP commands before CREATE
# --if-exists: Use IF EXISTS when dropping objects
# --verbose: Verbose mode
echo "Starting backup..."
pg_dump "$DATABASE_URL" \
    --no-owner \
    --no-acl \
    --clean \
    --if-exists \
    --verbose \
    | gzip > "$BACKUP_PATH"

# Verify backup was created
if [ -f "$BACKUP_PATH" ]; then
    BACKUP_SIZE=$(du -h "$BACKUP_PATH" | cut -f1)
    echo "================================================"
    echo "✓ Backup completed successfully"
    echo "File: $BACKUP_PATH"
    echo "Size: $BACKUP_SIZE"
    echo "================================================"
    
    # Optional: Upload to cloud storage (S3, GCS, etc.)
    # Uncomment and configure for production use:
    # if [ -n "$S3_BACKUP_BUCKET" ]; then
    #     echo "Uploading to S3..."
    #     aws s3 cp "$BACKUP_PATH" "s3://${S3_BACKUP_BUCKET}/postgres/"
    #     echo "✓ Uploaded to S3: s3://${S3_BACKUP_BUCKET}/postgres/${BACKUP_FILENAME}"
    # fi
    
    # Clean up old backups (keep last 30 days)
    echo "Cleaning up old backups (keeping last 30 days)..."
    find "$BACKUP_DIR" -name "moneyops-*.sql.gz" -type f -mtime +30 -delete
    echo "✓ Cleanup completed"
    
    exit 0
else
    echo "================================================"
    echo "✗ ERROR: Backup file was not created"
    echo "================================================"
    exit 1
fi
