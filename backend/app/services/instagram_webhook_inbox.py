"""Receive before ACK; lease bounded processing; recover after queue/process loss.

The Instagram twin of whatsapp_webhook_inbox. A comment's private-reply right is
one-shot and expires, so a delivery lost between the 200 and the queue is a lost
customer. Payloads contain customer data, stay in PostgreSQL and are never logged.
Completed bodies are cleared after seven days (ids kept for deduplication);
failed ones remain for reviewed recovery. There are no sends in this service.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select, update, text
from sqlalchemy.dialects.postgresql import insert

from app.core.database import async_session_maker
from app.models.instagram_webhook import InstagramWebhookInbox as Inbox

logger = structlog.get_logger(__name__)
MAX_ATTEMPTS = 5
LEASE_SECONDS = 240  # longer than the arq task's 180-second limit


def now():
    return datetime.now(timezone.utc)


async def receive(body, *, delay_seconds=0):
    """Store a signed delivery. A delayed receipt is woken by recovery, not the caller."""
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    async with async_session_maker() as db:
        await db.execute(insert(Inbox).values(
            id=digest, body=body, status="received", attempts=0,
            available_at=now() + timedelta(seconds=delay_seconds),
        ).on_conflict_do_nothing(index_elements=[Inbox.id]))
        await db.commit()
    return digest


async def claim(receipt_id):
    async with async_session_maker() as db:
        row = (await db.execute(select(Inbox).where(Inbox.id == receipt_id).with_for_update())).scalar_one_or_none()
        if row is None:
            raise ValueError("webhook_receipt_missing")
        if row.status in {"complete", "failed"} or row.available_at > now():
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
            # Store the exception class, never raw provider data or chat text.
            row.last_error = type(error).__name__[:120]
            row.available_at = now() + timedelta(seconds=30 * row.attempts)
            if row.status == "failed":
                from app.models.error_log import ErrorLog
                db.add(ErrorLog(operation="instagram_inbound", error_type=row.last_error,
                    error_code="IG_INBOUND_EXHAUSTED", correlation_id=receipt_id,
                    error_message="Inbound delivery exhausted bounded retries; payload retained for recovery.",
                    retry_able=True))
            logger.error("Instagram delivery needs retry", receipt_id=receipt_id,
                         state=row.status, attempt=row.attempts, error_type=row.last_error)
        else:
            row.status, row.last_error = "complete", None
        await db.commit()


async def recover_instagram_webhooks_task(ctx):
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
            await enqueue("process_instagram_receipt_task", receipt_id)
        except Exception:
            logger.warning("Instagram webhook recovery enqueue unavailable", receipt_id=receipt_id)
