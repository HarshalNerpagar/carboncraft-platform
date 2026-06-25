"""
arq task functions (consumer side, run by the queue-worker).

Each task is a THIN wrapper that re-parses the raw webhook payload and calls the
EXISTING, battle-tested in-process processing functions — so behaviour is identical
to the in-process path, just executed off the web request loop. The processing
functions already de-dupe (Redis + DB) and lock per-conversation, so arq's
at-least-once delivery is safe (a retried job is idempotent).
"""

import structlog

logger = structlog.get_logger(__name__)


async def ping_task(ctx) -> str:
    """Plumbing health check: proves enqueue -> worker execution works end-to-end."""
    import redis.asyncio as aioredis
    from app.core.config import settings
    r = aioredis.from_url(settings.redis_url)
    try:
        await r.set("cc:arq:ping", "ok", ex=60)
    finally:
        await r.aclose()
    logger.info("arq ping_task executed")
    return "pong"


async def process_whatsapp_webhook_task(ctx, body: dict) -> None:
    """Parse a WhatsApp webhook body and run the same processing as in-process."""
    from app.schemas.message import WhatsAppWebhookPayload
    from app.api.webhooks.whatsapp import (
        process_incoming_messages,
        process_payment_status_update,
    )

    payload = WhatsAppWebhookPayload.model_validate(body)
    message_pairs = payload.get_messages_with_phone_number_id()
    statuses = payload.get_statuses()

    if message_pairs:
        await process_incoming_messages(payload=payload, message_pairs=message_pairs)

    for s in (statuses or []):
        if getattr(s, "payment", None):
            await process_payment_status_update(s.payment.model_dump())


async def process_instagram_webhook_task(ctx, events: list) -> None:
    """Run the same Instagram processing as in-process, off the request loop."""
    from app.api.webhooks.instagram import process_incoming_instagram_messages
    await process_incoming_instagram_messages(events=events)
