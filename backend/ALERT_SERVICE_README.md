# Alert Service - Learning System Anomaly Detection

The Alert Service provides comprehensive alerting for the autonomous learning system, notifying administrators of critical events, performance degradation, and new discoveries.

## Features

### Alert Types

1. **Conversion Drop** - Alerts when conversion rate drops >20%
2. **New Pattern** - High-confidence patterns discovered (>80%)
3. **Variant Convergence** - A/B test winner found (>95% confidence)
4. **Cycle Failure** - Learning cycle processing failures
5. **Pattern Drift** - Existing patterns losing effectiveness
6. **Anomaly** - Unusual system behavior detected

### Alert Channels

- **Email** - SMTP-based email alerts to admin
- **Slack** - Webhook-based team notifications
- **Database** - All alerts logged to `learning_alerts` table

### Core Capabilities

- **Rate Limiting**: Maximum 1 alert per type per hour
- **Alert History**: Full searchable history with filters
- **Acknowledgment**: Track when alerts are reviewed
- **Resolution**: Record how issues were resolved
- **Context Data**: Rich JSON context for debugging

## Configuration

### Environment Variables

Add to `/opt/carboncraft/.env`:

```bash
# Admin email for critical alerts (REQUIRED)
ADMIN_EMAIL=admin@carboncraft.in

# Slack webhook for team notifications (OPTIONAL)
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/YOUR/WEBHOOK/URL

# SMTP configuration for email alerts (OPTIONAL)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=alerts@carboncraft.in
SMTP_PASSWORD=your_app_password_here
SMTP_FROM_EMAIL=alerts@carboncraft.in

# Alert thresholds (OPTIONAL - defaults shown)
ALERT_CONVERSION_DROP_THRESHOLD=0.20  # 20% drop triggers alert
ALERT_PATTERN_CONFIDENCE_THRESHOLD=0.80  # 80% confidence required
ALERT_VARIANT_SIGNIFICANCE_THRESHOLD=0.95  # 95% confidence for winner
```

### SMTP Setup (Gmail Example)

1. Enable 2-factor authentication on your Gmail account
2. Generate an App Password:
   - Go to Google Account > Security > 2-Step Verification > App passwords
   - Create new app password for "Mail"
   - Use generated password for `SMTP_PASSWORD`

3. Configuration:
```bash
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=generated_app_password
SMTP_FROM_EMAIL=your-email@gmail.com
```

### Slack Setup (Optional)

1. Create Slack webhook:
   - Go to https://api.slack.com/apps
   - Create New App > From scratch
   - Add "Incoming Webhooks" feature
   - Activate webhooks and create webhook URL
   - Copy webhook URL to `SLACK_WEBHOOK_URL`

2. Configuration:
```bash
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/T00000000/B00000000/XXXXXXXXXXXXXXXXXXXX
```

## Database Schema

### learning_alerts Table

```sql
CREATE TABLE learning_alerts (
    id UUID PRIMARY KEY,
    alert_type alerttype NOT NULL,  -- Enum: conversion_drop, new_pattern, etc.
    severity alertseverity NOT NULL,  -- Enum: critical, warning, info
    title VARCHAR(200) NOT NULL,
    message TEXT NOT NULL,
    context JSONB,

    -- Related entities
    learning_cycle_id UUID REFERENCES learning_cycles(id),
    prompt_version_id UUID REFERENCES prompt_versions(id),
    pattern_id UUID REFERENCES extracted_patterns(id),

    -- Delivery tracking
    status alertstatus NOT NULL DEFAULT 'pending',
    channels_sent JSONB,
    send_attempts INTEGER DEFAULT 0,
    last_send_attempt TIMESTAMP WITH TIME ZONE,
    sent_at TIMESTAMP WITH TIME ZONE,

    -- Channel-specific status
    email_sent BOOLEAN DEFAULT false,
    email_error TEXT,
    slack_sent BOOLEAN DEFAULT false,
    slack_error TEXT,

    -- Management
    acknowledged_at TIMESTAMP WITH TIME ZONE,
    acknowledged_by VARCHAR(100),
    resolved_at TIMESTAMP WITH TIME ZONE,
    resolution_notes TEXT,

    -- Rate limiting
    rate_limit_key VARCHAR(100),

    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

### Indexes

- `ix_learning_alerts_alert_type` - Filter by alert type
- `ix_learning_alerts_severity` - Filter by severity
- `ix_learning_alerts_status` - Filter by status
- `ix_learning_alerts_created_at` - Sort by time
- `ix_learning_alerts_rate_limit` - Composite for rate limiting

## Usage Examples

### 1. Conversion Rate Drop Alert

```python
from app.services.alert_service import alert_service

# After calculating weekly metrics
current_rate = 0.18  # 18% conversion
previous_rate = 0.25  # Was 25% last week

alert = await alert_service.send_conversion_drop_alert(
    db=db,
    current_rate=current_rate,
    previous_rate=previous_rate,
    cycle_id=learning_cycle.id,
    context={
        "period": "last_7_days",
        "total_conversations": 150,
        "conversions": 27,
        "drop_percentage": 0.28,  # 28% drop
    }
)
```

**Email sent:**
```
Subject: [CRITICAL] Conversion Rate Drop Detected

⚠️ Conversion rate has dropped by 28.0%!

Previous rate: 25.0%
Current rate: 18.0%

This exceeds the alert threshold of 20%. Please review recent
changes to prompts or patterns.

Context:
{
  "period": "last_7_days",
  "total_conversations": 150,
  "conversions": 27,
  "drop_percentage": 0.28
}

Timestamp: 2026-01-20 14:30:00 UTC
```

### 2. New Pattern Discovery Alert

```python
# After pattern extraction finds high-confidence pattern
alert = await alert_service.send_new_pattern_alert(
    db=db,
    pattern_id=pattern.id,
    pattern_name="Premium pricing objection handling",
    confidence=0.85,
    occurrence_count=12,
    context={
        "pattern_type": "objection_handling",
        "trigger": "customer mentions price is high",
        "response": "emphasize premium quality and lifetime value",
        "success_rate": 0.75,
    }
)
```

### 3. A/B Test Winner Alert

```python
# After statistical significance reached
alert = await alert_service.send_variant_convergence_alert(
    db=db,
    winner_version_id=winner_version.id,
    winner_name="Version 2.1.0 - Empathy-first",
    winner_conversion_rate=0.28,
    loser_conversion_rate=0.22,
    confidence=0.96,
    total_samples=200,
    context={
        "test_duration_days": 7,
        "improvement_pct": 0.27,  # 27% improvement
    }
)
```

### 4. Learning Cycle Failure Alert

```python
# In exception handler
try:
    await process_learning_cycle(cycle)
except Exception as e:
    alert = await alert_service.send_cycle_failure_alert(
        db=db,
        cycle_id=cycle.id,
        cycle_number=cycle.cycle_number,
        error_message=str(e),
        context={
            "error_type": type(e).__name__,
            "retry_count": 3,
        }
    )
    raise
```

### 5. Query Alert History

```python
from datetime import datetime, timedelta, timezone
from app.models.learning_alert import AlertType, AlertSeverity

# Get critical alerts from last 7 days
since = datetime.now(timezone.utc) - timedelta(days=7)
alerts = await alert_service.get_alert_history(
    db=db,
    severity=AlertSeverity.CRITICAL,
    since=since,
    limit=50,
)

# Get all conversion drop alerts
conversion_alerts = await alert_service.get_alert_history(
    db=db,
    alert_type=AlertType.CONVERSION_DROP,
    limit=20,
)
```

### 6. Acknowledge Alert

```python
# When admin reviews alert
alert = await alert_service.acknowledge_alert(
    db=db,
    alert_id=alert_id,
    acknowledged_by="admin@carboncraft.in",
)
```

### 7. Resolve Alert

```python
# When issue is fixed
alert = await alert_service.resolve_alert(
    db=db,
    alert_id=alert_id,
    resolution_notes=(
        "Conversion rate drop was due to WhatsApp API issues. "
        "API is now stable and rate has recovered to 24%."
    ),
)
```

## Rate Limiting

### How It Works

- **Window**: 1 hour sliding window
- **Limit**: 1 alert per type per window
- **Granularity**: Can be per-type or per-specific-entity

Example:
```python
# First conversion drop alert - SENT
await send_conversion_drop_alert(...)  # ✓ Sent

# Second alert 30 minutes later - BLOCKED
await send_conversion_drop_alert(...)  # ✗ Rate limited

# After 1 hour - SENT
await send_conversion_drop_alert(...)  # ✓ Sent
```

### Per-Entity Rate Limiting

Some alerts use entity-specific rate limiting:

```python
# Pattern alerts are rate limited per pattern ID
await send_new_pattern_alert(
    pattern_id=pattern_1,  # ✓ Sent
    ...
)

await send_new_pattern_alert(
    pattern_id=pattern_1,  # ✗ Rate limited (same pattern)
    ...
)

await send_new_pattern_alert(
    pattern_id=pattern_2,  # ✓ Sent (different pattern)
    ...
)
```

## Alert Severity Levels

### CRITICAL
- **Color**: Red
- **Examples**: Conversion drop >20%, cycle failures
- **Action**: Immediate investigation required
- **Notification**: Email + Slack + Database

### WARNING
- **Color**: Orange
- **Examples**: Conversion drop 10-20%, minor anomalies
- **Action**: Review within 24 hours
- **Notification**: Email + Slack + Database

### INFO
- **Color**: Blue
- **Examples**: New pattern discoveries, variant wins
- **Action**: Review when convenient
- **Notification**: Slack + Database (email optional)

## Integration with Learning Cycle

### Typical Flow

```python
async def run_learning_cycle(cycle: LearningCycle, db: AsyncSession):
    """
    Example integration of alerts in learning cycle.
    """
    try:
        # 1. Calculate current metrics
        metrics = await calculate_current_metrics(db)
        previous_metrics = await get_previous_metrics(db)

        # 2. Check for conversion drop
        try:
            await alert_service.send_conversion_drop_alert(
                db=db,
                current_rate=metrics.conversion_rate,
                previous_rate=previous_metrics.conversion_rate,
                cycle_id=cycle.id,
            )
        except Exception as e:
            logger.error("Alert failed", error=str(e))
            # Continue cycle even if alerting fails

        # 3. Extract patterns
        patterns = await extract_patterns(db)

        # 4. Alert on high-confidence patterns
        for pattern in patterns:
            if pattern.confidence > 0.80:
                try:
                    await alert_service.send_new_pattern_alert(
                        db=db,
                        pattern_id=pattern.id,
                        pattern_name=pattern.pattern_name,
                        confidence=pattern.confidence,
                        occurrence_count=pattern.times_observed,
                    )
                except Exception as e:
                    logger.error("Pattern alert failed", error=str(e))

        # 5. Continue cycle...

    except Exception as e:
        # Send cycle failure alert
        await alert_service.send_cycle_failure_alert(
            db=db,
            cycle_id=cycle.id,
            cycle_number=cycle.cycle_number,
            error_message=str(e),
        )
        raise
```

## Error Handling

### Graceful Degradation

The alert service is designed to fail gracefully:

1. **SMTP not configured**: Skips email, continues with Slack/DB
2. **Slack webhook fails**: Continues with email/DB
3. **Rate limit exceeded**: Returns None, doesn't raise exception
4. **Database failure**: Logs error, doesn't crash cycle

### Example

```python
# Alert service never crashes your application
alert = await send_conversion_drop_alert(...)
# Returns:
# - Alert object if sent successfully
# - None if rate limited or threshold not met
# - None if all channels fail (logs error)

# Safe to use without try/except
if alert:
    logger.info("Alert sent", alert_id=str(alert.id))
else:
    logger.debug("Alert not sent (rate limited or threshold)")
```

## Testing

### Manual Test

```bash
# Create test alert
docker exec -it carboncraft_backend python -c "
import asyncio
from app.core.database import get_db_session
from app.services.alert_service import alert_service

async def test():
    async with get_db_session() as db:
        alert = await alert_service.send_conversion_drop_alert(
            db=db,
            current_rate=0.15,
            previous_rate=0.25,
            context={'test': True}
        )
        print(f'Alert sent: {alert.title if alert else None}')

asyncio.run(test())
"
```

### Check Email Delivery

```bash
# View recent alerts
docker exec -it carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "
    SELECT
        alert_type,
        severity,
        title,
        email_sent,
        slack_sent,
        status,
        created_at
    FROM learning_alerts
    ORDER BY created_at DESC
    LIMIT 10;
"
```

## Monitoring

### Alert Statistics

```sql
-- Alert counts by type and status
SELECT
    alert_type,
    status,
    COUNT(*) as count,
    COUNT(*) FILTER (WHERE email_sent = true) as email_count,
    COUNT(*) FILTER (WHERE slack_sent = true) as slack_count
FROM learning_alerts
WHERE created_at >= NOW() - INTERVAL '7 days'
GROUP BY alert_type, status
ORDER BY count DESC;
```

### Failed Alerts

```sql
-- Alerts that failed to send
SELECT
    id,
    alert_type,
    title,
    send_attempts,
    email_error,
    slack_error,
    created_at
FROM learning_alerts
WHERE status = 'failed'
ORDER BY created_at DESC
LIMIT 20;
```

### Unacknowledged Critical Alerts

```sql
-- Critical alerts needing attention
SELECT
    id,
    alert_type,
    title,
    created_at,
    AGE(NOW(), created_at) as age
FROM learning_alerts
WHERE
    severity = 'critical'
    AND status NOT IN ('acknowledged', 'resolved')
ORDER BY created_at DESC;
```

## API Endpoints (Future)

Recommended endpoints to add to `/app/api/admin/learning_alerts.py`:

```python
@router.get("/alerts")
async def get_alerts(
    alert_type: Optional[AlertType] = None,
    severity: Optional[AlertSeverity] = None,
    status: Optional[AlertStatus] = None,
    since_days: int = 7,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    """Get alert history with filters"""
    ...

@router.post("/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(
    alert_id: UUID,
    current_user: Agent = Depends(require_role(AgentRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    """Acknowledge alert"""
    ...

@router.post("/alerts/{alert_id}/resolve")
async def resolve_alert(
    alert_id: UUID,
    resolution_notes: str,
    current_user: Agent = Depends(require_role(AgentRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    """Resolve alert"""
    ...
```

## Files

- `/opt/carboncraft/backend/app/models/learning_alert.py` - Alert database model
- `/opt/carboncraft/backend/app/services/alert_service.py` - Main service implementation
- `/opt/carboncraft/backend/app/services/alert_service_example.py` - Usage examples
- `/opt/carboncraft/backend/alembic/versions/20260120_add_learning_alerts.py` - Migration

## Migration

```bash
# Apply migration
docker exec carboncraft_backend alembic upgrade head

# Verify table created
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "\d learning_alerts"
```

## Troubleshooting

### Emails Not Sending

1. Check SMTP configuration:
```bash
docker exec carboncraft_backend python -c "
from app.core.config import settings
print('SMTP Host:', getattr(settings, 'smtp_host', 'NOT SET'))
print('SMTP From:', getattr(settings, 'smtp_from_email', 'NOT SET'))
"
```

2. Test SMTP connection:
```python
import smtplib
server = smtplib.SMTP('smtp.gmail.com', 587)
server.starttls()
server.login('your-email', 'your-app-password')
server.quit()
```

### Slack Not Working

1. Verify webhook URL in .env
2. Test webhook manually:
```bash
curl -X POST -H 'Content-type: application/json' \
  --data '{"text":"Test alert from CarbonCraft"}' \
  YOUR_WEBHOOK_URL
```

### Rate Limiting Issues

```sql
-- Check recent alerts by type
SELECT
    alert_type,
    COUNT(*) as count,
    MAX(created_at) as last_alert,
    AGE(NOW(), MAX(created_at)) as time_since_last
FROM learning_alerts
WHERE created_at >= NOW() - INTERVAL '2 hours'
GROUP BY alert_type;
```

---

**Last Updated**: 2026-01-20
**Version**: 1.0.0
