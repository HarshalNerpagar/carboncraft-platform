#!/bin/bash
#
# CarbonCraft Disk Monitor
# ========================
#
# Checks disk usage and WAL directory size.
# Logs warnings at 80% usage, auto-prunes Docker at 85%.
#
# Usage: ./disk-monitor.sh
# Crontab: 0 * * * * /opt/carboncraft/scripts/disk-monitor.sh
#

LOG_FILE="/opt/carboncraft/logs/disk-monitor.log"
WARN_THRESHOLD=80
PRUNE_THRESHOLD=85

mkdir -p "$(dirname "$LOG_FILE")"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [$1] $2" >> "$LOG_FILE"
}

# Get disk usage percentage (integer)
USAGE=$(df / --output=pcent | tail -1 | tr -d ' %')

# Check WAL directory size
WAL_DIR="/var/lib/docker/volumes/carboncraft_postgres_data/_data/pg_wal"
if [ -d "$WAL_DIR" ]; then
    WAL_SIZE=$(du -sh "$WAL_DIR" 2>/dev/null | cut -f1)
    WAL_FILES=$(ls "$WAL_DIR" 2>/dev/null | wc -l)
else
    WAL_SIZE="N/A"
    WAL_FILES=0
fi

if [ "$USAGE" -ge "$PRUNE_THRESHOLD" ]; then
    log "CRITICAL" "Disk at ${USAGE}% - auto-pruning Docker resources (WAL: ${WAL_SIZE}, ${WAL_FILES} files)"
    docker image prune -f --filter "until=72h" >> "$LOG_FILE" 2>&1
    docker builder prune -f --filter "until=72h" >> "$LOG_FILE" 2>&1
    docker container prune -f --filter "until=72h" >> "$LOG_FILE" 2>&1

    # Re-check after prune
    USAGE_AFTER=$(df / --output=pcent | tail -1 | tr -d ' %')
    log "INFO" "After prune: disk at ${USAGE_AFTER}%"

    if [ "$USAGE_AFTER" -ge "$PRUNE_THRESHOLD" ]; then
        log "CRITICAL" "Disk still at ${USAGE_AFTER}% after prune - manual intervention needed"
    fi
elif [ "$USAGE" -ge "$WARN_THRESHOLD" ]; then
    log "WARN" "Disk at ${USAGE}% (WAL: ${WAL_SIZE}, ${WAL_FILES} files)"
else
    # Only log every 6 hours when healthy (at 00, 06, 12, 18)
    HOUR=$(date +%H)
    if [ "$((HOUR % 6))" -eq 0 ]; then
        log "INFO" "Disk at ${USAGE}% (WAL: ${WAL_SIZE}, ${WAL_FILES} files)"
    fi
fi

# Alert if WAL directory is over 5GB (indicates archiving regression)
if [ -d "$WAL_DIR" ]; then
    WAL_BYTES=$(du -sb "$WAL_DIR" 2>/dev/null | cut -f1)
    WAL_GB=$((WAL_BYTES / 1073741824))
    if [ "$WAL_GB" -ge 5 ]; then
        log "CRITICAL" "WAL directory is ${WAL_SIZE} (${WAL_FILES} files) - possible WAL accumulation regression"
    fi
fi

# Keep log file from growing unbounded (keep last 1000 lines)
if [ -f "$LOG_FILE" ]; then
    LINE_COUNT=$(wc -l < "$LOG_FILE")
    if [ "$LINE_COUNT" -gt 1000 ]; then
        tail -500 "$LOG_FILE" > "${LOG_FILE}.tmp" && mv "${LOG_FILE}.tmp" "$LOG_FILE"
    fi
fi
