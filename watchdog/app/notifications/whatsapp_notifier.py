"""WhatsApp notification system using WhatsApp Cloud API."""

import re
from typing import List, Optional

import httpx
import structlog

from app.storage.models import Issue

logger = structlog.get_logger(__name__)


class WhatsAppNotifier:
    """
    Send WhatsApp notifications to administrators.

    Uses the WhatsApp Cloud API (same as main backend).
    """

    API_VERSION = "v18.0"
    API_BASE = f"https://graph.facebook.com/{API_VERSION}"

    def __init__(
        self,
        access_token: str,
        phone_number_id: str,
        admin_phones: List[str],
        template_name: Optional[str] = None,
    ):
        """
        Initialize WhatsApp notifier.

        Args:
            access_token: WhatsApp Cloud API access token
            phone_number_id: WhatsApp Business Phone Number ID
            admin_phones: List of admin phone numbers to notify
        """
        self.access_token = access_token
        self.phone_number_id = phone_number_id
        self.admin_phones = admin_phones
        self.base_url = f"{self.API_BASE}/{phone_number_id}/messages"
        self.template_name = template_name or None

    async def send_critical_alert(
        self,
        title: str,
        message: str,
        issue: Optional[Issue] = None,
    ) -> bool:
        """
        Send critical alert to all admin phones.

        Args:
            title: Alert title
            message: Alert message body
            issue: Optional Issue object for additional context

        Returns:
            True if at least one message was sent successfully
        """
        # Format message with structure
        full_message = f"""*{title}*

{message}

_Sent by CarbonCraft Watchdog_"""

        success_count = 0
        for phone in self.admin_phones:
            if await self._send_message(phone, full_message):
                success_count += 1

        logger.info(
            "Critical alert sent",
            title=title,
            recipients=len(self.admin_phones),
            successful=success_count,
        )

        return success_count > 0

    async def send_warning(
        self,
        title: str,
        message: str,
    ) -> bool:
        """
        Send warning notification (less urgent).

        Only sends to first admin to reduce noise.

        Args:
            title: Warning title
            message: Warning message body

        Returns:
            True if message was sent successfully
        """
        full_message = f"""*{title}*

{message}

_Sent by CarbonCraft Watchdog_"""

        # Send to first admin only for warnings
        if self.admin_phones:
            return await self._send_message(self.admin_phones[0], full_message)
        return False

    async def send_recovery_notification(
        self,
        component: str,
        issue_type: str,
        healing_level: int,
    ) -> bool:
        """
        Send notification when issue is auto-resolved.

        Args:
            component: Component that was fixed
            issue_type: Type of issue that was fixed
            healing_level: Level that fixed the issue (1, 2, or 3)

        Returns:
            True if message was sent successfully
        """
        message = f"""*Issue Resolved*

Component: {component}
Issue: {issue_type}
Fixed by: Level {healing_level} auto-healing

No action required.

_Sent by CarbonCraft Watchdog_"""

        # Send to first admin only for recovery notifications
        if self.admin_phones:
            return await self._send_message(self.admin_phones[0], message)
        return False

    async def send_daily_summary(
        self,
        total_checks: int,
        issues_detected: int,
        issues_auto_resolved: int,
        issues_escalated: int,
    ) -> bool:
        """
        Send daily health summary.

        Args:
            total_checks: Number of health checks performed
            issues_detected: Number of issues detected
            issues_auto_resolved: Number of issues auto-resolved
            issues_escalated: Number of issues escalated to humans

        Returns:
            True if message was sent successfully
        """
        status_emoji = "" if issues_escalated > 0 else ""

        message = f"""*{status_emoji} Daily Health Summary*

Total Checks: {total_checks}
Issues Detected: {issues_detected}
Auto-Resolved: {issues_auto_resolved}
Escalated: {issues_escalated}

_CarbonCraft Watchdog - 24h Report_"""

        # Send to first admin
        if self.admin_phones:
            return await self._send_message(self.admin_phones[0], message)
        return False

    @staticmethod
    def _flat(value: str, limit: int) -> str:
        # Template parameters may not contain newlines, tabs or 4+ spaces.
        value = re.sub(r"\s+", " ", value.replace("*", "").replace("_", " ")).strip()
        return (value[: limit - 1] + "\u2026") if len(value) > limit else value

    async def _send_message(self, to: str, message: str) -> bool:
        """Deliver via the approved template, falling back to window-bound text."""
        if self.template_name:
            lines = [line for line in message.splitlines() if line.strip()]
            title = self._flat(lines[0] if lines else "Alert", 120)
            details = self._flat(" ".join(lines[1:]) or title, 700)
            if await self._send_template(to, title, details):
                return True
        return await self._send_text(to, message)

    async def _send_template(self, to: str, title: str, details: str) -> bool:
        payload = {
            "messaging_product": "whatsapp", "recipient_type": "individual",
            "to": to.lstrip("+").strip(), "type": "template",
            "template": {"name": self.template_name, "language": {"code": "en"},
                         "components": [{"type": "body", "parameters": [
                             {"type": "text", "text": title}, {"type": "text", "text": details}]}]},
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(self.base_url, json=payload, headers={
                    "Authorization": f"Bearer {self.access_token}", "Content-Type": "application/json"})
        except httpx.HTTPError as exc:
            logger.error("WhatsApp template send failed", error=str(exc))
            return False
        if response.status_code == 200:
            msg_id = response.json().get("messages", [{}])[0].get("id", "unknown")
            logger.info("WhatsApp alert template accepted", to=to[-4:], message_id=msg_id,
                        template=self.template_name)
            return True
        # Commonly 132001 while the template is still pending approval.
        logger.warning("WhatsApp template rejected; falling back to text",
                       status=response.status_code, response=response.text[:200])
        return False

    async def _send_text(self, to: str, message: str) -> bool:
        """
        Send a WhatsApp text message. Only delivered inside the 24-hour window.

        Args:
            to: Recipient phone number
            message: Message text

        Returns:
            True if sent successfully
        """
        if not self.access_token or not self.phone_number_id:
            logger.warning("WhatsApp credentials not configured")
            return False

        try:
            # Clean phone number
            to_clean = to.lstrip("+").strip()

            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to_clean,
                "type": "text",
                "text": {"body": message},
            }

            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.base_url,
                    headers={
                        "Authorization": f"Bearer {self.access_token}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )

            if response.status_code == 200:
                data = response.json()
                msg_id = data.get("messages", [{}])[0].get("id", "unknown")
                # Accepted is not delivered: outside the 24-hour window Meta
                # still returns an id, then fails with 131047.
                logger.info(
                    "WhatsApp text accepted",
                    to=to_clean[-4:],  # Log only last 4 digits
                    message_id=msg_id,
                )
                return True
            else:
                logger.error(
                    "WhatsApp send failed",
                    status=response.status_code,
                    response=response.text[:200],
                )
                return False

        except httpx.TimeoutException:
            logger.error("WhatsApp send timed out", to=to[-4:])
            return False

        except Exception as e:
            logger.error("WhatsApp send error", error=str(e))
            return False
