"""
CarbonCraft AI System - Alert Service

Handles alerting for learning system anomalies and events.

Features:
- Multiple alert channels: Email, Slack webhook, database log
- Rate limiting (max 1 alert/hour per type)
- Alert triggers:
  * Conversion rate drops >20%
  * New pattern discovered with >80% confidence
  * Variant convergence (winner found)
  * Learning cycle failures
- Alert history and acknowledgment tracking

IMPORTANT: Follows NO PATCH FIX rule:
- Proper error handling with fallbacks
- No silent failures - logs all errors
- Validates configuration before sending
"""

import json
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from uuid import UUID

import httpx
import structlog
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.learning_alert import (
    AlertChannel,
    AlertSeverity,
    AlertStatus,
    AlertType,
    LearningAlert,
)
from app.models.training import LearningCycle, PromptVersion

logger = structlog.get_logger(__name__)


class AlertError(Exception):
    """Base exception for alert errors"""
    pass


class RateLimitExceeded(AlertError):
    """Alert was rate limited"""
    pass


class AlertService:
    """
    Service for managing learning system alerts.

    Handles multi-channel alerting with rate limiting and history tracking.
    """

    # Rate limiting configuration
    RATE_LIMIT_WINDOW = timedelta(hours=1)  # 1 hour window
    MAX_ALERTS_PER_TYPE = 1  # Max 1 alert per type per window

    # Alert thresholds
    CONVERSION_DROP_THRESHOLD = 0.20  # 20% drop
    PATTERN_CONFIDENCE_THRESHOLD = 0.80  # 80% confidence
    VARIANT_SIGNIFICANCE_THRESHOLD = 0.95  # 95% confidence for winner

    def __init__(self):
        """Initialize alert service with configuration."""
        self.admin_email = self._get_admin_email()
        self.slack_webhook = self._get_slack_webhook()
        self.smtp_config = self._get_smtp_config()

    def _get_admin_email(self) -> Optional[str]:
        """Get admin email from environment."""
        return getattr(settings, "admin_email", None)

    def _get_slack_webhook(self) -> Optional[str]:
        """Get Slack webhook URL from environment."""
        return getattr(settings, "slack_webhook_url", None)

    def _get_smtp_config(self) -> Dict[str, str]:
        """Get SMTP configuration from environment."""
        return {
            "host": getattr(settings, "smtp_host", ""),
            "port": getattr(settings, "smtp_port", "587"),
            "username": getattr(settings, "smtp_username", ""),
            "password": getattr(settings, "smtp_password", ""),
            "from_email": getattr(settings, "smtp_from_email", "alerts@carboncraft.in"),
        }

    async def _check_rate_limit(
        self,
        db: AsyncSession,
        alert_type: AlertType,
        rate_limit_key: Optional[str] = None,
    ) -> bool:
        """
        Check if alert type is within rate limits.

        Args:
            db: Database session
            alert_type: Type of alert
            rate_limit_key: Optional specific key for more granular limiting

        Returns:
            True if within limits, False if rate limited

        Raises:
            RateLimitExceeded: If rate limit exceeded
        """
        # Build rate limit key
        if rate_limit_key:
            key = f"{alert_type.value}:{rate_limit_key}"
        else:
            key = alert_type.value

        # Check recent alerts of this type
        since = datetime.now(timezone.utc) - self.RATE_LIMIT_WINDOW

        stmt = (
            select(LearningAlert)
            .where(
                LearningAlert.alert_type == alert_type,
                LearningAlert.created_at >= since,
            )
        )

        if rate_limit_key:
            stmt = stmt.where(LearningAlert.rate_limit_key == key)

        result = await db.execute(stmt)
        recent_alerts = result.scalars().all()

        if len(recent_alerts) >= self.MAX_ALERTS_PER_TYPE:
            logger.warning(
                "Alert rate limit exceeded",
                alert_type=alert_type.value,
                recent_count=len(recent_alerts),
                window_hours=self.RATE_LIMIT_WINDOW.total_seconds() / 3600,
            )
            raise RateLimitExceeded(
                f"Rate limit exceeded for {alert_type.value}: "
                f"{len(recent_alerts)} alerts in last {self.RATE_LIMIT_WINDOW}"
            )

        return True

    async def _create_alert(
        self,
        db: AsyncSession,
        alert_type: AlertType,
        title: str,
        message: str,
        severity: AlertSeverity = AlertSeverity.INFO,
        context: Optional[Dict] = None,
        learning_cycle_id: Optional[UUID] = None,
        prompt_version_id: Optional[UUID] = None,
        pattern_id: Optional[UUID] = None,
        rate_limit_key: Optional[str] = None,
    ) -> LearningAlert:
        """
        Create alert in database.

        Args:
            db: Database session
            alert_type: Type of alert
            title: Alert title
            message: Alert message
            severity: Alert severity
            context: Additional context data
            learning_cycle_id: Related learning cycle
            prompt_version_id: Related prompt version
            pattern_id: Related pattern
            rate_limit_key: Key for rate limiting

        Returns:
            Created alert
        """
        alert = LearningAlert(
            alert_type=alert_type,
            title=title,
            message=message,
            severity=severity,
            context=context or {},
            learning_cycle_id=learning_cycle_id,
            prompt_version_id=prompt_version_id,
            pattern_id=pattern_id,
            status=AlertStatus.PENDING,
            channels_sent=[],
            rate_limit_key=rate_limit_key or alert_type.value,
        )

        db.add(alert)
        await db.flush()

        logger.info(
            "Alert created",
            alert_id=str(alert.id),
            alert_type=alert_type.value,
            severity=severity.value,
        )

        return alert

    async def _send_email(
        self,
        to: str,
        subject: str,
        body: str,
        html_body: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Send email alert using SMTP.

        Args:
            to: Recipient email
            subject: Email subject
            body: Plain text body
            html_body: Optional HTML body

        Returns:
            Tuple of (success, error_message)
        """
        if not self.smtp_config.get("host"):
            logger.warning("SMTP not configured, skipping email alert")
            return False, "SMTP not configured"

        try:
            import smtplib
            from email.mime.multipart import MIMEMultipart
            from email.mime.text import MIMEText

            # Create message
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = self.smtp_config["from_email"]
            msg["To"] = to

            # Add plain text part
            msg.attach(MIMEText(body, "plain"))

            # Add HTML part if provided
            if html_body:
                msg.attach(MIMEText(html_body, "html"))

            # Send email
            with smtplib.SMTP(
                self.smtp_config["host"],
                int(self.smtp_config["port"]),
            ) as server:
                server.starttls()
                if self.smtp_config.get("username"):
                    server.login(
                        self.smtp_config["username"],
                        self.smtp_config["password"],
                    )
                server.send_message(msg)

            logger.info("Email alert sent", to=to[:3] + "***")
            return True, None

        except Exception as e:
            error = f"Email send failed: {str(e)}"
            logger.error("Failed to send email alert", error=error, to=to[:3] + "***")
            return False, error

    async def _send_slack(
        self,
        message: str,
        title: Optional[str] = None,
        severity: AlertSeverity = AlertSeverity.INFO,
        context: Optional[Dict] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Send alert to Slack via webhook.

        Args:
            message: Alert message
            title: Optional alert title
            severity: Alert severity
            context: Additional context data

        Returns:
            Tuple of (success, error_message)
        """
        if not self.slack_webhook:
            logger.debug("Slack webhook not configured, skipping")
            return False, "Slack webhook not configured"

        try:
            # Map severity to Slack color
            color_map = {
                AlertSeverity.CRITICAL: "#FF0000",  # Red
                AlertSeverity.WARNING: "#FFA500",  # Orange
                AlertSeverity.INFO: "#0000FF",  # Blue
            }

            # Build Slack message
            payload = {
                "attachments": [
                    {
                        "color": color_map.get(severity, "#0000FF"),
                        "title": title or "Learning System Alert",
                        "text": message,
                        "footer": "CarbonCraft Learning System",
                        "ts": int(datetime.now(timezone.utc).timestamp()),
                    }
                ]
            }

            # Add context fields if provided
            if context:
                fields = [
                    {"title": k, "value": str(v), "short": True}
                    for k, v in context.items()
                ]
                payload["attachments"][0]["fields"] = fields

            # Send to Slack
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    self.slack_webhook,
                    json=payload,
                )
                response.raise_for_status()

            logger.info("Slack alert sent", title=title)
            return True, None

        except Exception as e:
            error = f"Slack send failed: {str(e)}"
            logger.error("Failed to send Slack alert", error=error)
            return False, error

    async def _send_alert(
        self,
        db: AsyncSession,
        alert: LearningAlert,
    ) -> bool:
        """
        Send alert through all configured channels.

        Args:
            db: Database session
            alert: Alert to send

        Returns:
            True if sent through at least one channel
        """
        channels_sent = []
        alert.send_attempts += 1
        alert.last_send_attempt = datetime.now(timezone.utc)

        # Prepare content
        subject = f"[{alert.severity.value.upper()}] {alert.title}"
        body = f"{alert.message}\n\nTimestamp: {alert.created_at}"

        if alert.context:
            body += f"\n\nContext:\n{json.dumps(alert.context, indent=2)}"

        # HTML version for email
        html_body = f"""
        <html>
            <body>
                <h2 style="color: {'red' if alert.severity == AlertSeverity.CRITICAL else 'orange'};">
                    {alert.title}
                </h2>
                <p>{alert.message}</p>
                <p><strong>Timestamp:</strong> {alert.created_at}</p>
                {f'<pre>{json.dumps(alert.context, indent=2)}</pre>' if alert.context else ''}
            </body>
        </html>
        """

        # Try email
        if self.admin_email:
            email_success, email_error = await self._send_email(
                to=self.admin_email,
                subject=subject,
                body=body,
                html_body=html_body,
            )
            alert.email_sent = email_success
            alert.email_error = email_error
            if email_success:
                channels_sent.append(AlertChannel.EMAIL.value)

        # Try Slack
        slack_success, slack_error = await self._send_slack(
            message=alert.message,
            title=alert.title,
            severity=alert.severity,
            context=alert.context,
        )
        alert.slack_sent = slack_success
        alert.slack_error = slack_error
        if slack_success:
            channels_sent.append(AlertChannel.SLACK.value)

        # Database is always a channel (alert is already in DB)
        channels_sent.append(AlertChannel.DATABASE.value)

        # Update alert status
        if channels_sent:
            alert.status = AlertStatus.SENT
            alert.sent_at = datetime.now(timezone.utc)
            alert.channels_sent = channels_sent
        else:
            alert.status = AlertStatus.FAILED

        await db.commit()

        logger.info(
            "Alert sent",
            alert_id=str(alert.id),
            channels=channels_sent,
            attempts=alert.send_attempts,
        )

        return len(channels_sent) > 0

    async def send_conversion_drop_alert(
        self,
        db: AsyncSession,
        current_rate: float,
        previous_rate: float,
        cycle_id: Optional[UUID] = None,
        context: Optional[Dict] = None,
    ) -> Optional[LearningAlert]:
        """
        Alert when conversion rate drops significantly.

        Args:
            db: Database session
            current_rate: Current conversion rate (0.0-1.0)
            previous_rate: Previous conversion rate (0.0-1.0)
            cycle_id: Learning cycle ID
            context: Additional context

        Returns:
            Alert if created, None if rate limited
        """
        # Calculate drop percentage
        drop_pct = (previous_rate - current_rate) / previous_rate if previous_rate > 0 else 0

        # Check if drop exceeds threshold
        if drop_pct < self.CONVERSION_DROP_THRESHOLD:
            logger.debug(
                "Conversion drop below threshold",
                drop_pct=drop_pct,
                threshold=self.CONVERSION_DROP_THRESHOLD,
            )
            return None

        try:
            # Check rate limit
            await self._check_rate_limit(db, AlertType.CONVERSION_DROP)

            # Create alert
            alert = await self._create_alert(
                db=db,
                alert_type=AlertType.CONVERSION_DROP,
                title="Conversion Rate Drop Detected",
                message=(
                    f"⚠️ Conversion rate has dropped by {drop_pct:.1%}!\n\n"
                    f"Previous rate: {previous_rate:.1%}\n"
                    f"Current rate: {current_rate:.1%}\n\n"
                    f"This exceeds the alert threshold of {self.CONVERSION_DROP_THRESHOLD:.0%}. "
                    f"Please review recent changes to prompts or patterns."
                ),
                severity=AlertSeverity.CRITICAL if drop_pct > 0.30 else AlertSeverity.WARNING,
                context={
                    **(context or {}),
                    "current_rate": current_rate,
                    "previous_rate": previous_rate,
                    "drop_percentage": drop_pct,
                    "threshold": self.CONVERSION_DROP_THRESHOLD,
                },
                learning_cycle_id=cycle_id,
            )

            # Send alert
            await self._send_alert(db, alert)
            return alert

        except RateLimitExceeded as e:
            logger.info("Conversion drop alert rate limited", error=str(e))
            return None

    async def send_new_pattern_alert(
        self,
        db: AsyncSession,
        pattern_id: UUID,
        pattern_name: str,
        confidence: float,
        occurrence_count: int,
        context: Optional[Dict] = None,
    ) -> Optional[LearningAlert]:
        """
        Alert when new high-confidence pattern is discovered.

        Args:
            db: Database session
            pattern_id: Pattern ID
            pattern_name: Pattern name/description
            confidence: Pattern confidence (0.0-1.0)
            occurrence_count: Number of occurrences
            context: Additional context

        Returns:
            Alert if created, None if rate limited
        """
        # Only alert for high-confidence patterns
        if confidence < self.PATTERN_CONFIDENCE_THRESHOLD:
            logger.debug(
                "Pattern confidence below threshold",
                confidence=confidence,
                threshold=self.PATTERN_CONFIDENCE_THRESHOLD,
            )
            return None

        try:
            # Rate limit per pattern
            await self._check_rate_limit(
                db,
                AlertType.NEW_PATTERN,
                rate_limit_key=str(pattern_id),
            )

            # Create alert
            alert = await self._create_alert(
                db=db,
                alert_type=AlertType.NEW_PATTERN,
                title="High-Confidence Pattern Discovered",
                message=(
                    f"🔍 New pattern discovered with {confidence:.1%} confidence!\n\n"
                    f"Pattern: {pattern_name}\n"
                    f"Occurrences: {occurrence_count}\n\n"
                    f"This pattern may indicate a new sales strategy or customer behavior. "
                    f"Consider incorporating it into prompts."
                ),
                severity=AlertSeverity.INFO,
                context={
                    **(context or {}),
                    "pattern_name": pattern_name,
                    "confidence": confidence,
                    "occurrence_count": occurrence_count,
                    "threshold": self.PATTERN_CONFIDENCE_THRESHOLD,
                },
                pattern_id=pattern_id,
                rate_limit_key=f"new_pattern:{pattern_id}",
            )

            # Send alert
            await self._send_alert(db, alert)
            return alert

        except RateLimitExceeded as e:
            logger.info("New pattern alert rate limited", error=str(e))
            return None

    async def send_variant_convergence_alert(
        self,
        db: AsyncSession,
        winner_version_id: UUID,
        winner_name: str,
        winner_conversion_rate: float,
        loser_conversion_rate: float,
        confidence: float,
        total_samples: int,
        context: Optional[Dict] = None,
    ) -> Optional[LearningAlert]:
        """
        Alert when A/B test finds statistically significant winner.

        Args:
            db: Database session
            winner_version_id: Winning prompt version ID
            winner_name: Winner version name
            winner_conversion_rate: Winner's conversion rate
            loser_conversion_rate: Loser's conversion rate
            confidence: Statistical confidence (0.0-1.0)
            total_samples: Total sample size
            context: Additional context

        Returns:
            Alert if created, None if rate limited
        """
        # Only alert if confidence is high enough
        if confidence < self.VARIANT_SIGNIFICANCE_THRESHOLD:
            logger.debug(
                "Variant confidence below threshold",
                confidence=confidence,
                threshold=self.VARIANT_SIGNIFICANCE_THRESHOLD,
            )
            return None

        try:
            # Rate limit per variant test
            await self._check_rate_limit(
                db,
                AlertType.VARIANT_CONVERGENCE,
                rate_limit_key=str(winner_version_id),
            )

            improvement = winner_conversion_rate - loser_conversion_rate
            improvement_pct = improvement / loser_conversion_rate if loser_conversion_rate > 0 else 0

            # Create alert
            alert = await self._create_alert(
                db=db,
                alert_type=AlertType.VARIANT_CONVERGENCE,
                title="A/B Test Winner Found",
                message=(
                    f"🏆 Variant test has converged with {confidence:.1%} confidence!\n\n"
                    f"Winner: {winner_name}\n"
                    f"Winner conversion rate: {winner_conversion_rate:.1%}\n"
                    f"Previous conversion rate: {loser_conversion_rate:.1%}\n"
                    f"Improvement: {improvement_pct:+.1%}\n"
                    f"Sample size: {total_samples}\n\n"
                    f"Consider promoting this variant to production."
                ),
                severity=AlertSeverity.INFO,
                context={
                    **(context or {}),
                    "winner_name": winner_name,
                    "winner_conversion_rate": winner_conversion_rate,
                    "loser_conversion_rate": loser_conversion_rate,
                    "improvement": improvement,
                    "improvement_pct": improvement_pct,
                    "confidence": confidence,
                    "total_samples": total_samples,
                    "threshold": self.VARIANT_SIGNIFICANCE_THRESHOLD,
                },
                prompt_version_id=winner_version_id,
                rate_limit_key=f"variant:{winner_version_id}",
            )

            # Send alert
            await self._send_alert(db, alert)
            return alert

        except RateLimitExceeded as e:
            logger.info("Variant convergence alert rate limited", error=str(e))
            return None

    async def send_cycle_failure_alert(
        self,
        db: AsyncSession,
        cycle_id: UUID,
        cycle_number: int,
        error_message: str,
        context: Optional[Dict] = None,
    ) -> Optional[LearningAlert]:
        """
        Alert when learning cycle fails.

        Args:
            db: Database session
            cycle_id: Learning cycle ID
            cycle_number: Cycle number
            error_message: Error description
            context: Additional context

        Returns:
            Alert if created, None if rate limited
        """
        try:
            # Rate limit per cycle
            await self._check_rate_limit(
                db,
                AlertType.CYCLE_FAILURE,
                rate_limit_key=str(cycle_id),
            )

            # Create alert
            alert = await self._create_alert(
                db=db,
                alert_type=AlertType.CYCLE_FAILURE,
                title="Learning Cycle Failed",
                message=(
                    f"❌ Learning cycle #{cycle_number} has failed!\n\n"
                    f"Error: {error_message}\n\n"
                    f"The learning system may not be able to update prompts. "
                    f"Please investigate and resolve."
                ),
                severity=AlertSeverity.CRITICAL,
                context={
                    **(context or {}),
                    "cycle_number": cycle_number,
                    "error_message": error_message,
                },
                learning_cycle_id=cycle_id,
                rate_limit_key=f"cycle_failure:{cycle_id}",
            )

            # Send alert
            await self._send_alert(db, alert)
            return alert

        except RateLimitExceeded as e:
            logger.info("Cycle failure alert rate limited", error=str(e))
            return None

    async def get_alert_history(
        self,
        db: AsyncSession,
        alert_type: Optional[AlertType] = None,
        severity: Optional[AlertSeverity] = None,
        status: Optional[AlertStatus] = None,
        since: Optional[datetime] = None,
        limit: int = 100,
    ) -> List[LearningAlert]:
        """
        Get alert history with filters.

        Args:
            db: Database session
            alert_type: Filter by alert type
            severity: Filter by severity
            status: Filter by status
            since: Filter alerts since this time
            limit: Maximum number of alerts

        Returns:
            List of alerts
        """
        stmt = select(LearningAlert).order_by(desc(LearningAlert.created_at))

        if alert_type:
            stmt = stmt.where(LearningAlert.alert_type == alert_type)
        if severity:
            stmt = stmt.where(LearningAlert.severity == severity)
        if status:
            stmt = stmt.where(LearningAlert.status == status)
        if since:
            stmt = stmt.where(LearningAlert.created_at >= since)

        stmt = stmt.limit(limit)

        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def acknowledge_alert(
        self,
        db: AsyncSession,
        alert_id: UUID,
        acknowledged_by: str,
    ) -> LearningAlert:
        """
        Mark alert as acknowledged.

        Args:
            db: Database session
            alert_id: Alert ID
            acknowledged_by: Username/email of acknowledger

        Returns:
            Updated alert
        """
        result = await db.execute(
            select(LearningAlert).where(LearningAlert.id == alert_id)
        )
        alert = result.scalar_one()

        alert.status = AlertStatus.ACKNOWLEDGED
        alert.acknowledged_at = datetime.now(timezone.utc)
        alert.acknowledged_by = acknowledged_by

        await db.commit()

        logger.info(
            "Alert acknowledged",
            alert_id=str(alert_id),
            acknowledged_by=acknowledged_by,
        )

        return alert

    async def resolve_alert(
        self,
        db: AsyncSession,
        alert_id: UUID,
        resolution_notes: Optional[str] = None,
    ) -> LearningAlert:
        """
        Mark alert as resolved.

        Args:
            db: Database session
            alert_id: Alert ID
            resolution_notes: Optional resolution notes

        Returns:
            Updated alert
        """
        result = await db.execute(
            select(LearningAlert).where(LearningAlert.id == alert_id)
        )
        alert = result.scalar_one()

        alert.status = AlertStatus.RESOLVED
        alert.resolved_at = datetime.now(timezone.utc)
        alert.resolution_notes = resolution_notes

        await db.commit()

        logger.info(
            "Alert resolved",
            alert_id=str(alert_id),
            has_notes=bool(resolution_notes),
        )

        return alert


# Singleton instance
alert_service = AlertService()
