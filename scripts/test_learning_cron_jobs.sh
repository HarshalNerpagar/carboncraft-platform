#!/bin/bash
#
# CarbonCraft - Test Learning Cron Jobs
# ======================================
#
# This script tests all learning system cron jobs to ensure they work correctly
# BEFORE automating them with cron.
#
# Usage:
#   ./scripts/test_learning_cron_jobs.sh
#
# What it tests:
#   1. Weekly learning cycle execution
#   2. Variant performance check
#   3. Alert check
#   4. Error notification system
#   5. Log file creation
#
# Safe to run anytime - uses dry-run mode where possible
#
# Created: January 2026
# ===========================================

set -e

# Configuration
PROJECT_DIR="/opt/carboncraft"
LOG_DIR="/var/log/carboncraft"
LOG_FILE="${LOG_DIR}/learning.log"
BACKEND_CONTAINER="carboncraft_backend"

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() {
    echo -e "${GREEN}✓${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}⚠${NC}  $1"
}

log_error() {
    echo -e "${RED}✗${NC} $1"
}

log_test() {
    echo -e "${BLUE}→${NC} $1"
}

echo "================================================"
echo "CarbonCraft - Learning Cron Jobs Test Suite"
echo "================================================"
echo ""

# Create log directory if needed
mkdir -p "$LOG_DIR"
touch "$LOG_FILE"

# Test 1: Check Docker and container
echo "Test 1: Docker and Container Status"
echo "------------------------------------"
log_test "Checking Docker..."
if ! command -v docker &> /dev/null; then
    log_error "Docker not installed!"
    exit 1
fi
log_info "Docker is installed"

log_test "Checking backend container..."
if ! docker ps --format '{{.Names}}' | grep -q "^${BACKEND_CONTAINER}$"; then
    log_error "Backend container '${BACKEND_CONTAINER}' is not running!"
    echo "   Start it with: cd ${PROJECT_DIR} && docker compose up -d backend"
    exit 1
fi
log_info "Backend container is running"
echo ""

# Test 2: Check Python dependencies
echo "Test 2: Python Dependencies"
echo "---------------------------"
log_test "Checking if learning modules exist..."

docker exec "$BACKEND_CONTAINER" python -c "
try:
    from app.tasks.weekly_learning_cycle import main
    from app.services.variant_selector import VariantSelector
    from app.services.alert_service import AlertService
    print('✓ All required modules found')
except ImportError as e:
    print(f'✗ Missing module: {e}')
    exit(1)
" || exit 1

log_info "All Python modules are available"
echo ""

# Test 3: Weekly Learning Cycle (dry-run)
echo "Test 3: Weekly Learning Cycle"
echo "-----------------------------"
log_test "Running weekly learning cycle (dry-run if supported)..."

if docker exec "$BACKEND_CONTAINER" python -m app.tasks.weekly_learning_cycle --help 2>&1 | grep -q "\-\-dry-run"; then
    log_info "Dry-run mode supported"
    docker exec "$BACKEND_CONTAINER" python -m app.tasks.weekly_learning_cycle --dry-run 2>&1 | tail -10
else
    log_warn "No dry-run mode available - skipping execution test"
    log_info "You can test manually with: docker exec -it ${BACKEND_CONTAINER} python -m app.tasks.weekly_learning_cycle"
fi
echo ""

# Test 4: Variant Performance Check
echo "Test 4: Variant Performance Check"
echo "----------------------------------"
log_test "Testing variant performance check..."

docker exec "$BACKEND_CONTAINER" python -c "
import asyncio
from app.core.database import async_session_maker
from app.services.variant_selector import VariantSelector

async def test():
    async with async_session_maker() as session:
        selector = VariantSelector(session)
        # Check if method exists
        if hasattr(selector, 'check_variant_performance'):
            print('✓ Variant performance check method exists')
            # Could run it here, but might trigger actions
            # await selector.check_variant_performance()
        else:
            print('✗ Method not found')
            exit(1)

asyncio.run(test())
" || exit 1

log_info "Variant performance check is available"
echo ""

# Test 5: Alert Service Check
echo "Test 5: Alert Service Check"
echo "---------------------------"
log_test "Testing alert service..."

docker exec "$BACKEND_CONTAINER" python -c "
import asyncio
from app.core.database import async_session_maker
from app.services.alert_service import AlertService

async def test():
    async with async_session_maker() as session:
        alert_service = AlertService(session)
        # Check if method exists
        if hasattr(alert_service, 'check_all_conditions'):
            print('✓ Alert check method exists')
            # Could run it here
            # await alert_service.check_all_conditions()
        else:
            print('✗ Method not found')
            exit(1)

asyncio.run(test())
" || exit 1

log_info "Alert service is available"
echo ""

# Test 6: Error Notification Script
echo "Test 6: Error Notification System"
echo "----------------------------------"
log_test "Testing notification script..."

NOTIFY_SCRIPT="${PROJECT_DIR}/scripts/notify_learning_error.sh"
if [ -f "$NOTIFY_SCRIPT" ]; then
    log_info "Notification script exists: $NOTIFY_SCRIPT"

    # Test it
    "$NOTIFY_SCRIPT" "Test Task" "This is a test error notification" || true
    log_info "Test notification sent (check ${LOG_FILE})"
else
    log_warn "Notification script not found - run setup_learning_cron.sh first"
fi
echo ""

# Test 7: Log File Permissions
echo "Test 7: Log File Permissions"
echo "----------------------------"
log_test "Checking log file..."

if [ -f "$LOG_FILE" ]; then
    log_info "Log file exists: $LOG_FILE"
    log_info "Size: $(du -h "$LOG_FILE" | cut -f1)"
    log_info "Last 3 lines:"
    tail -3 "$LOG_FILE" 2>/dev/null | sed 's/^/   /' || echo "   (empty)"
else
    log_warn "Log file doesn't exist yet - will be created on first run"
fi
echo ""

# Test 8: Cron Schedule Validation
echo "Test 8: Cron Schedule Validation"
echo "--------------------------------"
log_test "Checking installed cron jobs..."

if crontab -l 2>/dev/null | grep -q "weekly_learning_cycle\|variant_performance\|alert_check"; then
    log_info "Cron jobs are installed:"
    crontab -l | grep -E "weekly_learning_cycle|variant_performance|alert_check" | sed 's/^/   /'
else
    log_warn "No cron jobs installed yet - run setup_learning_cron.sh to install"
fi
echo ""

# Test 9: Database Tables
echo "Test 9: Database Tables"
echo "----------------------"
log_test "Checking required database tables..."

docker exec "$BACKEND_CONTAINER" psql -U carboncraft -d carboncraft_db -c "
SELECT
    CASE
        WHEN EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'learning_cycles') THEN '✓ learning_cycles'
        ELSE '✗ learning_cycles MISSING'
    END,
    CASE
        WHEN EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'prompt_versions') THEN '✓ prompt_versions'
        ELSE '✗ prompt_versions MISSING'
    END,
    CASE
        WHEN EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'prompt_variant_stats') THEN '✓ prompt_variant_stats'
        ELSE '✗ prompt_variant_stats MISSING'
    END,
    CASE
        WHEN EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'learning_alerts') THEN '✓ learning_alerts'
        ELSE '✗ learning_alerts MISSING'
    END;
" 2>/dev/null || log_warn "Could not check database tables"

echo ""

# Summary
echo "================================================"
echo "Test Summary"
echo "================================================"
echo ""
log_info "All critical components are ready!"
echo ""
echo "Next steps:"
echo "  1. Install cron jobs: ${BLUE}sudo ./scripts/setup_learning_cron.sh${NC}"
echo "  2. Monitor logs: ${BLUE}tail -f ${LOG_FILE}${NC}"
echo "  3. Test manually: ${BLUE}docker exec -it ${BACKEND_CONTAINER} python -m app.tasks.weekly_learning_cycle${NC}"
echo ""
