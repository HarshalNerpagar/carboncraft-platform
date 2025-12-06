#!/bin/bash
# ===========================================
# CarbonCraft Database Backup Script
# ===========================================
# Run daily via cron: 0 2 * * * /opt/carboncraft/scripts/backup.sh

set -e

# Configuration
BACKUP_DIR="/opt/carboncraft/backups"
CONTAINER_NAME="carboncraft_postgres"
DB_NAME="carboncraft_db"
DB_USER="carboncraft"
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/carboncraft_db_$DATE.sql"
LOG_FILE="/opt/carboncraft/logs/backup.log"

# Create backup directory if not exists
mkdir -p "$BACKUP_DIR"

# Log function
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

log "Starting database backup..."

# Create backup using pg_dump inside container
if docker exec "$CONTAINER_NAME" pg_dump -U "$DB_USER" -d "$DB_NAME" > "$BACKUP_FILE" 2>> "$LOG_FILE"; then
    log "Backup created: $BACKUP_FILE"

    # Get file size
    SIZE=$(du -h "$BACKUP_FILE" | cut -f1)
    log "Backup size: $SIZE"

    # Compress backup
    gzip "$BACKUP_FILE"
    log "Backup compressed: ${BACKUP_FILE}.gz"
else
    log "ERROR: Backup failed!"
    exit 1
fi

# Delete backups older than 30 days
log "Cleaning up old backups..."
find "$BACKUP_DIR" -name "*.sql.gz" -mtime +30 -delete
log "Old backups cleaned"

# Count remaining backups
COUNT=$(find "$BACKUP_DIR" -name "*.sql.gz" | wc -l)
log "Total backups retained: $COUNT"

log "Backup completed successfully!"
