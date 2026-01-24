#!/bin/bash
#
# CarbonCraft - Setup Weekly Learning Cycle Cron Job
#
# This script sets up automated weekly learning cycles that run every Sunday at 2 AM.
#
# Usage:
#   sudo ./scripts/setup-learning-cycle-cron.sh
#
# What it does:
#   1. Creates log directory
#   2. Installs cron job for weekly execution
#   3. Verifies installation
#

set -e  # Exit on error

echo "================================================"
echo "CarbonCraft - Weekly Learning Cycle Setup"
echo "================================================"
echo ""

# Check if running as root or with sudo
if [[ $EUID -ne 0 ]]; then
   echo "❌ This script must be run as root or with sudo"
   echo "   Usage: sudo ./scripts/setup-learning-cycle-cron.sh"
   exit 1
fi

# Configuration
PROJECT_DIR="/opt/carboncraft"
LOG_DIR="/var/log/carboncraft"
CRON_USER="root"  # Run as root to access docker

# Create log directory if it doesn't exist
echo "📁 Creating log directory..."
mkdir -p "$LOG_DIR"
chmod 755 "$LOG_DIR"
echo "   ✓ Log directory: $LOG_DIR"

# Create the cron job entry
CRON_CMD="0 2 * * 0 cd $PROJECT_DIR && docker exec carboncraft_backend python -m app.tasks.weekly_learning_cycle >> $LOG_DIR/learning_cycle_cron.log 2>&1"

echo ""
echo "⏰ Installing cron job..."
echo "   Schedule: Every Sunday at 2:00 AM"
echo "   User: $CRON_USER"
echo "   Command: $CRON_CMD"

# Check if cron job already exists
if crontab -u "$CRON_USER" -l 2>/dev/null | grep -q "weekly_learning_cycle"; then
    echo ""
    echo "⚠️  Cron job already exists!"
    echo ""
    read -p "   Do you want to replace it? (y/n): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        echo "   ❌ Cancelled"
        exit 1
    fi

    # Remove existing cron job
    crontab -u "$CRON_USER" -l 2>/dev/null | grep -v "weekly_learning_cycle" | crontab -u "$CRON_USER" -
    echo "   ✓ Removed existing cron job"
fi

# Add new cron job
(crontab -u "$CRON_USER" -l 2>/dev/null; echo "$CRON_CMD") | crontab -u "$CRON_USER" -
echo "   ✓ Cron job installed"

echo ""
echo "✅ Setup complete!"
echo ""
echo "================================================"
echo "VERIFICATION"
echo "================================================"
echo ""
echo "Current cron jobs for $CRON_USER:"
crontab -u "$CRON_USER" -l | grep "weekly_learning_cycle" || echo "   ⚠️  No cron jobs found"
echo ""

echo "================================================"
echo "NEXT STEPS"
echo "================================================"
echo ""
echo "1. Test the learning cycle manually:"
echo "   docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle --dry-run"
echo ""
echo "2. View cron logs:"
echo "   tail -f $LOG_DIR/learning_cycle_cron.log"
echo ""
echo "3. View learning cycle logs:"
echo "   tail -f $LOG_DIR/learning_cycle.log"
echo ""
echo "4. Check next scheduled run:"
echo "   date -d 'next Sunday 02:00'"
echo ""
echo "5. Manually trigger (for testing):"
echo "   docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle"
echo ""
echo "================================================"
echo "MONITORING"
echo "================================================"
echo ""
echo "• Check if cron is running:"
echo "  systemctl status cron"
echo ""
echo "• View recent cycles in database:"
echo "  docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c \\"
echo "    'SELECT cycle_number, status, conversations_analyzed, prompt_updated, total_cost_usd, created_at FROM learning_cycles ORDER BY cycle_number DESC LIMIT 5;'"
echo ""
echo "• Monitor for errors:"
echo "  grep ERROR $LOG_DIR/learning_cycle.log"
echo ""
echo "================================================"
