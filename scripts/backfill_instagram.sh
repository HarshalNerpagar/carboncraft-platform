#!/usr/bin/env bash
#
# Instagram history backfill runner (for cron).
#
# Runs the importer inside the backend container. The importer is idempotent and
# resumes across runs (finished threads are skipped). When it reports a FULL
# backfill (exit 0), this wrapper removes its own cron entry so it stops running.
# Any other exit code means "more to do" and the cron will fire again next time.
#
set -uo pipefail

LOG_DIR=/opt/carboncraft/logs
LOG="$LOG_DIR/ig_backfill.log"
mkdir -p "$LOG_DIR"

echo "=== $(date '+%F %T') ig backfill start ===" >> "$LOG"
docker exec -e PYTHONPATH=/app -w /app carboncraft_backend \
    python scripts/import_instagram_history.py >> "$LOG" 2>&1
code=$?
echo "=== $(date '+%F %T') ig backfill exit $code ===" >> "$LOG"

if [ "$code" -eq 0 ]; then
    echo "Backfill complete — removing cron entry." >> "$LOG"
    ( crontab -l 2>/dev/null | grep -v 'backfill_instagram.sh' ) | crontab -
fi
