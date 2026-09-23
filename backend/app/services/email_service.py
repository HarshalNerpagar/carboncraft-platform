"""
CarbonCraft AI System - Email Service

Minimal, pluggable SMTP email sender for transactional order confirmations.
Fail-open by design: if SMTP isn't configured or a send fails, we log and return
False — email must never block order persistence.
"""

import asyncio
import smtplib
from decimal import Decimal
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

import structlog

from app.core.config import settings

logger = structlog.get_logger(__name__)


class EmailService:
    """Sends simple branded HTML emails via SMTP."""

    def is_configured(self) -> bool:
        return bool(settings.smtp_host and settings.smtp_from)

    def _send_sync(self, to_email: str, subject: str, html: str, from_addr: str) -> None:
        """Blocking SMTP send (run in a thread)."""
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = from_addr
        msg["To"] = to_email
        msg.attach(MIMEText(html, "html"))

        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(from_addr, [to_email], msg.as_string())

    async def send_order_confirmation_email(
        self,
        to_email: Optional[str],
        brand_name: str,
        brand_color: str,
        order_number: str,
        product_name: str,
        amount: Decimal,
        estimated_delivery: Optional[str] = None,
        track_url: Optional[str] = None,
        currency: str = "INR",
    ) -> bool:
        """
        Send a branded HTML order-confirmation email. Returns True if sent.
        Fail-open: returns False (and logs) when unconfigured / no recipient / error.
        """
        if not to_email:
            logger.info("Email skipped — no recipient", order_number=order_number)
            return False
        if not self.is_configured():
            logger.info(
                "Email skipped — SMTP not configured",
                order_number=order_number,
                brand=brand_name,
            )
            return False

        # Per-brand From: reuse the brand display name with the configured address.
        base_from = settings.smtp_from
        addr = base_from.split("<")[-1].strip(">") if "<" in base_from else base_from
        from_addr = f"{brand_name} <{addr}>"

        delivery_html = (
            f'<p style="margin:4px 0;color:#444">Estimated delivery: '
            f"<strong>{estimated_delivery}</strong></p>"
            if estimated_delivery
            else ""
        )
        track_html = (
            f'<p style="margin:16px 0"><a href="{track_url}" '
            f'style="background:{brand_color};color:#fff;padding:10px 18px;'
            f'border-radius:6px;text-decoration:none;display:inline-block">'
            f"Track your order</a></p>"
            if track_url
            else ""
        )
        html = f"""\
<!doctype html><html><body style="margin:0;background:#f6f6f6;padding:24px;font-family:Arial,Helvetica,sans-serif">
  <div style="max-width:520px;margin:0 auto;background:#fff;border-radius:10px;overflow:hidden;border:1px solid #eee">
    <div style="background:{brand_color};padding:18px 24px">
      <span style="color:#fff;font-size:18px;font-weight:bold">{brand_name}</span>
    </div>
    <div style="padding:24px">
      <h2 style="margin:0 0 8px">Order confirmed 🎉</h2>
      <p style="margin:0 0 16px;color:#444">Thank you for your order. Here are the details:</p>
      <table style="width:100%;border-collapse:collapse;font-size:14px;color:#333">
        <tr><td style="padding:6px 0;color:#888">Order number</td><td style="padding:6px 0;text-align:right"><strong>{order_number}</strong></td></tr>
        <tr><td style="padding:6px 0;color:#888">Product</td><td style="padding:6px 0;text-align:right">{product_name}</td></tr>
        <tr><td style="padding:6px 0;color:#888">Amount paid</td><td style="padding:6px 0;text-align:right">{currency} {amount:,.2f}</td></tr>
      </table>
      {delivery_html}
      {track_html}
      <p style="margin:20px 0 0;color:#888;font-size:12px">If you have any questions, just reply to this email.</p>
    </div>
  </div>
</body></html>"""

        subject = f"{brand_name} — Order {order_number} confirmed"
        try:
            await asyncio.to_thread(self._send_sync, to_email, subject, html, from_addr)
            logger.info("Order confirmation email sent", order_number=order_number, brand=brand_name)
            return True
        except Exception as e:
            logger.error(
                "Failed to send order confirmation email",
                order_number=order_number,
                error=str(e),
            )
            return False


# Singleton
email_service = EmailService()
