#!/bin/bash
#
# CarbonCraft - Test Weekly Learning Cycle
#
# Quick test script to verify the learning cycle works correctly.
#
# Usage:
#   ./scripts/test-learning-cycle.sh [--full]
#
# Options:
#   --full    Run full learning cycle (default: dry-run only)
#

set -e

echo "================================================"
echo "CarbonCraft - Learning Cycle Test"
echo "================================================"
echo ""

# Configuration
PROJECT_DIR="/opt/carboncraft"
FULL_RUN=false

# Parse arguments
if [[ "$1" == "--full" ]]; then
    FULL_RUN=true
fi

# Check if backend container is running
if ! docker ps | grep -q carboncraft_backend; then
    echo "❌ Backend container is not running!"
    echo "   Start it with: docker compose up -d backend"
    exit 1
fi

echo "✓ Backend container is running"
echo ""

# Test 1: Check if module can be imported
echo "TEST 1: Module Import"
echo "-------------------"
if docker exec carboncraft_backend python -c "from app.tasks.weekly_learning_cycle import main" 2>/dev/null; then
    echo "✓ Module imports successfully"
else
    echo "❌ Module import failed!"
    docker exec carboncraft_backend python -c "from app.tasks.weekly_learning_cycle import main"
    exit 1
fi
echo ""

# Test 2: Check database connectivity
echo "TEST 2: Database Connectivity"
echo "----------------------------"
if docker exec carboncraft_backend python -c "
import asyncio
from app.core.database import get_db
from sqlalchemy import text

async def test_db():
    async for db in get_db():
        result = await db.execute(text('SELECT 1'))
        print('✓ Database connection successful')
        break

asyncio.run(test_db())
" 2>/dev/null; then
    echo "✓ Database is accessible"
else
    echo "❌ Database connection failed!"
    exit 1
fi
echo ""

# Test 3: Check environment variables
echo "TEST 3: Environment Variables"
echo "----------------------------"
docker exec carboncraft_backend python -c "
import os
required = ['DATABASE_URL', 'ANTHROPIC_API_KEY']
missing = [var for var in required if not os.getenv(var)]
if missing:
    print(f'❌ Missing: {', '.join(missing)}')
    exit(1)
else:
    print('✓ All required variables present')
"
echo ""

# Test 4: Check if there are conversations to analyze
echo "TEST 4: Data Availability"
echo "------------------------"
CONV_COUNT=$(docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -t -c \
    "SELECT COUNT(*) FROM conversations WHERE created_at >= NOW() - INTERVAL '7 days' AND message_count >= 5;" \
    2>/dev/null | tr -d ' ')

if [[ -z "$CONV_COUNT" ]]; then
    echo "❌ Failed to query database"
    exit 1
elif [[ "$CONV_COUNT" -eq 0 ]]; then
    echo "⚠️  No conversations available for analysis"
    echo "   This is normal for a new installation"
    echo "   The learning cycle will run when data is available"
else
    echo "✓ Found $CONV_COUNT conversations for potential analysis"
fi
echo ""

# Test 5: Dry run
echo "TEST 5: Dry Run Execution"
echo "------------------------"
if [[ "$FULL_RUN" == "true" ]]; then
    echo "⚠️  Skipping dry run (--full flag provided)"
else
    echo "Running dry-run (no changes will be made)..."
    echo ""

    if docker exec carboncraft_backend python -m app.tasks.weekly_learning_cycle --dry-run --top-n 5 --lookback-days 30; then
        echo ""
        echo "✓ Dry run completed successfully"
    else
        echo ""
        echo "❌ Dry run failed!"
        echo "   Check logs above for error details"
        exit 1
    fi
fi
echo ""

# Test 6: Full run (if requested)
if [[ "$FULL_RUN" == "true" ]]; then
    echo "TEST 6: Full Learning Cycle"
    echo "--------------------------"
    echo "⚠️  WARNING: This will actually update prompts and run AI analysis"
    echo ""
    read -p "Continue? (y/n): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        echo "Cancelled"
        exit 0
    fi

    echo ""
    echo "Running full learning cycle with limited scope (top 10 conversations)..."
    echo ""

    if docker exec carboncraft_backend python -m app.tasks.weekly_learning_cycle --top-n 10 --lookback-days 30; then
        echo ""
        echo "✓ Full learning cycle completed successfully"
    else
        echo ""
        echo "❌ Learning cycle failed!"
        echo "   Check logs for error details"
        exit 1
    fi
fi

echo ""
echo "================================================"
echo "✅ ALL TESTS PASSED"
echo "================================================"
echo ""
echo "The learning cycle is ready for production use."
echo ""
echo "Next steps:"
echo "  1. Install cron job: sudo ./scripts/setup-learning-cycle-cron.sh"
echo "  2. Monitor logs: tail -f /var/log/carboncraft/learning_cycle.log"
echo "  3. Check database: SELECT * FROM learning_cycles ORDER BY cycle_number DESC LIMIT 5;"
echo ""
