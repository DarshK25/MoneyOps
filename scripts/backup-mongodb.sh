#!/bin/bash
# =============================================================
# MongoDB Backup Script for MoneyOps
# =============================================================
# Description: Creates backup of MongoDB Atlas database
# Usage: ./scripts/backup-mongodb.sh
# Requirements: mongodump, tar, MONGODB_URI environment variable
# =============================================================

set -e  # Exit on any error

# Load environment variables if .env exists
if [ -f ".env" ]; then
    export $(grep -v '^#' .env | xargs)
fi

# Configuration
BACKUP_DIR="backups/mongodb"
TIMESTAMP=$(date +"%Y-%m-%d-%H-%M-%S")
BACKUP_FOLDER="moneyops-${TIMESTAMP}"
BACKUP_PATH="${BACKUP_DIR}/${BACKUP_FOLDER}"
ARCHIVE_FILE="${BACKUP_PATH}.tar.gz"

# Validate required environment variable
if [ -z "$MONGODB_URI" ]; then
    echo "ERROR: MONGODB_URI environment variable is not set"
    echo "Please set MONGODB_URI in .env or export it before running this script"
    exit 1
fi

# Create backup directory if it doesn't exist
mkdir -p "$BACKUP_DIR"

echo "================================================"
echo "MoneyOps MongoDB Backup"
echo "================================================"
echo "Timestamp: $(date)"
echo "Database: MongoDB Atlas"
echo "Output: $BACKUP_PATH"
echo "================================================"

# Perform backup with mongodump
echo "Starting backup..."
mongodump --uri="$MONGODB_URI" --out="$BACKUP_PATH"

# Compress the backup directory
echo "Compressing backup..."
tar -czf "$ARCHIVE_FILE" -C "$BACKUP_DIR" "$BACKUP_FOLDER"

# Remove uncompressed directory
rm -rf "$BACKUP_PATH"

# Verify backup was created
if [ -f "$ARCHIVE_FILE" ]; then
    BACKUP_SIZE=$(du -h "$ARCHIVE_FILE" | cut -f1)
    echo "================================================"
    echo "✓ Backup completed successfully"
    echo "File: $ARCHIVE_FILE"
    echo "Size: $BACKUP_SIZE"
    echo "================================================"
    
    # Optional: Upload to cloud storage (S3, GCS, etc.)
    # Uncomment and configure for production use:
    # if [ -n "$S3_BACKUP_BUCKET" ]; then
    #     echo "Uploading to S3..."
    #     aws s3 cp "$ARCHIVE_FILE" "s3://${S3_BACKUP_BUCKET}/mongodb/"
    #     echo "✓ Uploaded to S3: s3://${S3_BACKUP_BUCKET}/mongodb/${BACKUP_FOLDER}.tar.gz"
    # fi
    
    # Clean up old backups (keep last 30 days)
    echo "Cleaning up old backups (keeping last 30 days)..."
    find "$BACKUP_DIR" -name "moneyops-*.tar.gz" -type f -mtime +30 -delete
    echo "✓ Cleanup completed"
    
    exit 0
else
    echo "================================================"
    echo "✗ ERROR: Backup file was not created"
    echo "================================================"
    exit 1
fi
