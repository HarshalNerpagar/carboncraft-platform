# Weekly Learning Cycle - Quick Start Guide

Complete guide to setting up and running the automated Teacher-Student learning system.

## Table of Contents

1. [Overview](#overview)
2. [Installation](#installation)
3. [Testing](#testing)
4. [Scheduling](#scheduling)
5. [Monitoring](#monitoring)
6. [Troubleshooting](#troubleshooting)

---

## Overview

The Weekly Learning Cycle is an automated system that:

- Runs every **Sunday at 2 AM**
- Analyzes **top 100 conversations** from the past week
- Uses **Teacher AI (Claude)** to extract winning patterns
- Generates **optimized prompts** for Student AI (Sarvam-M)
- Costs approximately **$5 per cycle**
- Fully automated with **error recovery**

**Architecture:**
```
Production Conversations → Selection → Analysis → Pattern Extraction → Prompt Optimization → PromptVersion Update
```

---

## Installation

### Prerequisites

Ensure these are running:
```bash
# Check Docker services
docker ps | grep carboncraft

# Should see:
# - carboncraft_backend
# - carboncraft_postgres
# - carboncraft_redis
```

### Step 1: Verify Files

```bash
# Check that task files exist
ls -la /opt/carboncraft/backend/app/tasks/

# You should see:
# - __init__.py
# - weekly_learning_cycle.py
# - README.md
```

### Step 2: Create Log Directory

```bash
# Create log directory (as root)
sudo mkdir -p /var/log/carboncraft
sudo chmod 755 /var/log/carboncraft
```

### Step 3: Test Installation

```bash
# Run the test script
cd /opt/carboncraft
./scripts/test-learning-cycle.sh

# This will:
# - Check module imports
# - Verify database connectivity
# - Validate environment variables
# - Run a dry-run test
```

**Expected output:**
```
================================================
CarbonCraft - Learning Cycle Test
================================================

TEST 1: Module Import
-------------------
✓ Module imports successfully

TEST 2: Database Connectivity
----------------------------
✓ Database is accessible

TEST 3: Environment Variables
----------------------------
✓ All required variables present

TEST 4: Data Availability
------------------------
✓ Found 45 conversations for potential analysis

TEST 5: Dry Run Execution
------------------------
Running dry-run (no changes will be made)...

[... progress logs ...]

✓ Dry run completed successfully

================================================
✅ ALL TESTS PASSED
================================================
```

### Step 4: Install Cron Job

```bash
# Run the setup script (as root)
sudo ./scripts/setup-learning-cycle-cron.sh

# This will:
# - Create log directory
# - Install cron job for Sunday 2 AM
# - Show verification steps
```

**Expected output:**
```
================================================
CarbonCraft - Weekly Learning Cycle Setup
================================================

📁 Creating log directory...
   ✓ Log directory: /var/log/carboncraft

⏰ Installing cron job...
   Schedule: Every Sunday at 2:00 AM
   User: root
   Command: 0 2 * * 0 cd /opt/carboncraft && docker exec ...
   ✓ Cron job installed

✅ Setup complete!
```

---

## Testing

### Manual Dry Run (Recommended First)

```bash
# Test without making any changes
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle --dry-run

# Options:
#   --dry-run              Don't update prompts or send emails
#   --top-n 10            Analyze only 10 conversations (faster)
#   --lookback-days 30    Look back 30 days (more data)
```

### Small-Scale Real Run

```bash
# Run on limited data (top 10 conversations)
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle \
    --top-n 10 \
    --lookback-days 30

# This will:
# - Actually analyze conversations
# - Generate real patterns
# - Update PromptVersion table
# - Show cost summary
```

### Full Production Run

```bash
# Run the full learning cycle (top 100 conversations)
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle

# This takes 15-30 minutes and costs ~$5
```

### Resume from Failure

If a cycle fails, you can resume from the last checkpoint:

```bash
# Get cycle ID from logs
docker logs carboncraft_backend | grep "Created cycle"

# Example output:
# Created cycle #5 (ID: 550e8400-e29b-41d4-a716-446655440000)

# Resume from that cycle
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle \
    --resume 550e8400-e29b-41d4-a716-446655440000
```

---

## Scheduling

### Verify Cron Installation

```bash
# Check if cron job is installed
crontab -l | grep weekly_learning_cycle

# Expected output:
# 0 2 * * 0 cd /opt/carboncraft && docker exec carboncraft_backend python -m app.tasks.weekly_learning_cycle >> /var/log/carboncraft/learning_cycle_cron.log 2>&1
```

### Check Next Run Time

```bash
# When will the next cycle run?
date -d 'next Sunday 02:00'

# Example output:
# Sun Feb  4 02:00:00 UTC 2024
```

### Modify Schedule

```bash
# Edit crontab
crontab -e

# Cron syntax:
# ┌───────────── minute (0 - 59)
# │ ┌───────────── hour (0 - 23)
# │ │ ┌───────────── day of month (1 - 31)
# │ │ │ ┌───────────── month (1 - 12)
# │ │ │ │ ┌───────────── day of week (0 - 6, Sunday = 0)
# │ │ │ │ │
# * * * * *  command

# Examples:
0 2 * * 0  # Every Sunday at 2 AM (current)
0 3 * * 0  # Every Sunday at 3 AM
0 2 * * 1  # Every Monday at 2 AM
0 2 1 * *  # First day of every month at 2 AM
```

### Disable Cron Job

```bash
# Remove cron job
crontab -l | grep -v weekly_learning_cycle | crontab -

# Verify removal
crontab -l
```

---

## Monitoring

### Real-Time Logs

```bash
# Watch live logs during execution
docker logs -f carboncraft_backend | grep "LEARNING CYCLE"

# Or use the log file
tail -f /var/log/carboncraft/learning_cycle.log

# Cron execution logs
tail -f /var/log/carboncraft/learning_cycle_cron.log
```

### Database Monitoring

```sql
-- Connect to database
docker exec -it carboncraft_postgres psql -U carboncraft -d carboncraft_db

-- View recent cycles
SELECT
    cycle_number,
    status,
    conversations_analyzed,
    new_patterns_discovered,
    prompt_updated,
    total_cost_usd,
    started_at,
    completed_at
FROM learning_cycles
ORDER BY cycle_number DESC
LIMIT 10;

-- View active/failed cycles
SELECT * FROM learning_cycles
WHERE status IN ('processing', 'failed')
ORDER BY started_at DESC;

-- View patterns discovered
SELECT
    pattern_type,
    pattern_name,
    success_rate,
    times_observed,
    created_at
FROM extracted_patterns
WHERE is_active = true
ORDER BY success_rate DESC
LIMIT 20;

-- View prompt versions
SELECT
    version,
    is_active,
    conversations_handled,
    conversion_rate,
    created_at,
    activated_at
FROM prompt_versions
ORDER BY created_at DESC;
```

### Cost Tracking

```sql
-- Total cost by cycle
SELECT
    cycle_number,
    total_cost_usd,
    total_tokens_used,
    conversations_analyzed,
    (total_cost_usd / conversations_analyzed) as cost_per_conversation
FROM learning_cycles
WHERE status = 'completed'
ORDER BY cycle_number DESC;

-- Monthly cost summary
SELECT
    DATE_TRUNC('month', created_at) as month,
    COUNT(*) as cycles_run,
    SUM(total_cost_usd) as total_cost,
    AVG(total_cost_usd) as avg_cost_per_cycle
FROM learning_cycles
WHERE status = 'completed'
GROUP BY month
ORDER BY month DESC;
```

### Performance Metrics

```sql
-- Pattern discovery rate over time
SELECT
    cycle_number,
    new_patterns_discovered,
    conversations_analyzed,
    ROUND((new_patterns_discovered::numeric / conversations_analyzed * 100), 2) as discovery_rate_pct
FROM learning_cycles
WHERE status = 'completed'
ORDER BY cycle_number DESC;

-- Prompt update frequency
SELECT
    COUNT(*) as total_cycles,
    SUM(CASE WHEN prompt_updated THEN 1 ELSE 0 END) as prompts_updated,
    ROUND((SUM(CASE WHEN prompt_updated THEN 1 ELSE 0 END)::numeric / COUNT(*) * 100), 2) as update_rate_pct
FROM learning_cycles
WHERE status = 'completed';
```

---

## Troubleshooting

### Common Issues

#### 1. "No conversations to process"

**Cause:** Not enough conversations in the lookback period.

**Solution:**
```bash
# Check conversation count
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c \
    "SELECT COUNT(*) FROM conversations WHERE created_at >= NOW() - INTERVAL '7 days' AND message_count >= 5;"

# If count is low, increase lookback days
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle \
    --lookback-days 30 \
    --top-n 50
```

#### 2. "Module not found" error

**Cause:** Python path issue or file not in container.

**Solution:**
```bash
# Rebuild backend container
docker compose build backend
docker compose up -d backend

# Verify file exists in container
docker exec carboncraft_backend ls -la /app/app/tasks/
```

#### 3. API rate limit errors

**Cause:** Claude API rate limits hit.

**Solution:**
```bash
# Wait 1 minute, then resume
sleep 60
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle \
    --resume <cycle_id>
```

#### 4. Out of memory

**Cause:** Processing too many conversations.

**Solution:**
```bash
# Reduce batch size
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle \
    --top-n 50
```

#### 5. Cycle stuck in "processing" status

**Cause:** Container restarted or process killed.

**Solution:**
```sql
-- Mark stuck cycle as failed
UPDATE learning_cycles
SET status = 'failed',
    cycle_summary = 'Process interrupted'
WHERE status = 'processing'
  AND started_at < NOW() - INTERVAL '2 hours';

-- Start new cycle
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle
```

### Debug Mode

Enable verbose logging:

```bash
# Set log level to DEBUG
docker exec -e LOG_LEVEL=DEBUG carboncraft_backend \
    python -m app.tasks.weekly_learning_cycle --dry-run
```

### Check Logs for Errors

```bash
# Find recent errors
grep ERROR /var/log/carboncraft/learning_cycle.log | tail -20

# Find warning messages
grep WARNING /var/log/carboncraft/learning_cycle.log | tail -20

# View full cycle execution
grep "LEARNING CYCLE" /var/log/carboncraft/learning_cycle.log | tail -50
```

---

## Advanced Usage

### Custom Scoring

Modify the scoring algorithm in the code:

```python
# In weekly_learning_cycle.py
# Adjust weights in select_top_conversations()

score = 0

# Give more weight to conversions
if conv.order_id:
    score += 200  # Increased from 100

# Reduce message count weight
message_bonus = min(conv.message_count, 10)  # Reduced from 20
score += message_bonus
```

### Integration with Dashboard

Trigger learning cycle from admin dashboard:

```typescript
// Add to dashboard
const runLearningCycle = async () => {
  const response = await fetch('/admin/learning/trigger', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ top_n: 100, dry_run: false }),
  });

  const { cycle_id } = await response.json();

  // Monitor progress
  const eventSource = new EventSource(`/admin/learning/progress/${cycle_id}`);
  eventSource.onmessage = (event) => {
    const { progress, message } = JSON.parse(event.data);
    updateProgressBar(progress);
  };
};
```

### Email Notifications

Configure email sending (future enhancement):

```bash
# Add to .env
ADMIN_EMAIL=admin@carboncraft.in
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
```

---

## Cost Optimization Tips

1. **Use batch API** - Already implemented, saves 50%
2. **Reduce top-n** - Analyze fewer conversations if budget is tight
3. **Increase cycle interval** - Run bi-weekly instead of weekly
4. **Skip prompt update** - Use `--dry-run` to analyze without updating

---

## Best Practices

### Do's ✅

- Run test cycles before production use
- Monitor costs via database queries
- Check logs regularly for errors
- Keep conversation data quality high
- Archive old learning cycles (keep last 20)

### Don'ts ❌

- Don't run multiple cycles simultaneously
- Don't modify database while cycle is running
- Don't delete active PromptVersion records
- Don't ignore failed cycles (investigate why)
- Don't run full cycles every day (expensive)

---

## Support

For issues or questions:

1. Check this guide first
2. Review logs: `/var/log/carboncraft/learning_cycle.log`
3. Check database: `SELECT * FROM learning_cycles WHERE status = 'failed'`
4. Contact: Harshal Nerpagar (founder@carboncraft.in)

---

**System Status Dashboard**

Monitor key metrics:
```sql
-- Quick health check
SELECT
    'Total Cycles' as metric,
    COUNT(*)::text as value
FROM learning_cycles
UNION ALL
SELECT
    'Failed Cycles',
    COUNT(*)::text
FROM learning_cycles
WHERE status = 'failed'
UNION ALL
SELECT
    'Total Cost (USD)',
    '$' || ROUND(SUM(total_cost_usd)::numeric, 2)::text
FROM learning_cycles
WHERE status = 'completed'
UNION ALL
SELECT
    'Total Patterns',
    COUNT(*)::text
FROM extracted_patterns
WHERE is_active = true
UNION ALL
SELECT
    'Current Prompt Version',
    version
FROM prompt_versions
WHERE is_active = true
LIMIT 1;
```

---

**Last Updated:** January 2026
**Version:** 1.0.0
