"""
CarbonCraft AI System - Alert Service Usage Examples

This file demonstrates how to use the alert service in different scenarios.

IMPORTANT: This is an example file, not meant to be run directly.
See alert_service.py for the actual implementation.
"""

from datetime import datetime, timezone
from uuid import uuid4

from app.services.alert_service import alert_service


async def example_conversion_drop_alert(db):
    """
    Example: Send alert when conversion rate drops.

    This would typically be called from the learning cycle service
    after calculating current and previous conversion rates.
    """
    current_rate = 0.18  # 18% conversion rate
    previous_rate = 0.25  # Was 25% last week

    # This will trigger an alert because drop is >20%
    alert = await alert_service.send_conversion_drop_alert(
        db=db,
        current_rate=current_rate,
        previous_rate=previous_rate,
        cycle_id=uuid4(),  # Current learning cycle ID
        context={
            "period": "last_7_days",
            "total_conversations": 150,
            "conversions": 27,
        }
    )

    if alert:
        print(f"Alert sent: {alert.title}")
    else:
        print("Alert was rate limited or threshold not met")


async def example_new_pattern_alert(db):
    """
    Example: Send alert when high-confidence pattern is discovered.

    This would typically be called from the pattern extraction service
    after discovering a new pattern with high confidence.
    """
    alert = await alert_service.send_new_pattern_alert(
        db=db,
        pattern_id=uuid4(),
        pattern_name="Premium pricing objection handling",
        confidence=0.85,  # 85% confidence
        occurrence_count=12,
        context={
            "pattern_type": "objection_handling",
            "trigger": "customer mentions price is high",
            "response": "emphasize premium quality and lifetime value",
            "success_rate": 0.75,
        }
    )

    if alert:
        print(f"Alert sent: {alert.title}")


async def example_variant_convergence_alert(db):
    """
    Example: Send alert when A/B test finds a winner.

    This would typically be called from the A/B testing service
    after statistical significance is reached.
    """
    alert = await alert_service.send_variant_convergence_alert(
        db=db,
        winner_version_id=uuid4(),
        winner_name="Version 2.1.0 - Empathy-first approach",
        winner_conversion_rate=0.28,
        loser_conversion_rate=0.22,
        confidence=0.96,  # 96% statistical confidence
        total_samples=200,
        context={
            "test_duration_days": 7,
            "winner_variant": "B",
            "key_difference": "Added empathy phrases and active listening",
        }
    )

    if alert:
        print(f"Alert sent: {alert.title}")


async def example_cycle_failure_alert(db):
    """
    Example: Send alert when learning cycle fails.

    This would typically be called from exception handlers
    in the learning cycle service.
    """
    alert = await alert_service.send_cycle_failure_alert(
        db=db,
        cycle_id=uuid4(),
        cycle_number=42,
        error_message="Failed to fetch conversations: Database timeout",
        context={
            "error_type": "DatabaseTimeout",
            "traceback": "...",  # Truncated for brevity
            "retry_count": 3,
        }
    )

    if alert:
        print(f"Alert sent: {alert.title}")


async def example_get_alert_history(db):
    """
    Example: Retrieve alert history with filters.
    """
    from app.models.learning_alert import AlertType, AlertSeverity, AlertStatus

    # Get all critical alerts from last 7 days
    from datetime import timedelta
    since = datetime.now(timezone.utc) - timedelta(days=7)

    alerts = await alert_service.get_alert_history(
        db=db,
        severity=AlertSeverity.CRITICAL,
        since=since,
        limit=50,
    )

    print(f"Found {len(alerts)} critical alerts")
    for alert in alerts:
        print(f"  - {alert.created_at}: {alert.title}")

    # Get all conversion drop alerts
    conversion_alerts = await alert_service.get_alert_history(
        db=db,
        alert_type=AlertType.CONVERSION_DROP,
        limit=20,
    )

    print(f"Found {len(conversion_alerts)} conversion drop alerts")


async def example_acknowledge_alert(db):
    """
    Example: Acknowledge an alert.

    This would typically be called from an admin API endpoint
    when an admin reviews and acknowledges an alert.
    """
    alert_id = uuid4()  # Get from request

    alert = await alert_service.acknowledge_alert(
        db=db,
        alert_id=alert_id,
        acknowledged_by="admin@carboncraft.in",
    )

    print(f"Alert acknowledged: {alert.title}")
    print(f"Acknowledged at: {alert.acknowledged_at}")


async def example_resolve_alert(db):
    """
    Example: Resolve an alert with notes.

    This would typically be called from an admin API endpoint
    when the issue has been fixed.
    """
    alert_id = uuid4()  # Get from request

    alert = await alert_service.resolve_alert(
        db=db,
        alert_id=alert_id,
        resolution_notes=(
            "Conversion rate drop was caused by temporary WhatsApp API issues. "
            "API is now stable and conversion rate has recovered to 24%."
        ),
    )

    print(f"Alert resolved: {alert.title}")
    print(f"Resolved at: {alert.resolved_at}")


async def example_integration_with_learning_cycle(db):
    """
    Example: How to integrate alerts into learning cycle service.

    This shows a typical pattern for sending alerts during
    automated learning cycles.
    """
    # Pseudocode for learning cycle service

    # Step 1: Calculate metrics
    current_conversion_rate = 0.19
    previous_conversion_rate = 0.25

    # Step 2: Check for significant drop
    try:
        await alert_service.send_conversion_drop_alert(
            db=db,
            current_rate=current_conversion_rate,
            previous_rate=previous_conversion_rate,
            cycle_id=uuid4(),
            context={
                "cycle_number": 42,
                "analyzed_conversations": 150,
            }
        )
    except Exception as e:
        # Don't fail the cycle if alerting fails
        print(f"Failed to send alert: {e}")

    # Step 3: Continue with cycle processing
    # ... rest of learning cycle logic ...

    # Step 4: On cycle completion, send success notification
    # (This would be a different type of alert or log entry)


# Configuration examples for .env file
"""
# Alert Service Configuration (add to .env)

# Admin email for critical alerts
ADMIN_EMAIL=admin@carboncraft.in

# Slack webhook for team notifications (optional)
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/YOUR/WEBHOOK/URL

# SMTP configuration for email alerts (optional)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=alerts@carboncraft.in
SMTP_PASSWORD=your_app_password
SMTP_FROM_EMAIL=alerts@carboncraft.in

# Alert thresholds (optional - uses defaults if not set)
ALERT_CONVERSION_DROP_THRESHOLD=0.20  # 20%
ALERT_PATTERN_CONFIDENCE_THRESHOLD=0.80  # 80%
ALERT_VARIANT_SIGNIFICANCE_THRESHOLD=0.95  # 95%
"""
