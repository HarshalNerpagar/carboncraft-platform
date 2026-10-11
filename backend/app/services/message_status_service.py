"""
CarbonCraft AI System - WhatsApp Message Status Service

Applies WhatsApp Cloud API delivery receipts (sent/delivered/read/failed) from
status webhooks onto the originating Message rows, then pushes a live
`message_status` event to the conversation's dashboard subscribers so ticks
update in real time.

Runs as a background task (BackgroundTasks or the arq queue-worker), so it
manages its own DB session via async_session_maker.
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional
from uuid import UUID

import structlog
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models.message import Message
from app.schemas.message import WhatsAppStatusUpdate
from app.services.order_confirmation_delivery import record_confirmation_receipt
from app.websocket.events import MessageStatusEvent
from app.websocket.manager import connection_manager

logger = structlog.get_logger(__name__)

# Meta error code -> SHORT human text an agent understands.
# Reference: https://developers.facebook.com/docs/whatsapp/cloud-api/support/error-codes
FAILURE_REASONS: Dict[int, str] = {
    131026: "Not delivered — WhatsApp could not deliver (131026)",
    131047: "Not delivered — 24-hour window closed, template needed",
    131048: "Not delivered — WhatsApp limited messages to this user",
    131049: "Not delivered — WhatsApp limited messages to this user",
    130472: "Not delivered — WhatsApp limited messages to this user",
    131051: "Not delivered — unsupported message type",
    100: "Not delivered — invalid phone number",
    131009: "Not delivered — invalid phone number",
}

FAILURE_REASON_MAX_LENGTH = 255
_FAILURE_PREFIX = "Not delivered — "
_FALLBACK_REASON = "Not delivered — unknown error"


def _failure_reason_from_status(status: WhatsAppStatusUpdate) -> str:
    """Map a failed status update to short, agent-readable text (max 255 chars)."""
    error = status.errors[0] if status.errors else None
    if error is None:
        return _FALLBACK_REASON

    if error.code is not None and error.code in FAILURE_REASONS:
        return FAILURE_REASONS[error.code]

    title = (error.title or "").strip() or "unknown error"
    return (_FAILURE_PREFIX + title)[:FAILURE_REASON_MAX_LENGTH]


def _status_datetime(status: WhatsAppStatusUpdate) -> datetime:
    """
    Convert the status timestamp (epoch seconds as string) to tz-aware UTC.

    Falls back to now() on a malformed timestamp — the receipt itself matters
    more than its exact time, and the anomaly is logged for follow-up.
    """
    try:
        return datetime.fromtimestamp(int(status.timestamp), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError) as e:
        logger.warning(
            "Malformed status timestamp; using receipt time",
            wamid=status.id,
            raw_timestamp=status.timestamp,
            error=str(e),
        )
        return datetime.now(timezone.utc)


async def process_message_statuses(statuses: List[WhatsAppStatusUpdate], phone_number_id: Optional[str] = None) -> None:
    """
    Apply a batch of WhatsApp status updates to their Message rows.

    - "delivered" -> set delivered_at (first receipt wins).
    - "read"      -> set read_at; also backfill delivered_at if WhatsApp
                     skipped the delivered callback.
    - "failed"    -> set failed_at + a short human failure_reason.
    - "sent"      -> no-op (API acceptance already implies sent).

    Statuses for messages we never stored (e.g. script-sent blasts) are skipped
    at debug level. One bad status never aborts the batch: this iterates an
    external payload, so each item is isolated with its own try/except and the
    error is logged (with wamid context) rather than propagated.

    Payment details on a status (status.payment) are deliberately IGNORED here —
    payments have their own handler (process_payment_status_update).
    """
    async with async_session_maker() as db:
        channel_id = None
        if phone_number_id:
            from app.models.channel import Channel
            channels = list(await db.scalars(select(Channel.id).where(Channel.phone_number_id == phone_number_id)))
            if len(channels) == 1:
                channel_id = channels[0]
        for status in statuses:
            try:
                from app.services.order_payment_continuation import record_receipt as post_payment_receipt
                await post_payment_receipt(db,status.id,status.status,
                    opaque=status.biz_opaque_callback_data,channel_id=channel_id)
                from app.services.shiprocket_pickup_notifications import record_receipt as pickup_receipt
                await pickup_receipt(db, status.id, status.status,
                    opaque=status.biz_opaque_callback_data, channel_id=channel_id)
                # Correlate before looking up the inbox row: Meta may deliver a
                # callback before the sender has finished saving that row.
                await record_confirmation_receipt(status.id, status.status)
                if status.status == "sent":
                    logger.debug(
                        "WhatsApp status 'sent' — no-op",
                        wamid=status.id,
                    )
                    continue

                if status.status not in ("delivered", "read", "failed"):
                    logger.debug(
                        "Unhandled WhatsApp status type — skipping",
                        wamid=status.id,
                        status=status.status,
                    )
                    continue

                result = await db.execute(
                    select(Message).where(Message.whatsapp_message_id == status.id)
                )
                message = result.scalar_one_or_none()
                if message is None:
                    # Also arrives for script-sent blasts we don't store.
                    logger.debug(
                        "Status for unknown message — skipping",
                        wamid=status.id,
                        status=status.status,
                    )
                    continue

                status_time = _status_datetime(status)
                changed = False
                failure_reason: Optional[str] = None

                if status.status == "delivered":
                    if message.delivered_at is None:
                        message.delivered_at = status_time
                        changed = True
                elif status.status == "read":
                    if message.read_at is None:
                        message.read_at = status_time
                        changed = True
                    # WhatsApp sometimes skips the delivered callback.
                    if message.delivered_at is None:
                        message.delivered_at = status_time
                        changed = True
                elif status.status == "failed":
                    if message.delivered_at is None and message.read_at is None and message.failed_at is None:
                        message.failed_at = status_time
                        message.failure_reason = _failure_reason_from_status(status)
                        changed = True
                    failure_reason = message.failure_reason

                # Positive delivery evidence outranks an earlier failure, and a
                # late failure must never turn a delivered/read message red.
                if status.status in ("delivered", "read") and message.failed_at is not None:
                    message.failed_at = None
                    message.failure_reason = None
                    changed = True

                if not changed:
                    # Duplicate receipt (webhook retries / arq at-least-once):
                    # already applied, nothing to broadcast.
                    logger.debug(
                        "Status already applied — skipping broadcast",
                        wamid=status.id,
                        status=status.status,
                        message_id=str(message.id),
                    )
                    continue

                await db.commit()

                logger.info(
                    "Message delivery status updated",
                    message_id=str(message.id),
                    conversation_id=str(message.conversation_id),
                    wamid=status.id,
                    delivery_status=status.status,
                    failure_reason=failure_reason,
                )

                await _broadcast_status_update(
                    conversation_id=message.conversation_id,
                    message_id=str(message.id),
                    whatsapp_message_id=status.id,
                    delivery_status=status.status,
                    failure_reason=failure_reason,
                    status_time=status_time,
                )

            except Exception as e:
                # Data-driven iteration over an external payload: log loudly
                # with context and keep processing the remaining statuses.
                await db.rollback()
                logger.warning(
                    "Failed to process WhatsApp status update",
                    wamid=status.id,
                    status=status.status,
                    error=str(e),
                )


async def _broadcast_status_update(
    conversation_id: UUID,
    message_id: str,
    whatsapp_message_id: str,
    delivery_status: str,
    failure_reason: Optional[str],
    status_time: datetime,
) -> None:
    """Push a message_status event to the conversation's subscribers (live ticks)."""
    try:
        event = MessageStatusEvent.create(
            conversation_id=str(conversation_id),
            message_id=message_id,
            whatsapp_message_id=whatsapp_message_id,
            delivery_status=delivery_status,
            failure_reason=failure_reason,
            timestamp=status_time.isoformat(),
        )
        await connection_manager.send_to_conversation_subscribers(
            conversation_id, event
        )
    except Exception as e:
        # The DB update is already committed; a broadcast failure must not fail
        # (or retry) status processing — the tick appears on next message fetch.
        logger.warning(
            "Failed to broadcast message_status event",
            message_id=message_id,
            wamid=whatsapp_message_id,
            error=str(e),
        )
