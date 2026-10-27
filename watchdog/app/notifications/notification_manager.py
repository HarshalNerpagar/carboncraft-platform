"""Rate limiting and deduplication for notifications."""

from datetime import datetime, timezone, timedelta
from typing import Dict, Optional

import structlog

from app.notifications.whatsapp_notifier import WhatsAppNotifier
from app.storage.models import Issue

logger = structlog.get_logger(__name__)


class NotificationManager:
    """
    Manages notification rate limiting and deduplication.

    Prevents alert fatigue by:
    - Rate limiting alerts per issue type
    - Deduplicating repeated alerts
    - Tracking hourly limits
    """

    def __init__(
        self,
        notifier: WhatsAppNotifier,
        cooldown_minutes: int = 15,
        max_per_hour: int = 10,
    ):
        """
        Initialize notification manager.

        Args:
            notifier: WhatsApp notifier to use
            cooldown_minutes: Cooldown between alerts for same issue
            max_per_hour: Maximum alerts per hour
        """
        self.notifier = notifier
        self.cooldown = timedelta(minutes=cooldown_minutes)
        self.max_per_hour = max_per_hour

        # Track sent alerts: issue_key -> last_sent_time
        self._sent_alerts: Dict[str, datetime] = {}
        # A persistent condition backs off 15m, 30m, 1h ... up to 12h rather than
        # repeating every check: a week at 91% disk sent ~1,400 identical alerts.
        self._repeats: Dict[str, int] = {}
        self.max_cooldown = timedelta(hours=12)

        # Hourly counter
        self._hour_count: int = 0
        self._hour_start: datetime = datetime.now(timezone.utc)

        # Daily stats
        self._daily_stats = {
            "alerts_sent": 0,
            "alerts_suppressed": 0,
            "recoveries_sent": 0,
        }
        self._stats_date: datetime = datetime.now(timezone.utc).date()

    def _reset_hour_counter(self) -> None:
        """Reset hourly counter if hour has passed."""
        now = datetime.now(timezone.utc)
        if (now - self._hour_start).total_seconds() >= 3600:
            logger.debug(
                "Resetting hourly counter",
                previous_count=self._hour_count,
            )
            self._hour_count = 0
            self._hour_start = now

    def _reset_daily_stats(self) -> None:
        """Reset daily stats if day has changed."""
        today = datetime.now(timezone.utc).date()
        if today != self._stats_date:
            self._daily_stats = {
                "alerts_sent": 0,
                "alerts_suppressed": 0,
                "recoveries_sent": 0,
            }
            self._stats_date = today

    def _get_issue_key(self, issue: Issue) -> str:
        """Generate unique key for issue tracking."""
        return f"{issue.component}:{issue.issue_type.value}"

    def _can_send(self, issue_key: str) -> bool:
        """
        Check if we can send an alert for this issue.

        Args:
            issue_key: Unique issue identifier

        Returns:
            True if alert can be sent, False if rate limited
        """
        self._reset_hour_counter()
        now = datetime.now(timezone.utc)

        # Check hourly limit
        if self._hour_count >= self.max_per_hour:
            logger.warning(
                "Hourly alert limit reached",
                count=self._hour_count,
                max=self.max_per_hour,
            )
            return False

        # Check cooldown for this specific issue
        last_sent = self._sent_alerts.get(issue_key)
        if last_sent:
            elapsed = now - last_sent
            if elapsed > timedelta(hours=24):
                # Quiet for a day: a recurrence is a new episode.
                self._repeats.pop(issue_key, None)
            cooldown = min(self.cooldown * (2 ** self._repeats.get(issue_key, 0)), self.max_cooldown)
            if elapsed < cooldown:
                remaining = cooldown - elapsed
                logger.debug(
                    "Alert in cooldown",
                    issue_key=issue_key,
                    remaining_seconds=remaining.total_seconds(),
                )
                return False

        return True

    async def send_alert(self, issue: Issue) -> bool:
        """
        Send alert with rate limiting.

        Args:
            issue: Issue to alert about

        Returns:
            True if alert was sent, False if rate limited or failed
        """
        self._reset_daily_stats()
        issue_key = self._get_issue_key(issue)

        if not self._can_send(issue_key):
            self._daily_stats["alerts_suppressed"] += 1
            return False

        success = await self.notifier.send_critical_alert(
            title=f"Infrastructure Alert: {issue.component}",
            message=self._build_alert_message(issue),
            issue=issue,
        )

        if success:
            self._record_sent(issue_key)
            logger.info(
                "Alert sent",
                issue_key=issue_key,
                hour_count=self._hour_count,
            )
        else:
            logger.error("Failed to send alert", issue_key=issue_key)

        return success

    def _record_sent(self, issue_key: str) -> None:
        if issue_key in self._sent_alerts:
            self._repeats[issue_key] = self._repeats.get(issue_key, 0) + 1
        self._sent_alerts[issue_key] = datetime.now(timezone.utc)
        self._hour_count += 1
        self._daily_stats["alerts_sent"] += 1

    async def send_escalation(self, issue: Issue, title: str, message: str) -> Optional[bool]:
        """Level 3 escalation under the same cooldown; None when suppressed."""
        self._reset_daily_stats()
        issue_key = self._get_issue_key(issue)
        if not self._can_send(issue_key):
            self._daily_stats["alerts_suppressed"] += 1
            return None
        success = await self.notifier.send_critical_alert(title=title, message=message, issue=issue)
        if success:
            self._record_sent(issue_key)
        return success

    async def send_warning(self, issue: Issue) -> bool:
        """
        Send warning with rate limiting (more lenient than alerts).

        Args:
            issue: Issue to warn about

        Returns:
            True if warning was sent
        """
        issue_key = self._get_issue_key(issue)

        # Warnings have double the cooldown
        last_sent = self._sent_alerts.get(issue_key)
        if last_sent:
            elapsed = datetime.now(timezone.utc) - last_sent
            if elapsed < (self.cooldown * 2):
                return False

        return await self.notifier.send_warning(
            title=f"Warning: {issue.component}",
            message=self._build_alert_message(issue),
        )

    async def send_recovery(
        self,
        component: str,
        issue_type: str,
        healing_level: int,
    ) -> bool:
        """
        Send recovery notification (no rate limiting).

        Args:
            component: Component that recovered
            issue_type: Type of issue that was resolved
            healing_level: Level that fixed the issue

        Returns:
            True if notification was sent
        """
        self._reset_daily_stats()

        # Clear the cooldown for this issue since it's resolved
        issue_key = f"{component}:{issue_type}"
        if issue_key in self._sent_alerts:
            del self._sent_alerts[issue_key]
        self._repeats.pop(issue_key, None)

        success = await self.notifier.send_recovery_notification(
            component=component,
            issue_type=issue_type,
            healing_level=healing_level,
        )

        if success:
            self._daily_stats["recoveries_sent"] += 1

        return success

    def _build_alert_message(self, issue: Issue) -> str:
        """Build alert message for an issue."""
        details_text = ""
        if issue.details:
            details_items = [
                f"  - {k}: {v}"
                for k, v in list(issue.details.items())[:3]
            ]
            if details_items:
                details_text = "\nDetails:\n" + "\n".join(details_items)

        return f"""Component: {issue.component}
Issue: {issue.issue_type.value}
Severity: {issue.severity.value}
Occurrences: {issue.occurrence_count}

Error: {issue.message}{details_text}

Server: 207.180.211.24
Dashboard: https://dashboard.carboncraft.in"""

    def get_stats(self) -> Dict:
        """Get current notification statistics."""
        self._reset_daily_stats()
        return {
            "hour_count": self._hour_count,
            "hour_limit": self.max_per_hour,
            "cooldown_minutes": self.cooldown.total_seconds() / 60,
            "active_cooldowns": len(self._sent_alerts),
            "daily": self._daily_stats.copy(),
        }

    def clear_cooldown(self, issue_key: str) -> None:
        """
        Clear cooldown for a specific issue.

        Useful when issue is manually resolved.

        Args:
            issue_key: Issue key to clear
        """
        if issue_key in self._sent_alerts:
            del self._sent_alerts[issue_key]
            logger.debug("Cooldown cleared", issue_key=issue_key)
        self._repeats.pop(issue_key, None)
