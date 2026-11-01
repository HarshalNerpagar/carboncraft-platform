"""Receive before ACK; lease bounded processing; recover after queue/process loss.

Payloads contain customer data, stay in PostgreSQL and are never logged or served
as media. Completed bodies are cleared after seven days; failed ones remain
available for reviewed recovery. There are no message/AI sends in this service.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select, update, text
from sqlalchemy.dialects.postgresql import insert

from app.core.database import async_session_maker
from app.models.whatsapp_webhook import WhatsAppWebhookInbox as Inbox

logger = structlog.get_logger(__name__)
MAX_ATTEMPTS = 5
LEASE_SECONDS = 240  # longer than the arq task's 180-second limit


def now():
    return datetime.now(timezone.utc)


async def receive(body):
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    async with async_session_maker() as db:
        await db.execute(insert(Inbox).values(id=digest, body=body, status="received", attempts=0)
                         .on_conflict_do_nothing(index_elements=[Inbox.id]))
        await db.commit()
    return digest


async def mark_rejected(receipt_id):
    async with async_session_maker() as db:
        await db.execute(update(Inbox).where(Inbox.id == receipt_id, Inbox.status != "complete")
                         .values(status="rejected", last_error="payload_validation", updated_at=now()))
        await db.commit()


def inbound_summary(body):
    """Counts and message types only. No sender, id or text ever leaves the stored payload."""
    types = []
    for entry in (body.get("entry") or []) if isinstance(body, dict) else []:
        for change in (entry.get("changes") or []) if isinstance(entry, dict) else []:
            value = change.get("value") if isinstance(change, dict) else None
            for message in (value.get("messages") or []) if isinstance(value, dict) else []:
                types.append(str(message.get("type"))[:20] if isinstance(message, dict) else "unknown")
    return types


async def alert_unreadable(receipt_id, body, *, code="WA_INBOUND_REJECTED", reason="payload_validation", fields=None):
    """A customer message reached us but could not be read: raise one admin-visible, retryable owed item.

    The stored payload stays in the inbox for reviewed recovery. The log line and the row carry the receipt id,
    the message count and types, and field names only: never a phone number, a message id or customer text.
    Never raises: the 4xx/200 Meta gets must not depend on it.
    """
    types = inbound_summary(body)
    if not types:
        return False
    try:
        from app.models.error_log import ErrorLog
        async with async_session_maker() as db:
            if not (await db.execute(select(ErrorLog.id).where(ErrorLog.correlation_id == receipt_id,
                    ErrorLog.error_code == code).limit(1))).first():
                db.add(ErrorLog(operation="whatsapp_inbound", error_type=reason[:100], error_code=code,
                    correlation_id=receipt_id, retry_able=True,
                    error_message="A customer WhatsApp message could not be read. The payload is kept in the inbox; "
                                  "someone needs to answer this customer and the schema needs repair.",
                    context_data={"message_count": len(types), "types": types[:10], "fields": (fields or [])[:10]}))
                await db.commit()
        logger.error("WhatsApp customer message unreadable", receipt_id=receipt_id, code=code,
                     message_count=len(types), types=types[:10])
        return True
    except Exception as exc:
        logger.error("WhatsApp unreadable-message alert failed", receipt_id=receipt_id, error_type=type(exc).__name__)
        return False


async def accept(receipt_id):
    # A redelivery after a schema repair can revive its rejected receipt.
    async with async_session_maker() as db:
        await db.execute(update(Inbox).where(Inbox.id == receipt_id, Inbox.status == "rejected")
                         .values(status="received", available_at=now(), last_error=None))
        await db.commit()


async def claim(receipt_id):
    async with async_session_maker() as db:
        row = (await db.execute(select(Inbox).where(Inbox.id == receipt_id).with_for_update())).scalar_one_or_none()
        if row is None:
            raise ValueError("webhook_receipt_missing")
        if row.status in {"complete", "failed", "rejected"} or row.available_at > now():
            return None
        if row.attempts >= MAX_ATTEMPTS:
            row.status, row.last_error = "failed", "processing_attempts_exhausted"
            await db.commit()
            return None
        row.status, row.attempts = "processing", row.attempts + 1
        row.available_at, row.updated_at = now() + timedelta(seconds=LEASE_SECONDS), now()
        await db.commit()
        return row.body, row.attempts


async def finish(receipt_id, *, error=None, attempt=None):
    async with async_session_maker() as db:
        row = (await db.execute(select(Inbox).where(Inbox.id == receipt_id).with_for_update())).scalar_one()
        if attempt is not None and (row.attempts != attempt or row.status != "processing"):
            return  # an expired attempt cannot overwrite its replacement
        row.updated_at = now()
        if error:
            row.status = "failed" if row.attempts >= MAX_ATTEMPTS else "retry"
            # Store the exception class, never raw SQL/provider data or chat text.
            row.last_error = type(error).__name__[:120]
            row.available_at = now() + timedelta(seconds=30 * row.attempts)
            if row.status == "failed":
                from app.models.error_log import ErrorLog
                db.add(ErrorLog(operation="whatsapp_inbound", error_type=row.last_error,
                    error_code="WA_INBOUND_EXHAUSTED", correlation_id=receipt_id,
                    error_message="Inbound delivery exhausted bounded retries; payload retained for recovery.",
                    retry_able=True))
            logger.error("WhatsApp delivery needs retry", receipt_id=receipt_id,
                         state=row.status, attempt=row.attempts, error_type=row.last_error)
        else:
            row.status, row.last_error = "complete", None
        await db.commit()


async def recover_whatsapp_webhooks_task(ctx):
    from app.queue.client import enqueue
    async with async_session_maker() as db:
        ids = list((await db.execute(select(Inbox.id).where(
            Inbox.status.in_(["received", "retry", "processing"]), Inbox.available_at <= now()
        ).order_by(Inbox.available_at).limit(50))).scalars())
        # Empty only successfully completed payloads. Keep IDs for deduplication.
        expired = list((await db.execute(select(Inbox.id).where(
            text("status = 'complete' AND body <> '{}'::jsonb"),
            Inbox.updated_at < now() - timedelta(days=7)
        ).order_by(Inbox.updated_at).limit(1000).with_for_update(skip_locked=True))).scalars())
        if expired:
            await db.execute(update(Inbox).where(Inbox.id.in_(expired)).values(body={}))
        await db.commit()
    for receipt_id in ids:
        try:
            # claim() is the concurrency guard, including across Redis redeliveries.
            await enqueue("process_whatsapp_webhook_task", None, receipt_id)
        except Exception:
            logger.warning("Webhook recovery enqueue unavailable", receipt_id=receipt_id)

    # Billing continuation cannot prevent incoming webhook recovery.
    try:
        from app.services.order_payment_continuation import recover
        await recover(ctx)
    except Exception as exc:
        logger.error("Post-payment recovery needs review", error_type=type(exc).__name__)
