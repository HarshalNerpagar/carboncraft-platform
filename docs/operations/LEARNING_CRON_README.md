# CarbonCraft Learning System - Automated Cron Jobs

## Overview

This directory contains scripts to automate the AI learning system's scheduled tasks using cron. The learning system continuously improves CarbonCraft's AI responses through:

1. **Weekly Teacher AI Analysis** - Analyzes conversation data and updates prompts
2. **Daily Variant Performance** - Monitors A/B test performance and selects winners
3. **Daily Alert Checks** - Detects anomalies and sends notifications

## Files

| File | Purpose |
|------|---------|
| `setup_learning_cron.sh` | Installs and configures all cron jobs |
| `test_learning_cron_jobs.sh` | Tests all components before automation |
| `notify_learning_error.sh` | Sends error notifications (auto-generated) |
| `LEARNING_CRON_README.md` | This documentation |

## Quick Start

### 1. Test the System

Before installing cron jobs, verify all components work:

```bash
cd /opt/carboncraft
./scripts/test_learning_cron_jobs.sh
```

This will check:
- Docker container status
- Python dependencies
- Database tables
- Learning modules
- Log file permissions

### 2. Install Cron Jobs

Run the setup script as root:

```bash
sudo ./scripts/setup_learning_cron.sh
```

This installs three cron jobs:

| Task | Schedule | Description |
|------|----------|-------------|
| Weekly Learning Cycle | Sunday 2:00 AM IST | Teacher AI analyzes week's conversations, updates prompts |
| Variant Performance Check | Daily 1:00 AM IST | Checks A/B test results, selects winning variants |
| Alert Check | Daily 3:00 AM IST | Scans for conversion drops, anomalies, sends alerts |

### 3. Verify Installation

Check that cron jobs are installed:

```bash
crontab -l | grep -E "learning_cycle|variant_performance|alert_check"
```

Expected output:
```
0 2 * * 0 cd /opt/carboncraft && docker exec carboncraft_backend python -m app.tasks.weekly_learning_cycle >> /var/log/carboncraft/learning.log 2>&1 ...
0 1 * * * cd /opt/carboncraft && docker exec carboncraft_backend python -c 'import asyncio; from app.core.database ...' >> /var/log/carboncraft/learning.log 2>&1 ...
0 3 * * * cd /opt/carboncraft && docker exec carboncraft_backend python -c 'import asyncio; from app.core.database ...' >> /var/log/carboncraft/learning.log 2>&1 ...
```

## Monitoring

### View Logs

All learning tasks log to `/var/log/carboncraft/learning.log`:

```bash
# Real-time monitoring
tail -f /var/log/carboncraft/learning.log

# Last 50 lines
tail -50 /var/log/carboncraft/learning.log

# Search for errors
grep -i error /var/log/carboncraft/learning.log

# View today's activity
grep "$(date +%Y-%m-%d)" /var/log/carboncraft/learning.log
```

### Check Database Results

#### Learning Cycles
```bash
docker exec carboncraft_backend psql -U carboncraft -d carboncraft_db -c "
  SELECT
    cycle_number,
    status,
    conversations_analyzed,
    new_patterns_discovered,
    prompt_updated,
    total_cost_usd,
    created_at
  FROM learning_cycles
  ORDER BY cycle_number DESC
  LIMIT 5;
"
```

#### Variant Performance
```bash
docker exec carboncraft_backend psql -U carboncraft -d carboncraft_db -c "
  SELECT
    variant_id,
    wins,
    trials,
    win_rate,
    confidence_level
  FROM prompt_variant_stats
  ORDER BY variant_id;
"
```

#### Alerts
```bash
docker exec carboncraft_backend psql -U carboncraft -d carboncraft_db -c "
  SELECT
    alert_type,
    severity,
    status,
    message,
    created_at
  FROM learning_alerts
  ORDER BY created_at DESC
  LIMIT 10;
"
```

### Check Cron Service

Ensure cron daemon is running:

```bash
# Check status
systemctl status cron

# Start if not running
sudo systemctl start cron

# Enable on boot
sudo systemctl enable cron
```

## Manual Testing

### Test Weekly Learning Cycle

Run the learning cycle manually (safe to test anytime):

```bash
# Full execution
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle

# Dry-run mode (if supported)
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle --dry-run
```

### Test Variant Performance Check

```bash
docker exec -it carboncraft_backend python -c "
import asyncio
from app.core.database import async_session_maker
from app.services.variant_selector import VariantSelector

async def check():
    async with async_session_maker() as session:
        selector = VariantSelector(session)
        result = await selector.check_variant_performance()
        print(f'Performance check complete: {result}')

asyncio.run(check())
"
```

### Test Alert Check

```bash
docker exec -it carboncraft_backend python -c "
import asyncio
from app.core.database import async_session_maker
from app.services.alert_service import AlertService

async def check():
    async with async_session_maker() as session:
        alert = AlertService(session)
        alerts = await alert.check_all_conditions()
        print(f'Alert check complete: {len(alerts)} alerts triggered')

asyncio.run(check())
"
```

## Configuration

### Email Notifications

To receive email notifications on failures:

1. Set environment variable before running setup:
   ```bash
   export NOTIFICATION_EMAIL='your-email@example.com'
   sudo -E ./scripts/setup_learning_cron.sh
   ```

2. Ensure `mail` command is installed:
   ```bash
   sudo apt install mailutils
   ```

3. Configure SMTP settings in `/etc/mail.rc` or use system mail

### Slack Notifications

To send alerts to Slack:

1. Create a Slack webhook: https://api.slack.com/messaging/webhooks

2. Edit `/opt/carboncraft/scripts/notify_learning_error.sh`:
   ```bash
   # Uncomment and add your webhook URL
   SLACK_WEBHOOK="https://hooks.slack.com/services/YOUR/WEBHOOK/URL"
   ```

3. Test it:
   ```bash
   /opt/carboncraft/scripts/notify_learning_error.sh "Test" "Testing Slack notification"
   ```

### Change Schedule

Edit cron jobs directly:

```bash
crontab -e
```

Cron format: `minute hour day month weekday`

Examples:
- `0 2 * * 0` - Sunday 2:00 AM (current weekly learning)
- `0 1 * * *` - Daily 1:00 AM (current variant check)
- `0 3 * * *` - Daily 3:00 AM (current alert check)
- `0 */6 * * *` - Every 6 hours
- `30 2 * * 1-5` - Monday-Friday 2:30 AM

### Log Rotation

Logs are automatically rotated by logrotate (`/etc/logrotate.d/carboncraft-learning`):

- **Frequency**: Daily
- **Retention**: 30 days
- **Compression**: Yes (gzip)
- **Max size**: Unlimited (rotated daily regardless of size)

View logrotate config:
```bash
cat /etc/logrotate.d/carboncraft-learning
```

Test logrotate:
```bash
sudo logrotate -f /etc/logrotate.d/carboncraft-learning
```

## Troubleshooting

### Cron Jobs Not Running

1. **Check cron service**:
   ```bash
   systemctl status cron
   sudo systemctl start cron
   ```

2. **Verify cron jobs are installed**:
   ```bash
   crontab -l | grep learning
   ```

3. **Check cron logs** (system-wide):
   ```bash
   grep CRON /var/log/syslog | tail -20
   ```

4. **Ensure executable permissions**:
   ```bash
   chmod +x /opt/carboncraft/scripts/*.sh
   ```

### Backend Container Not Found

If cron can't find the backend container:

1. **Verify container name**:
   ```bash
   docker ps --format '{{.Names}}' | grep backend
   ```

2. **Check if container is running**:
   ```bash
   docker ps | grep carboncraft_backend
   ```

3. **Start backend if stopped**:
   ```bash
   cd /opt/carboncraft
   docker compose up -d backend
   ```

### Tasks Failing with Import Errors

If Python modules can't be imported:

1. **Check if backend is up-to-date**:
   ```bash
   cd /opt/carboncraft
   git pull
   docker compose build backend
   docker compose up -d backend
   ```

2. **Verify migrations are applied**:
   ```bash
   docker exec carboncraft_backend alembic current
   docker exec carboncraft_backend alembic upgrade head
   ```

3. **Check required tables exist**:
   ```bash
   docker exec carboncraft_backend psql -U carboncraft -d carboncraft_db -c "\dt learning_*"
   ```

### High API Costs

If learning cycles are expensive:

1. **Check cycle frequency** - Reduce from weekly to bi-weekly:
   ```bash
   crontab -e
   # Change: 0 2 * * 0
   # To:     0 2 * * 0/2  (every 2 weeks)
   ```

2. **Limit analysis scope** - Modify in database:
   ```sql
   UPDATE system_settings
   SET value = '100'
   WHERE key = 'max_conversations_per_cycle';
   ```

3. **View cost history**:
   ```bash
   docker exec carboncraft_backend psql -U carboncraft -d carboncraft_db -c "
     SELECT
       cycle_number,
       conversations_analyzed,
       total_cost_usd,
       created_at
     FROM learning_cycles
     ORDER BY cycle_number DESC
     LIMIT 10;
   "
   ```

### Logs Growing Too Large

If `/var/log/carboncraft/learning.log` is too large:

1. **Check current size**:
   ```bash
   du -h /var/log/carboncraft/learning.log
   ```

2. **Manually rotate now**:
   ```bash
   sudo logrotate -f /etc/logrotate.d/carboncraft-learning
   ```

3. **Reduce retention period** (edit `/etc/logrotate.d/carboncraft-learning`):
   ```
   /var/log/carboncraft/learning.log {
       daily
       rotate 7  # Changed from 30 to 7 days
       ...
   }
   ```

## Uninstalling

To remove all cron jobs:

```bash
# Edit crontab and delete the CarbonCraft learning lines
crontab -e

# Or remove all at once
crontab -l | grep -v "weekly_learning_cycle\|variant_performance\|alert_check" | crontab -
```

To remove logs:

```bash
sudo rm -rf /var/log/carboncraft/learning.log*
sudo rm /etc/logrotate.d/carboncraft-learning
```

To remove notification script:

```bash
rm /opt/carboncraft/scripts/notify_learning_error.sh
```

## Best Practices

### 1. Monitor First Week Closely

After installation, monitor logs daily for the first week:
```bash
tail -f /var/log/carboncraft/learning.log
```

Check for:
- Successful execution
- Reasonable API costs
- No repeated errors

### 2. Set Up Alerts

Configure email or Slack notifications so you're alerted to failures:
```bash
export NOTIFICATION_EMAIL='alerts@yourcompany.com'
sudo -E ./scripts/setup_learning_cron.sh
```

### 3. Regular Database Checks

Weekly, verify the learning system is working:
```bash
# Check recent cycles
docker exec carboncraft_backend psql -U carboncraft -d carboncraft_db -c "
  SELECT * FROM learning_cycles ORDER BY created_at DESC LIMIT 3;
"

# Check for alerts
docker exec carboncraft_backend psql -U carboncraft -d carboncraft_db -c "
  SELECT * FROM learning_alerts WHERE status = 'active' ORDER BY created_at DESC;
"
```

### 4. Backup Before Major Changes

Before updating the learning system:
```bash
# Backup database
/opt/carboncraft/scripts/backup.sh manual

# Test in dry-run mode
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle --dry-run
```

### 5. Review Costs Monthly

Track AI API usage costs:
```bash
docker exec carboncraft_backend psql -U carboncraft -d carboncraft_db -c "
  SELECT
    DATE_TRUNC('month', created_at) as month,
    COUNT(*) as cycles,
    SUM(total_cost_usd) as total_cost
  FROM learning_cycles
  GROUP BY month
  ORDER BY month DESC;
"
```

## Support

For issues with the learning cron system:

1. **Check logs**: `/var/log/carboncraft/learning.log`
2. **Run test script**: `./scripts/test_learning_cron_jobs.sh`
3. **Verify cron status**: `systemctl status cron`
4. **Check backend logs**: `docker logs carboncraft_backend --tail 100`

## Related Documentation

- `/opt/carboncraft/backend/app/tasks/README.md` - Learning cycle details
- `/opt/carboncraft/backend/app/services/THOMPSON_SAMPLING_GUIDE.md` - Variant selection
- `/opt/carboncraft/VPS_Infra_Audit.md` - Infrastructure overview
- `/opt/carboncraft/CLAUDE.md` - Full project documentation

---

**Last Updated**: January 2026
**Maintainer**: CarbonCraft DevOps Team
