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


async def continue_verified_payment_task(ctx, payment_id: str):
    from uuid import UUID
    from app.core.database import async_session_maker
    from app.services.order_payment_continuation import process
    async with async_session_maker() as db:
        await process(db, UUID(payment_id))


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


async def process_whatsapp_webhook_task(ctx, body: dict | None, receipt_id: str | None = None) -> None:
    """Database receipt is authoritative; Redis is a wake-up mechanism."""
    import asyncio
    from arq import Retry
    from app.services import whatsapp_webhook_inbox as inbox
    receipt_id = receipt_id or await inbox.receive(body)
    claimed = await inbox.claim(receipt_id)
    if claimed is None:
        return
    claimed_body, attempt = claimed
    try:
        # Bound in-process fallback too, so its lease cannot outlive processing.
        async with asyncio.timeout(170):
            await _process_whatsapp_webhook_body(ctx, claimed_body)
    except Exception as exc:
        await inbox.finish(receipt_id, error=exc, attempt=attempt)
        raise Retry(defer=30 * max(1, ctx.get("job_try", 1))) from exc
    await inbox.finish(receipt_id, attempt=attempt)


async def _process_whatsapp_webhook_body(ctx, body: dict) -> None:
    """Parse a WhatsApp webhook body and run the same processing as in-process."""
    from app.schemas.message import WhatsAppWebhookPayload
    from app.api.webhooks.whatsapp import (
        process_incoming_messages,
        process_payment_status_update,
    )
    from app.services.message_status_service import process_message_statuses

    payload = WhatsAppWebhookPayload.model_validate(body)
    message_pairs = payload.get_messages_with_phone_number_id()
    statuses = payload.get_statuses()

    if message_pairs:
        await process_incoming_messages(payload=payload, message_pairs=message_pairs)

    if statuses:
        from app.services.order_payment_continuation import PREFIX, record_receipt
        from app.core.database import async_session_maker
        from app.models import Channel
        from sqlalchemy import select
        for receipt, phone_id in payload.get_statuses_with_phone_number_id():
            if isinstance(receipt.biz_opaque_callback_data,str) and receipt.biz_opaque_callback_data.startswith(PREFIX):
                async with async_session_maker() as db:
                    channel_id = await db.scalar(select(Channel.id).where(Channel.phone_number_id==phone_id))
                    await record_receipt(db,receipt.id,receipt.status,
                        opaque=receipt.biz_opaque_callback_data,channel_id=channel_id)
        # Delivery receipts (delivered/read/failed) -> ticks on stored messages.
        # Idempotent (first receipt wins), so arq's at-least-once delivery is safe.
        grouped = {}
        for receipt, phone_id in payload.get_statuses_with_phone_number_id():
            grouped.setdefault(phone_id, []).append(receipt)
        for phone_id, receipts in grouped.items():
            await process_message_statuses(receipts, phone_number_id=phone_id)

    for s, payment_phone_id in payload.get_statuses_with_phone_number_id():
        if getattr(s, "payment", None):
            try:
                await process_payment_status_update(s.payment.model_dump(), payment_phone_id)
            except Exception:
                from arq import Retry
                attempt = ctx.get("job_try", 1)
                if attempt >= 3:
                    raise
                # Replayed receipts are safe; do not silently lose accounting
                # on a transient database failure after accepting the webhook.
                raise Retry(defer=30 * attempt)


async def process_instagram_webhook_task(ctx, events: list) -> None:
    """Legacy: drains jobs queued before durable Instagram receipts existed."""
    from app.api.webhooks.instagram import process_incoming_instagram_messages
    await process_incoming_instagram_messages(events=events)


async def process_instagram_receipt_task(ctx, receipt_id: str) -> None:
    """Database receipt is authoritative; Redis is a wake-up mechanism."""
    import asyncio
    from arq import Retry
    from app.services import instagram_webhook_inbox as inbox
    from app.api.webhooks.instagram import process_instagram_body
    claimed = await inbox.claim(receipt_id)
    if claimed is None:
        return
    body, attempt = claimed
    try:
        # Bound in-process fallback too, so its lease cannot outlive processing.
        async with asyncio.timeout(170):
            await process_instagram_body(body)
    except Exception as exc:
        await inbox.finish(receipt_id, error=exc, attempt=attempt)
        if not ctx:
            return  # in-process fallback: the recovery cron retries the receipt
        raise Retry(defer=30 * max(1, ctx.get("job_try", 1))) from exc
    await inbox.finish(receipt_id, attempt=attempt)


async def process_logistics_tracking_task(ctx, body: dict, verified: bool = False) -> None:
    """Apply a Shiprocket tracking event off the request loop (idempotent)."""
    from app.core.database import async_session_maker
    from app.services.shipment_service import ShipmentService

    async with async_session_maker() as db:
        if verified:
            from app.services.shiprocket_pickup_service import apply_tracking
            if await apply_tracking(db, body):
                return
        await ShipmentService(db).apply_tracking_update(body)


async def send_shipment_tracking_task(ctx, shipment_id: str) -> None:
    """
    Deferred: WhatsApp the customer their courier tracking link once a shipment has
    an AWB, so they self-serve tracking instead of asking an agent. Brand-routed
    (sends from the order's own brand WhatsApp number), non-blocking, and
    at-most-once per shipment (Redis guard survives arq retries / re-fulfils).
    """
    from uuid import UUID

    import redis.asyncio as aioredis
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.api.website.deps import get_brand_whatsapp_channel
    from app.core.config import settings
    from app.core.database import async_session_maker
    from app.integrations.whatsapp_client import WhatsAppAPIError, whatsapp_client_for
    from app.models.conversation import ConversationChannel
    from app.models.order import Order
    from app.models.shipment import Shipment
    from app.services.whatsapp_service import WhatsAppService

    if not settings.shipment_tracking_whatsapp_enabled:
        return

    async with async_session_maker() as db:
        shipment = (
            await db.execute(
                select(Shipment)
                .options(selectinload(Shipment.orders).selectinload(Order.customer))
                .where(Shipment.id == UUID(shipment_id))
            )
        ).scalar_one_or_none()
        if shipment is None or not shipment.awb_code:
            return

        orders = list(shipment.orders or [])
        cust = next((o.customer for o in orders if o.customer), None)
        phone = (cust.phone if cust else None) or shipment.ship_to_phone
        from app.utils.phone import normalize_phone_for_db, to_wa_send_number
        if not phone:
            logger.warning("tracking notify: no usable phone", shipment=shipment.shipment_number)
            return
        digits = to_wa_send_number(normalize_phone_for_db(phone))

        channel = await get_brand_whatsapp_channel(db, shipment.brand_id)
        if channel is None:
            logger.warning("tracking notify: no WhatsApp channel", brand_id=str(shipment.brand_id))
            return

        r = aioredis.from_url(settings.redis_url)
        try:
            guard = f"cc:tracking_sent:{shipment.id}"
            if not await r.set(guard, "1", nx=True, ex=14 * 24 * 3600):
                return  # already sent for this shipment

            name = (cust.name if cust else None) or shipment.ship_to_name or "there"
            # One parcel = one message; reference the order number when single, else the shipment.
            ref = orders[0].order_number if (len(orders) == 1 and orders[0].order_number) else shipment.shipment_number
            try:
                res = await whatsapp_client_for(channel).send_template_message(
                    to=digits,
                    template_name=settings.shipment_tracking_template_name,
                    language_code="en_US",
                    components=[
                        {"type": "body", "parameters": [
                            {"type": "text", "text": name},
                            {"type": "text", "text": ref},
                        ]},
                        {"type": "button", "sub_type": "url", "index": "0",
                         "parameters": [{"type": "text", "text": shipment.awb_code}]},
                    ],
                )
            except WhatsAppAPIError as e:
                await r.delete(guard)  # let a retry re-send on transient failure
                logger.error("tracking notify send failed", shipment=shipment.shipment_number,
                             code=e.error_code, error=str(e))
                return

            await WhatsAppService().log_outbound_message(
                db,
                content=f"📦 {ref} shipped — track: {settings.shipment_tracking_url_base}{shipment.awb_code}",
                customer_id=cust.id if cust else None,
                phone=None if cust else digits,
                whatsapp_message_id=(res.get("messages", [{}])[0].get("id") if res else None),
                brand_id=shipment.brand_id,
                channel_type=ConversationChannel.WHATSAPP,
                commit=False,
            )
            await db.commit()
            logger.info("tracking notification sent", shipment=shipment.shipment_number)
        finally:
            await r.aclose()


async def send_card_details_request_task(ctx, order_id: str) -> None:
    """Recheck the paid order after the checkout grace period before requesting details."""
    from uuid import UUID

    from arq import Retry
    from sqlalchemy import select

    from app.core.database import async_session_maker
    from app.models.brand import Brand
    from app.models.order import Order
    from app.api.website.orders import needs_card_details_request, send_card_details_link

    async with async_session_maker() as db:
        order = (
            await db.execute(select(Order).where(Order.id == UUID(order_id)))
        ).scalar_one_or_none()
        if order is None:
            return
        brand_slug = (
            await db.execute(select(Brand.slug).where(Brand.id == order.brand_id))
        ).scalar_one_or_none()
        if not needs_card_details_request(order, brand_slug=brand_slug):
            return
        try:
            await send_card_details_link(db, order, raise_on_failure=True)
        except Exception:
            attempt = ctx.get("job_try", 1)
            if attempt >= 3:
                raise
            raise Retry(defer=60 * attempt)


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
    from app.services import ig_send_guard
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
        if await ig_send_guard.is_blocked(channel.id):
            logger.warning(
                "IG redirect skipped — automated IG sends paused (account block)",
                conversation_id=conversation_id, channel_id=str(channel.id),
            )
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
            await ig_send_guard.note_send_error(channel.id, e)
            return

        # Log to the thread + push live to the dashboard (same as first-touch).
        await _log_and_broadcast(
            db, WhatsAppService(), conv, customer, marker,
            ig_message_id=resp.get("message_id") or resp.get("mid"),
        )
        logger.info("IG->WhatsApp redirect sent", conversation_id=conversation_id, brand=brand.slug)
