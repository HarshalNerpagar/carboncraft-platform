#!/bin/bash
# Setup Weekly Learning Cycle Cron Job
# Runs every Sunday at 11 PM

set -e

echo "Setting up weekly learning cycle cron job..."

# Create cron entry
CRON_ENTRY="0 23 * * 0 docker exec carboncraft_backend python /app/scripts/weekly_learning_cycle.py >> /app/logs/learning_cycle.log 2>&1"

# Add to crontab (remove existing entry if present)
(crontab -l 2>/dev/null | grep -v "weekly_learning_cycle.py" || true; echo "$CRON_ENTRY") | crontab -

echo "✓ Cron job installed:"
crontab -l | grep "weekly_learning_cycle"

echo ""
echo "Learning cycle will run every Sunday at 11 PM"
echo "Logs will be written to /app/logs/learning_cycle.log inside the container"
echo ""
echo "To view logs:"
echo "  docker exec carboncraft_backend tail -f /app/logs/learning_cycle.log"
echo ""
echo "To trigger manually:"
echo "  docker exec carboncraft_backend python /app/scripts/weekly_learning_cycle.py"
