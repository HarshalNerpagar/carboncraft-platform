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


async def send_ig_whatsapp_redirect_task(ctx, conversation_id: str) -> None:
    """
    Deferred: send the 'Contact us on WhatsApp' card to an Instagram conversation a few
    minutes after the customer's DM, so they browse the greeting/catalogue first before
    being funnelled to WhatsApp. Scheduled by the IG webhook via `_defer_by`.

    Idempotent + safe under arq's at-least-once delivery: re-checks state at fire time and
    skips if already redirected within the cooldown, or if the 24h messaging window has
    closed. Sends regardless of whether an agent has replied (deliberate — all IG traffic
    is funnelled to WhatsApp).
    """
    from datetime import datetime, timedelta, timezone
    from uuid import UUID

    from sqlalchemy import select

    from app.core.config import settings
    from app.core.database import async_session_maker
    from app.integrations.instagram_client import instagram_client_for, InstagramAPIError
    from app.models import Brand, Channel, Conversation, Customer, Message
    from app.models.conversation import ConversationChannel
    from app.services.catalogue import (
        build_whatsapp_redirect_card,
        whatsapp_redirect_summary_text,
        whatsapp_redirect_url,
        CONTACT_WHATSAPP_ASPECT_RATIO,
    )
    from app.services.welcome_service import _log_and_broadcast
    from app.services.whatsapp_service import WhatsAppService

    conv_id = UUID(conversation_id)
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=24)
    cooldown = timedelta(seconds=settings.ig_whatsapp_redirect_cooldown_seconds)

    async with async_session_maker() as db:
        conv = (
            await db.execute(select(Conversation).where(Conversation.id == conv_id))
        ).scalar_one_or_none()
        if conv is None:
            return
        channel = (
            await db.execute(select(Channel).where(Channel.id == conv.channel_id))
        ).scalar_one_or_none()
        if channel is None or channel.channel_type != ConversationChannel.INSTAGRAM:
            return
        brand = (
            await db.execute(select(Brand).where(Brand.id == channel.brand_id))
        ).scalar_one_or_none()
        if brand is None or whatsapp_redirect_url(brand.slug) is None:
            return
        customer = (
            await db.execute(select(Customer).where(Customer.id == conv.customer_id))
        ).scalar_one_or_none()
        if customer is None or not customer.instagram_id:
            return

        # Messaging window: Instagram only allows sends within 24h of the last inbound.
        if conv.last_customer_message_at is None or conv.last_customer_message_at < window_start:
            logger.info("IG redirect skipped — outside messaging window", conversation_id=conversation_id)
            return

        # Idempotent: skip if a redirect already went out within the cooldown.
        marker = whatsapp_redirect_summary_text()
        recent = (
            await db.execute(
                select(Message.id)
                .where(
                    Message.conversation_id == conv_id,
                    Message.content == marker,
                    Message.created_at >= now - cooldown,
                )
                .limit(1)
            )
        ).first()
        if recent is not None:
            return

        elements = build_whatsapp_redirect_card(brand.slug)
        if not elements:
            return
        try:
            resp = await instagram_client_for(channel).send_generic_template(
                to_igsid=customer.instagram_id,
                elements=elements,
                image_aspect_ratio=CONTACT_WHATSAPP_ASPECT_RATIO,
            )
        except InstagramAPIError as e:
            logger.warning(
                "IG->WhatsApp redirect send failed",
                conversation_id=conversation_id, code=e.error_code, error=str(e),
            )
            return

        # Log to the thread + push live to the dashboard (same as first-touch).
        await _log_and_broadcast(
            db, WhatsAppService(), conv, customer, marker,
            ig_message_id=resp.get("message_id") or resp.get("mid"),
        )
        logger.info("IG->WhatsApp redirect sent", conversation_id=conversation_id, brand=brand.slug)
