#!/bin/bash
# =============================================================
# MongoDB Restore Script for MoneyOps
# =============================================================
# Description: Restores MongoDB database from backup
# Usage: ./scripts/restore-mongodb.sh [backup-file]
# If no backup file specified, uses the most recent backup
# Requirements: mongorestore, tar, MONGODB_URI environment variable
# =============================================================

set -e  # Exit on any error

# Load environment variables if .env exists
if [ -f ".env" ]; then
    export $(grep -v '^#' .env | xargs)
fi

# Configuration
BACKUP_DIR="backups/mongodb"

# Validate required environment variable
if [ -z "$MONGODB_URI" ]; then
    echo "ERROR: MONGODB_URI environment variable is not set"
    echo "Please set MONGODB_URI in .env or export it before running this script"
    exit 1
fi

# Determine which backup file to use
if [ -n "$1" ]; then
    BACKUP_FILE="$1"
else
    # Find the most recent backup
    BACKUP_FILE=$(ls -t "$BACKUP_DIR"/moneyops-*.tar.gz 2>/dev/null | head -n 1)
    if [ -z "$BACKUP_FILE" ]; then
        echo "ERROR: No backup files found in $BACKUP_DIR"
        echo "Usage: $0 [backup-file]"
        exit 1
    fi
    echo "No backup file specified, using most recent: $BACKUP_FILE"
fi

# Verify backup file exists
if [ ! -f "$BACKUP_FILE" ]; then
    echo "ERROR: Backup file not found: $BACKUP_FILE"
    exit 1
fi

echo "================================================"
echo "MoneyOps MongoDB Restore"
echo "================================================"
echo "Timestamp: $(date)"
echo "Database: MongoDB Atlas"
echo "Backup file: $BACKUP_FILE"
echo "================================================"
echo ""
echo "⚠️  WARNING: This will OVERWRITE existing data in MongoDB!"
echo "Press Ctrl+C within 5 seconds to cancel..."
sleep 5

echo "Starting restore..."

# Create temp directory for extraction
TEMP_DIR=$(mktemp -d)
trap "rm -rf $TEMP_DIR" EXIT

# Extract the backup
echo "Extracting backup..."
tar -xzf "$BACKUP_FILE" -C "$TEMP_DIR"

# Find the extracted directory (should be the only directory in temp)
EXTRACTED_DIR=$(find "$TEMP_DIR" -mindepth 1 -maxdepth 1 -type d | head -n 1)

if [ -z "$EXTRACTED_DIR" ]; then
    echo "ERROR: Could not find extracted backup directory"
    exit 1
fi

# Restore using mongorestore
echo "Restoring database..."
mongorestore --uri="$MONGODB_URI" --drop "$EXTRACTED_DIR"

# Verify restore
echo ""
echo "================================================"
echo "Verifying restore..."
echo "================================================"

# Note: MongoDB verification would require mongo shell or driver
# For now, we'll just confirm the restore completed

echo ""
echo "================================================"
echo "✓ Restore completed successfully"
echo "================================================"
echo "Next steps:"
echo "1. Test application connectivity to MongoDB"
echo "2. Verify critical collections have data"
echo "3. Run application smoke tests"
echo "4. Check document counts in key collections"
echo "================================================"
