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


async def send_card_details_request_task(ctx, order_id: str) -> None:
    """
    Deferred: a while after a SELF-TRANSFER order, send the approved
    'card_details_request' WhatsApp template (a tap-button to the card-details
    page) — but ONLY if the customer hasn't already submitted their engraving
    details. So on-site fillers are never pestered; only those who skipped it get
    the nudge. Self-transfer only (the studio reads done-for-you cards directly).

    Scheduled at order creation via `_defer_by`. At-most-once via a Redis guard so
    a retried job never double-sends.
    """
    from uuid import UUID

    import redis.asyncio as aioredis
    from sqlalchemy import select

    from app.core.config import settings
    from app.core.database import async_session_maker
    from app.models import Customer
    from app.models.order import Order, OrderStatus, ServiceType
    from app.api.website.deps import get_brand_whatsapp_channel
    from app.api.website.orders import _make_card_link_token
    from app.integrations.whatsapp_client import whatsapp_client_for
    from app.services.whatsapp_service import WhatsAppService

    async with async_session_maker() as db:
        order = (
            await db.execute(select(Order).where(Order.id == UUID(order_id)))
        ).scalar_one_or_none()
        if order is None:
            return
        # Only self-transfer, still pending, not in fulfilment.
        if order.service_type != ServiceType.DIY:
            return
        if order.card_details_submitted_at is not None:
            logger.info("card_details_request skipped — already submitted", order=order.order_number)
            return
        if order.status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED):
            return

        channel = await get_brand_whatsapp_channel(db, order.brand_id)
        if channel is None:
            return
        customer = (
            await db.execute(select(Customer).where(Customer.id == order.customer_id))
        ).scalar_one_or_none()
        phone = (customer.phone if customer else None) or order.shipping_phone
        if not phone:
            return
        digits = "".join(c for c in str(phone) if c.isdigit())
        if len(digits) == 10:  # stored 10-digit Indian number -> add country code
            digits = "91" + digits
        name = (customer.name if customer and customer.name else None) or order.shipping_name or "there"

        # At-most-once: claim the send before doing it so a retry can't double-send.
        r = aioredis.from_url(settings.redis_url)
        try:
            fresh = await r.set(f"cc:cardreq:sent:{order_id}", "1", nx=True, ex=86400)
        finally:
            await r.aclose()
        if not fresh:
            return

        token = _make_card_link_token(order.id)
        try:
            res = await whatsapp_client_for(channel).send_template_message(
                to=digits,
                template_name="card_details_request",
                language_code="en",
                components=[
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": name},
                            {"type": "text", "text": order.order_number},
                        ],
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [{"type": "text", "text": token}],
                    },
                ],
            )
            wamid = res.get("messages", [{}])[0].get("id") if res else None
            try:
                await WhatsAppService().log_outbound_message(
                    db,
                    content="📝 Card details request sent\n\n[Template: card_details_request]",
                    phone=digits,
                    whatsapp_message_id=wamid,
                    brand_id=order.brand_id,
                )
            except Exception:
                pass
            logger.info("card_details_request sent", order=order.order_number)
        except Exception as e:
            logger.warning("card_details_request send failed", order=order.order_number, error=str(e))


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
