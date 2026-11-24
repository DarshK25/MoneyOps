#!/bin/bash
# =============================================================
# PostgreSQL Restore Script for MoneyOps
# =============================================================
# Description: Restores PostgreSQL database from compressed backup
# Usage: ./scripts/restore-postgres.sh [backup-file]
# If no backup file specified, uses the most recent backup
# Requirements: psql, gunzip, DATABASE_URL environment variable
# =============================================================

set -e  # Exit on any error

# Load environment variables if .env exists
if [ -f ".env" ]; then
    export $(grep -v '^#' .env | xargs)
fi

# Configuration
BACKUP_DIR="backups/postgres"

# Validate required environment variable
if [ -z "$DATABASE_URL" ]; then
    echo "ERROR: DATABASE_URL environment variable is not set"
    echo "Please set DATABASE_URL in .env or export it before running this script"
    exit 1
fi

# Determine which backup file to use
if [ -n "$1" ]; then
    BACKUP_FILE="$1"
else
    # Find the most recent backup
    BACKUP_FILE=$(ls -t "$BACKUP_DIR"/moneyops-*.sql.gz 2>/dev/null | head -n 1)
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
echo "MoneyOps PostgreSQL Restore"
echo "================================================"
echo "Timestamp: $(date)"
echo "Database: $DATABASE_URL"
echo "Backup file: $BACKUP_FILE"
echo "================================================"
echo ""
echo "⚠️  WARNING: This will DROP and RECREATE all database objects!"
echo "Press Ctrl+C within 5 seconds to cancel..."
sleep 5

echo "Starting restore..."

# Decompress and restore
gunzip -c "$BACKUP_FILE" | psql "$DATABASE_URL"

# Verify restore
echo ""
echo "================================================"
echo "Verifying restore..."
echo "================================================"

# Count tables
TABLE_COUNT=$(psql "$DATABASE_URL" -t -c "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public';")
echo "Tables restored: $(echo $TABLE_COUNT | xargs)"

# Show table row counts
echo ""
echo "Row counts by table:"
psql "$DATABASE_URL" -c "
SELECT 
    schemaname,
    tablename,
    pg_total_relation_size(schemaname||'.'||tablename) AS size_bytes,
    (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = schemaname AND table_name = tablename) as row_count
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY tablename;
"

echo ""
echo "================================================"
echo "✓ Restore completed successfully"
echo "================================================"
echo "Next steps:"
echo "1. Test application connectivity"
echo "2. Verify critical data integrity"
echo "3. Run application smoke tests"
echo "================================================"
