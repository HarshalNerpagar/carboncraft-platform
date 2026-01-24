#!/bin/bash
#
# CarbonCraft - Setup Automated Learning Cycle Cron Jobs
# ========================================================
#
# This script sets up comprehensive cron jobs for the AI learning system:
#   - Weekly Teacher AI analysis (Sunday 2 AM IST)
#   - Daily variant performance check (every day 1 AM IST)
#   - Daily alert check (every day 3 AM IST)
#
# Usage:
#   sudo ./scripts/setup_learning_cron.sh
#
# What it does:
#   1. Creates log directories with proper permissions
#   2. Installs cron jobs for automated execution
#   3. Sets up log rotation to prevent disk bloat
#   4. Configures error notifications
#   5. Verifies installation
#
# Requirements:
#   - Must run as root (needs cron access)
#   - Docker must be installed and running
#   - Backend container must exist
#
# Created: January 2026
# ===========================================

set -e  # Exit on error
set -u  # Exit on undefined variable

# ===========================================
# Configuration
# ===========================================

PROJECT_DIR="/opt/carboncraft"
LOG_DIR="/var/log/carboncraft"
LOG_FILE="${LOG_DIR}/learning.log"
CRON_USER="root"  # Run as root to access docker

# Container name
BACKEND_CONTAINER="carboncraft_backend"

# Email for error notifications (optional)
NOTIFICATION_EMAIL="${NOTIFICATION_EMAIL:-}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# ===========================================
# Functions
# ===========================================

log_info() {
    echo -e "${GREEN}✓${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}⚠${NC}  $1"
}

log_error() {
    echo -e "${RED}✗${NC} $1"
}

log_header() {
    echo ""
    echo "================================================"
    echo "$1"
    echo "================================================"
    echo ""
}

check_root() {
    if [[ $EUID -ne 0 ]]; then
        log_error "This script must be run as root or with sudo"
        echo "   Usage: sudo ./scripts/setup_learning_cron.sh"
        exit 1
    fi
}

check_docker() {
    log_info "Checking Docker installation..."

    if ! command -v docker &> /dev/null; then
        log_error "Docker is not installed!"
        echo "   Please install Docker first: https://docs.docker.com/engine/install/"
        exit 1
    fi

    if ! docker ps &> /dev/null; then
        log_error "Docker is not running or you don't have permission!"
        echo "   Start Docker: sudo systemctl start docker"
        exit 1
    fi

    log_info "Docker is installed and running"
}

check_backend_container() {
    log_info "Checking backend container..."

    if ! docker ps --format '{{.Names}}' | grep -q "^${BACKEND_CONTAINER}$"; then
        log_warn "Backend container '${BACKEND_CONTAINER}' is not running!"
        echo "   Start it with: cd ${PROJECT_DIR} && docker compose up -d backend"

        read -p "   Continue anyway? (y/n): " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            exit 1
        fi
    else
        log_info "Backend container is running"
    fi
}

create_log_directories() {
    log_info "Creating log directories..."

    mkdir -p "$LOG_DIR"
    chmod 755 "$LOG_DIR"

    # Create empty log file if it doesn't exist
    touch "$LOG_FILE"
    chmod 644 "$LOG_FILE"

    log_info "Log directory: $LOG_DIR"
    log_info "Log file: $LOG_FILE"
}

setup_log_rotation() {
    log_info "Setting up log rotation..."

    local logrotate_config="/etc/logrotate.d/carboncraft-learning"

    cat > "$logrotate_config" << 'EOF'
/var/log/carboncraft/learning.log {
    daily
    rotate 30
    compress
    delaycompress
    notifempty
    missingok
    create 0644 root root
    postrotate
        # Send USR1 signal to reload logs if needed
        # (Not needed for append-only logs)
    endscript
}
EOF

    chmod 644 "$logrotate_config"
    log_info "Log rotation configured: $logrotate_config"
    log_info "Logs will be kept for 30 days with daily rotation"
}

create_notification_script() {
    log_info "Creating error notification script..."

    local notify_script="${PROJECT_DIR}/scripts/notify_learning_error.sh"

    cat > "$notify_script" << 'EOF'
#!/bin/bash
#
# Send notification when learning task fails
#
# Usage: ./notify_learning_error.sh "task_name" "error_message"
#

TASK_NAME="$1"
ERROR_MSG="$2"
LOG_FILE="/var/log/carboncraft/learning.log"

# Log to file
echo "[$(date '+%Y-%m-%d %H:%M:%S')] [ERROR] [${TASK_NAME}] ${ERROR_MSG}" >> "$LOG_FILE"

# If email is configured, send notification
if [ -n "${NOTIFICATION_EMAIL:-}" ] && command -v mail &> /dev/null; then
    echo -e "CarbonCraft Learning System Error\n\nTask: ${TASK_NAME}\nError: ${ERROR_MSG}\n\nTime: $(date)\nServer: $(hostname)" | \
        mail -s "[CarbonCraft Alert] Learning Task Failed: ${TASK_NAME}" "$NOTIFICATION_EMAIL"
fi

# Could also send to Slack webhook here if configured
# SLACK_WEBHOOK="${SLACK_WEBHOOK:-}"
# if [ -n "$SLACK_WEBHOOK" ]; then
#     curl -X POST "$SLACK_WEBHOOK" -H 'Content-Type: application/json' \
#         -d "{\"text\":\"❌ Learning Task Failed: ${TASK_NAME}\\n${ERROR_MSG}\"}"
# fi
EOF

    chmod +x "$notify_script"
    log_info "Notification script created: $notify_script"
}

install_cron_jobs() {
    log_header "Installing Cron Jobs"

    # Remove existing learning-related cron jobs
    log_info "Removing existing learning cron jobs (if any)..."
    crontab -u "$CRON_USER" -l 2>/dev/null | grep -v "weekly_learning_cycle\|variant_performance\|alert_check" | crontab -u "$CRON_USER" - || true

    # Define cron jobs
    local weekly_learning="0 2 * * 0 cd ${PROJECT_DIR} && docker exec ${BACKEND_CONTAINER} python -m app.tasks.weekly_learning_cycle >> ${LOG_FILE} 2>&1 || ${PROJECT_DIR}/scripts/notify_learning_error.sh 'Weekly Learning Cycle' 'Execution failed - check ${LOG_FILE}'"

    local daily_variant="0 1 * * * cd ${PROJECT_DIR} && docker exec ${BACKEND_CONTAINER} python -c 'import asyncio; from app.core.database import async_session_maker; from app.services.variant_selector import VariantSelector; async def check(): async with async_session_maker() as s: vs = VariantSelector(s); await vs.check_variant_performance(); asyncio.run(check())' >> ${LOG_FILE} 2>&1 || ${PROJECT_DIR}/scripts/notify_learning_error.sh 'Variant Performance Check' 'Execution failed - check ${LOG_FILE}'"

    local daily_alerts="0 3 * * * cd ${PROJECT_DIR} && docker exec ${BACKEND_CONTAINER} python -c 'import asyncio; from app.core.database import async_session_maker; from app.services.alert_service import AlertService; async def check(): async with async_session_maker() as s: alert = AlertService(s); await alert.check_all_conditions(); asyncio.run(check())' >> ${LOG_FILE} 2>&1 || ${PROJECT_DIR}/scripts/notify_learning_error.sh 'Alert Check' 'Execution failed - check ${LOG_FILE}'"

    # Add cron jobs
    (crontab -u "$CRON_USER" -l 2>/dev/null; echo ""; echo "# CarbonCraft AI Learning System - Auto-generated by setup_learning_cron.sh"; echo "$weekly_learning"; echo "$daily_variant"; echo "$daily_alerts") | crontab -u "$CRON_USER" -

    log_info "Weekly Teacher AI analysis: Sunday 2:00 AM IST"
    log_info "Daily variant performance: Every day 1:00 AM IST"
    log_info "Daily alert check: Every day 3:00 AM IST"
}

verify_installation() {
    log_header "Verification"

    log_info "Checking cron service status..."
    if systemctl is-active --quiet cron 2>/dev/null || systemctl is-active --quiet crond 2>/dev/null; then
        log_info "Cron service is running"
    else
        log_warn "Cron service might not be running"
        echo "   Start it with: sudo systemctl start cron"
    fi

    echo ""
    log_info "Installed cron jobs for $CRON_USER:"
    echo ""
    crontab -u "$CRON_USER" -l | grep -E "weekly_learning_cycle|variant_performance|alert_check" || log_warn "No cron jobs found!"
    echo ""
}

show_next_steps() {
    log_header "Next Steps"

    echo "1. Test weekly learning cycle manually:"
    echo "   ${BLUE}docker exec -it ${BACKEND_CONTAINER} python -m app.tasks.weekly_learning_cycle${NC}"
    echo ""

    echo "2. View learning logs (real-time):"
    echo "   ${BLUE}tail -f ${LOG_FILE}${NC}"
    echo ""

    echo "3. Check next scheduled run times:"
    echo "   Weekly learning:  ${BLUE}$(date -d 'next Sunday 02:00' 2>/dev/null || echo 'Sunday 02:00 AM IST')${NC}"
    echo "   Variant check:    ${BLUE}$(date -d 'tomorrow 01:00' 2>/dev/null || echo 'Daily 01:00 AM IST')${NC}"
    echo "   Alert check:      ${BLUE}$(date -d 'tomorrow 03:00' 2>/dev/null || echo 'Daily 03:00 AM IST')${NC}"
    echo ""

    echo "4. View cron jobs:"
    echo "   ${BLUE}crontab -l${NC}"
    echo ""

    echo "5. Remove cron jobs (if needed):"
    echo "   ${BLUE}crontab -e${NC}  # Delete the CarbonCraft learning lines"
    echo ""
}

show_monitoring_commands() {
    log_header "Monitoring Commands"

    echo "• Check if cron is running:"
    echo "  ${BLUE}systemctl status cron${NC}"
    echo ""

    echo "• View recent learning cycles:"
    echo "  ${BLUE}docker exec ${BACKEND_CONTAINER} psql -U carboncraft -d carboncraft_db -c \\${NC}"
    echo "  ${BLUE}  \"SELECT cycle_number, status, conversations_analyzed, prompt_updated, created_at FROM learning_cycles ORDER BY cycle_number DESC LIMIT 5;\"${NC}"
    echo ""

    echo "• Monitor for errors in logs:"
    echo "  ${BLUE}grep -i error ${LOG_FILE} | tail -20${NC}"
    echo ""

    echo "• Check variant performance:"
    echo "  ${BLUE}docker exec ${BACKEND_CONTAINER} psql -U carboncraft -d carboncraft_db -c \\${NC}"
    echo "  ${BLUE}  \"SELECT variant_id, wins, trials, win_rate FROM prompt_variant_stats ORDER BY variant_id;\"${NC}"
    echo ""

    echo "• View alerts:"
    echo "  ${BLUE}docker exec ${BACKEND_CONTAINER} psql -U carboncraft -d carboncraft_db -c \\${NC}"
    echo "  ${BLUE}  \"SELECT alert_type, severity, status, created_at FROM learning_alerts ORDER BY created_at DESC LIMIT 10;\"${NC}"
    echo ""

    echo "• Test notification system:"
    echo "  ${BLUE}${PROJECT_DIR}/scripts/notify_learning_error.sh 'Test' 'This is a test notification'${NC}"
    echo ""
}

show_configuration_options() {
    log_header "Configuration Options"

    echo "Email Notifications (optional):"
    echo "  Set environment variable before running this script:"
    echo "  ${BLUE}export NOTIFICATION_EMAIL='your-email@example.com'${NC}"
    echo "  ${BLUE}sudo -E ./scripts/setup_learning_cron.sh${NC}"
    echo ""

    echo "Slack Notifications (optional):"
    echo "  Edit ${PROJECT_DIR}/scripts/notify_learning_error.sh"
    echo "  Add your Slack webhook URL and uncomment the Slack section"
    echo ""

    echo "Change Schedule:"
    echo "  Edit cron jobs: ${BLUE}crontab -e${NC}"
    echo "  Cron format: minute hour day month weekday"
    echo "  Example: ${BLUE}0 2 * * 0${NC} = Sunday at 2:00 AM"
    echo ""
}

# ===========================================
# Main
# ===========================================

main() {
    log_header "CarbonCraft - Automated Learning Cycle Setup"

    # Pre-flight checks
    check_root
    check_docker
    check_backend_container

    # Setup
    create_log_directories
    setup_log_rotation
    create_notification_script
    install_cron_jobs

    # Verification
    verify_installation

    # Success
    echo ""
    log_header "✅ Setup Complete!"

    show_next_steps
    show_monitoring_commands
    show_configuration_options

    log_info "All learning cron jobs have been installed successfully!"
    echo ""
}

main "$@"
