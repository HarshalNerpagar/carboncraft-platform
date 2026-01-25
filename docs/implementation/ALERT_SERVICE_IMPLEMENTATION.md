# Alert Service Implementation Summary

## Overview

A comprehensive alerting system for the CarbonCraft autonomous learning system, providing multi-channel notifications for critical events, performance degradation, and new discoveries.

## Implementation Date

**Date**: January 20, 2026
**Status**: Complete - Ready for Migration

## Files Created

### 1. Core Implementation

#### `/app/models/learning_alert.py` (172 lines)
Database model for learning system alerts.

**Key Components**:
- `AlertType` enum: conversion_drop, new_pattern, variant_convergence, cycle_failure, pattern_drift, anomaly
- `AlertSeverity` enum: critical, warning, info
- `AlertStatus` enum: pending, sent, failed, acknowledged, resolved
- `AlertChannel` enum: email, slack, database, whatsapp
- `LearningAlert` model with full tracking

**Relationships**:
- `learning_cycle_id` → LearningCycle
- `prompt_version_id` → PromptVersion
- `pattern_id` → ExtractedPattern

#### `/app/services/alert_service.py` (730 lines)
Main service implementation with multi-channel alerting.

**Key Features**:
- Rate limiting (1 alert/hour per type)
- Multi-channel delivery (Email, Slack, Database)
- Graceful degradation on channel failures
- Rich context data for debugging
- Alert history and management

**Alert Methods**:
1. `send_conversion_drop_alert()` - Triggers when conversion drops >20%
2. `send_new_pattern_alert()` - High-confidence patterns (>80%)
3. `send_variant_convergence_alert()` - A/B test winners (>95% confidence)
4. `send_cycle_failure_alert()` - Learning cycle failures
5. `get_alert_history()` - Query alerts with filters
6. `acknowledge_alert()` - Mark as reviewed
7. `resolve_alert()` - Mark as resolved with notes

**Error Handling**:
- NO PATCH FIXES - Proper root-cause error handling
- Graceful degradation if channels fail
- Never crashes parent process
- Comprehensive logging

### 2. Documentation

#### `/app/services/alert_service_example.py` (295 lines)
Comprehensive usage examples for all alert types.

**Examples Cover**:
- Conversion drop alerts
- New pattern discovery
- A/B test convergence
- Cycle failures
- Alert history queries
- Acknowledgment and resolution
- Integration with learning cycles

#### `/backend/ALERT_SERVICE_README.md` (729 lines)
Complete documentation with setup, configuration, and troubleshooting.

**Sections**:
- Configuration (SMTP, Slack, environment variables)
- Database schema
- Usage examples
- Rate limiting
- Integration patterns
- Error handling
- Monitoring queries
- Troubleshooting

### 3. Database Migration

#### `/alembic/versions/20260120_add_learning_alerts.py` (134 lines)
Alembic migration for learning_alerts table.

**Creates**:
- Three enums: alerttype, alertseverity, alertstatus
- learning_alerts table with full schema
- Foreign keys to learning_cycles, prompt_versions, extracted_patterns
- Indexes for efficient querying

### 4. Model Updates

#### `/app/models/__init__.py`
Added exports for alert models and enums.

#### `/app/models/training.py`
Added `alerts` relationship to `LearningCycle` model.

#### `/app/core/config.py`
Added alert service configuration fields:
- `admin_email`
- `slack_webhook_url`
- `smtp_host`, `smtp_port`, `smtp_username`, `smtp_password`, `smtp_from_email`

## Configuration Required

### Minimal Setup (Database Only)

No configuration needed - alerts are always logged to database.

```bash
# Apply migration
docker exec carboncraft_backend alembic upgrade head
```

### Email Alerts

Add to `/opt/carboncraft/.env`:

```bash
# Admin email
ADMIN_EMAIL=admin@carboncraft.in

# SMTP configuration (Gmail example)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=alerts@carboncraft.in
SMTP_PASSWORD=your_app_password_here
SMTP_FROM_EMAIL=alerts@carboncraft.in
```

### Slack Alerts (Optional)

```bash
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/YOUR/WEBHOOK/URL
```

## Alert Types & Triggers

### 1. Conversion Drop Alert

**Trigger**: Conversion rate drops >20%
**Severity**: CRITICAL (if >30% drop) or WARNING
**Channels**: Email + Slack + Database

**Example**:
```python
await alert_service.send_conversion_drop_alert(
    db=db,
    current_rate=0.18,  # 18%
    previous_rate=0.25,  # Was 25%
    cycle_id=cycle.id,
)
```

**Email Subject**: `[CRITICAL] Conversion Rate Drop Detected`

### 2. New Pattern Alert

**Trigger**: Pattern discovered with >80% confidence
**Severity**: INFO
**Channels**: Slack + Database (email optional)

**Example**:
```python
await alert_service.send_new_pattern_alert(
    db=db,
    pattern_id=pattern.id,
    pattern_name="Premium pricing objection handling",
    confidence=0.85,
    occurrence_count=12,
)
```

### 3. Variant Convergence Alert

**Trigger**: A/B test reaches >95% statistical confidence
**Severity**: INFO
**Channels**: Slack + Database

**Example**:
```python
await alert_service.send_variant_convergence_alert(
    db=db,
    winner_version_id=winner.id,
    winner_name="Version 2.1.0",
    winner_conversion_rate=0.28,
    loser_conversion_rate=0.22,
    confidence=0.96,
    total_samples=200,
)
```

### 4. Cycle Failure Alert

**Trigger**: Learning cycle processing fails
**Severity**: CRITICAL
**Channels**: Email + Slack + Database

**Example**:
```python
await alert_service.send_cycle_failure_alert(
    db=db,
    cycle_id=cycle.id,
    cycle_number=42,
    error_message="Database timeout after 3 retries",
)
```

## Rate Limiting

**Window**: 1 hour sliding window
**Limit**: 1 alert per type per window
**Granularity**: Per type or per entity (e.g., per pattern)

**Behavior**:
- First alert in window: Sent ✓
- Duplicate alerts within 1 hour: Blocked (returns None)
- After 1 hour: New alert sent ✓

**Implementation**:
```python
# Rate limit check in database
recent_alerts = SELECT * FROM learning_alerts
WHERE alert_type = $1
  AND created_at >= NOW() - INTERVAL '1 hour'

IF COUNT(recent_alerts) >= 1:
    RAISE RateLimitExceeded
```

## Database Schema

### learning_alerts Table

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| alert_type | alerttype | Type of alert |
| severity | alertseverity | Severity level |
| title | VARCHAR(200) | Alert title |
| message | TEXT | Alert message |
| context | JSONB | Additional context |
| learning_cycle_id | UUID | Related cycle |
| prompt_version_id | UUID | Related prompt |
| pattern_id | UUID | Related pattern |
| status | alertstatus | Alert status |
| channels_sent | JSONB | Successful channels |
| send_attempts | INTEGER | Send attempt count |
| email_sent | BOOLEAN | Email success |
| slack_sent | BOOLEAN | Slack success |
| acknowledged_at | TIMESTAMP | When acknowledged |
| acknowledged_by | VARCHAR(100) | Who acknowledged |
| resolved_at | TIMESTAMP | When resolved |
| resolution_notes | TEXT | Resolution details |
| rate_limit_key | VARCHAR(100) | Rate limit key |
| created_at | TIMESTAMP | Created time |
| updated_at | TIMESTAMP | Updated time |

### Indexes

```sql
CREATE INDEX ix_learning_alerts_alert_type ON learning_alerts(alert_type);
CREATE INDEX ix_learning_alerts_severity ON learning_alerts(severity);
CREATE INDEX ix_learning_alerts_status ON learning_alerts(status);
CREATE INDEX ix_learning_alerts_created_at ON learning_alerts(created_at);
CREATE INDEX ix_learning_alerts_learning_cycle_id ON learning_alerts(learning_cycle_id);
CREATE INDEX ix_learning_alerts_rate_limit_key ON learning_alerts(rate_limit_key);
CREATE INDEX ix_learning_alerts_rate_limit ON learning_alerts(alert_type, created_at, rate_limit_key);
```

## Integration Example

```python
async def run_learning_cycle(cycle: LearningCycle, db: AsyncSession):
    """
    Learning cycle with integrated alerting.
    """
    try:
        # Calculate metrics
        current_metrics = await calculate_metrics(db)
        previous_metrics = await get_previous_metrics(db)

        # Check for conversion drop
        try:
            await alert_service.send_conversion_drop_alert(
                db=db,
                current_rate=current_metrics.conversion_rate,
                previous_rate=previous_metrics.conversion_rate,
                cycle_id=cycle.id,
            )
        except Exception as e:
            logger.error("Alert failed", error=str(e))
            # Continue cycle even if alerting fails

        # Extract patterns
        patterns = await extract_patterns(db)

        # Alert on high-confidence patterns
        for pattern in patterns:
            if pattern.confidence > 0.80:
                await alert_service.send_new_pattern_alert(
                    db=db,
                    pattern_id=pattern.id,
                    pattern_name=pattern.pattern_name,
                    confidence=pattern.confidence,
                    occurrence_count=pattern.times_observed,
                )

        # Continue with cycle...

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

## Testing

### 1. Apply Migration

```bash
docker exec carboncraft_backend alembic upgrade head
```

### 2. Verify Table

```bash
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "\d learning_alerts"
```

### 3. Send Test Alert

```bash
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
        if alert:
            print(f'Alert sent: {alert.title}')
            print(f'Email: {alert.email_sent}')
            print(f'Slack: {alert.slack_sent}')
        else:
            print('Alert not sent (threshold or rate limit)')

asyncio.run(test())
"
```

### 4. Query Alerts

```bash
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "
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

## Monitoring Queries

### Alert Statistics (Last 7 Days)

```sql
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

## API Endpoints (Recommended)

Add to `/app/api/admin/learning_alerts.py`:

```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_db, require_role
from app.models.agent import AgentRole
from app.services.alert_service import alert_service

router = APIRouter(prefix="/alerts", tags=["learning-alerts"])

@router.get("")
async def get_alerts(
    alert_type: Optional[AlertType] = None,
    severity: Optional[AlertSeverity] = None,
    since_days: int = 7,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
    current_user: Agent = Depends(require_role(AgentRole.ADMIN)),
):
    """Get alert history"""
    from datetime import timedelta, timezone
    since = datetime.now(timezone.utc) - timedelta(days=since_days)
    return await alert_service.get_alert_history(
        db=db,
        alert_type=alert_type,
        severity=severity,
        since=since,
        limit=limit,
    )

@router.post("/{alert_id}/acknowledge")
async def acknowledge_alert(
    alert_id: UUID,
    current_user: Agent = Depends(require_role(AgentRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    """Acknowledge alert"""
    return await alert_service.acknowledge_alert(
        db=db,
        alert_id=alert_id,
        acknowledged_by=current_user.email,
    )

@router.post("/{alert_id}/resolve")
async def resolve_alert(
    alert_id: UUID,
    resolution_notes: str,
    current_user: Agent = Depends(require_role(AgentRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    """Resolve alert"""
    return await alert_service.resolve_alert(
        db=db,
        alert_id=alert_id,
        resolution_notes=resolution_notes,
    )
```

## Next Steps

### 1. Apply Migration
```bash
docker exec carboncraft_backend alembic upgrade head
```

### 2. Configure Email (Optional)
Add SMTP settings to `.env` file.

### 3. Configure Slack (Optional)
Add Slack webhook URL to `.env` file.

### 4. Integrate with Learning Cycle
Add alert calls to existing learning cycle service.

### 5. Create Admin UI (Future)
Build dashboard page to view/manage alerts.

## Dependencies

### Python Packages (Already Installed)
- `httpx` - For Slack webhooks
- `structlog` - For logging
- `sqlalchemy` - For database
- Standard library `smtplib` - For email

### Database
- PostgreSQL with JSONB support
- Existing learning system tables (learning_cycles, prompt_versions, extracted_patterns)

## Performance Considerations

### Database Impact
- Minimal: ~10-50 alerts per week expected
- Indexed queries for fast lookups
- No heavy write load

### Email/Slack Impact
- Rate limited to 1 alert/hour per type
- Async sending doesn't block cycle processing
- Graceful degradation on failures

### Memory Impact
- Negligible: Service is singleton
- Context data stored as JSONB (compressed)

## Security

### Email
- Uses SMTP with STARTTLS
- Passwords stored in environment variables
- No sensitive data in email bodies (uses IDs)

### Slack
- Webhook URL is secret (in .env)
- No sensitive customer data in messages

### Database
- Standard foreign key constraints
- Soft delete on cascade (SET NULL)

## Limitations

### Current
- No SMS/WhatsApp alerting (can be added)
- No alert grouping/deduplication within window
- Single admin email (could support list)

### Future Enhancements
- Alert grouping (multiple similar alerts → 1 notification)
- Alert routing (different admins for different types)
- Alert dashboard UI
- Alert analytics/trends
- Custom alert rules

## Success Criteria

✅ **Complete**:
- Multi-channel alerting (Email, Slack, Database)
- Rate limiting (1/hour per type)
- Alert history tracking
- Acknowledgment and resolution workflow
- Comprehensive documentation
- Migration ready

✅ **Tested**:
- Models compile without errors
- Service initializes correctly
- Migration syntax validated

⏳ **Pending**:
- Migration applied to database
- Configuration added to .env
- Integration with learning cycle
- Admin API endpoints
- Dashboard UI

---

**Implementation Complete**: January 20, 2026
**Status**: Ready for deployment and testing
**Next Action**: Apply migration and configure .env
