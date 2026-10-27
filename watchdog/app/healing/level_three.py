"""Level 3: Human escalation via WhatsApp notifications."""

from dataclasses import dataclass
from typing import Optional, List, Dict, TYPE_CHECKING

import structlog

from app.storage.models import Issue

if TYPE_CHECKING:
    from app.notifications.whatsapp_notifier import WhatsAppNotifier

logger = structlog.get_logger(__name__)


@dataclass
class LevelThreeResult:
    """Result of a Level 3 escalation."""
    success: bool
    action_taken: str
    output: Optional[str]
    next_action: Optional[str]


class LevelThreeEscalator:
    """
    Level 3: Alert human administrators via WhatsApp.

    Triggered when:
    - Critical issues occur
    - Level 1 and Level 2 healing fail
    - Issues persist despite auto-healing attempts
    """

    def __init__(self, notifier: "WhatsAppNotifier", manager=None):
        """
        Initialize Level 3 escalator.

        Args:
            notifier: WhatsApp notifier for sending alerts
        """
        self.notifier = notifier
        # Escalations used to call the notifier directly, bypassing the
        # cooldown and hourly cap, so one condition alerted every check.
        self.manager = manager

    async def escalate(
        self,
        issue: Issue,
        healing_history: List[Dict],
    ) -> LevelThreeResult:
        """
        Send human escalation notification.

        Args:
            issue: The issue requiring human attention
            healing_history: List of previous healing attempts

        Returns:
            LevelThreeResult with outcome
        """
        logger.info(
            "Escalating to human (Level 3)",
            component=issue.component,
            issue_type=issue.issue_type.value,
            healing_attempts=len(healing_history),
        )

        try:
            # Build detailed alert message
            message = self._build_alert_message(issue, healing_history)

            # Send alert via WhatsApp
            title = f"Infrastructure Alert: {issue.component}"
            if self.manager is not None:
                success = await self.manager.send_escalation(issue, title, message)
                if success is None:
                    return LevelThreeResult(
                        success=True,
                        action_taken="Escalation already sent; in cooldown",
                        output="Suppressed duplicate alert",
                        next_action="Awaiting human intervention",
                    )
            else:
                success = await self.notifier.send_critical_alert(
                    title=title,
                    message=message,
                    issue=issue,
                )

            if success:
                return LevelThreeResult(
                    success=True,
                    action_taken="Sent WhatsApp alert to administrators",
                    output="Alert delivered successfully",
                    next_action="Awaiting human intervention",
                )
            else:
                return LevelThreeResult(
                    success=False,
                    action_taken="Failed to send WhatsApp alert",
                    output="Alert delivery failed - check WhatsApp credentials",
                    next_action="Manual notification required",
                )

        except Exception as e:
            logger.error("Failed to send escalation alert", error=str(e))
            return LevelThreeResult(
                success=False,
                action_taken="Exception during alert",
                output=str(e),
                next_action="Manual notification required",
            )

    def _build_alert_message(
        self,
        issue: Issue,
        healing_history: List[Dict],
    ) -> str:
        """Build detailed alert message for humans."""

        # Summarize healing attempts
        attempts_summary = []
        for attempt in healing_history[-5:]:  # Last 5 attempts
            level = attempt.get("level", "?")
            success = "Success" if attempt.get("success") else "Failed"
            action = attempt.get("action", "Unknown action")
            attempts_summary.append(f"  - Level {level}: {success} ({action})")

        attempts_text = "\n".join(attempts_summary) if attempts_summary else "  No previous attempts"

        # Get details if available
        details_text = ""
        if issue.details:
            details_items = []
            for key, value in issue.details.items():
                details_items.append(f"  - {key}: {value}")
            if details_items:
                details_text = "\n" + "\n".join(details_items[:5])  # Limit to 5 items

        return f"""Component: {issue.component}
Issue: {issue.issue_type.value}
Severity: {issue.severity.value}
Occurrences: {issue.occurrence_count}

Error: {issue.message}{details_text}

Auto-Healing Attempts:
{attempts_text}

Action Required: Please investigate manually.

Server: 207.180.211.24
Dashboard: https://dashboard.carboncraft.in"""
