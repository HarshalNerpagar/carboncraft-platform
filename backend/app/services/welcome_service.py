"""
CarbonCraft AI System - First-touch Welcome Service

Decides and delivers the first-touch auto-response when a customer messages — a
deterministic CATALOGUE WELCOME ("How it works" FIRST, then the catalogue), NOT AI:
  - Instagram: a generic-template carousel (How It Works card + 5-design carousel).
    Enabled per brand via IG_WELCOME_BRAND_SLUGS (currently MetalExpress).
  - WhatsApp: free in-window CTA-URL cards (process, catalogue, then any additional
    brand-specific cards). No paid templates. Enabled per brand via the
    catalogue.WA_WELCOME registry (currently MetalExpress + CarbonCraft).
Every other channel falls back to the existing per-channel text greeting.

Each sent template is recorded in the inbox thread (so agents see exactly what the
customer received) but it NEVER marks the conversation as agent-replied — a human
still picks it up (needs_attention stays set). The decision (and last_greeted_at) is
made by the webhook inside its row-locked transaction so concurrent messages can't
double-send; this module only delivers afterward.
"""

from datetime import datetime, timezone
from uuid import UUID

import structlog
from sqlalchemy import select

from app.core.database import async_session_maker
from app.integrations.instagram_client import instagram_client_for
from app.integrations.whatsapp_client import whatsapp_client_for
from app.models import Brand, Channel, Conversation, Customer, MessageType, SenderType
from app.models.conversation import ConversationChannel
from app.services.catalogue import (
    build_carboncraft_elements,
    build_carboncraft_howitworks_card,
    build_howitworks_card,
    build_metalexpress_elements,
    carboncraft_catalogue_summary_text,
    catalogue_summary_text,
    howitworks_summary_text,
    wa_welcome_for,
    CATALOGUE_IMAGE_ASPECT_RATIO,
)
from app.services.greeting_service import (
    GREETING_COOLDOWN,
    send_greeting,
    should_greet as greeting_should_greet,
)
from app.services import ig_send_guard
from app.services.whatsapp_service import WhatsAppService
from app.utils.phone import to_wa_send_number
from app.websocket.events import ConversationListUpdateEvent, NewMessageEvent
from app.websocket.manager import connection_manager

logger = structlog.get_logger(__name__)

# Brands whose Instagram first-touch is the catalogue carousel (How It Works +
# designs). WhatsApp brands are driven by the catalogue.WA_WELCOME registry instead.
IG_WELCOME_BRAND_SLUGS = {"metalexpress", "carboncraft"}

# How the auto first-touch shows up as the sender in the inbox/list.
FIRST_TOUCH_SENDER = "Auto first-touch"


def is_ig_catalogue_welcome(channel: Channel, brand) -> bool:
    return (
        brand is not None
        and channel.channel_type == ConversationChannel.INSTAGRAM
        and brand.slug in IG_WELCOME_BRAND_SLUGS
    )


def is_wa_catalogue_welcome(channel: Channel, brand) -> bool:
    return (
        brand is not None
        and channel.channel_type == ConversationChannel.WHATSAPP
        and wa_welcome_for(brand.slug) is not None
    )


def _is_catalogue_welcome(channel: Channel, brand) -> bool:
    return is_ig_catalogue_welcome(channel, brand) or is_wa_catalogue_welcome(channel, brand)


def should_send_first_touch(channel: Channel, brand, conversation: Conversation, now: datetime) -> bool:
    """
    First-touch gate. Call inside the conversation's locked txn (caller sets
    last_greeted_at). Catalogue-welcome channels (ME on IG/WhatsApp) send the
    catalogue welcome; all others fall back to the existing text-greeting rules.

    `greeting_enabled` is the on/off switch for both paths; the 24h cooldown and
    "no agent has replied yet" guard apply to both.
    """
    if _is_catalogue_welcome(channel, brand):
        if not channel.greeting_enabled:
            return False
        if conversation.last_agent_reply_at is not None:
            return False
        if conversation.last_greeted_at is not None and (now - conversation.last_greeted_at) < GREETING_COOLDOWN:
            return False
        return True
    return greeting_should_greet(channel, conversation, now)


async def _log_and_broadcast(
    db, service, conversation, customer, content: str, *, ig_message_id=None, wa_message_id=None
) -> None:
    """Record a sent template as an outbound summary line + push it live to the dashboard."""
    msg = await service.save_message(
        db=db,
        conversation_id=conversation.id,
        content=content,
        sender_type=SenderType.AGENT,  # outbound, but we do NOT set last_agent_reply_at
        message_type=MessageType.TEXT,
        instagram_message_id=ig_message_id,
        whatsapp_message_id=wa_message_id,
    )
    await db.commit()
    try:
        ws_event = NewMessageEvent.create(
            message_id=str(msg.id),
            conversation_id=str(conversation.id),
            customer_id=str(customer.id),
            content=content,
            message_type=MessageType.TEXT.value,
            direction="outbound",
            sender_name=FIRST_TOUCH_SENDER,
            media_url=None,
            created_at=msg.created_at.isoformat() if msg.created_at else None,
            is_ai_generated=False,
            delivery_status=msg.delivery_status,
        )
        list_event = ConversationListUpdateEvent.create(
            conversation_id=str(conversation.id),
            last_message_preview=content[:80],
            last_message_at=msg.created_at.isoformat() if msg.created_at else datetime.now(timezone.utc).isoformat(),
            direction="outbound",
            sender_name=FIRST_TOUCH_SENDER,
            is_ai_generated=False,
        )
        await connection_manager.broadcast_new_message(
            conversation_id=conversation.id,
            full_event=ws_event,
            list_event=list_event,
            assigned_agent_id=conversation.assigned_to_id,
        )
    except Exception as e:
        logger.warning("Failed to broadcast first-touch summary", error=str(e))


async def _send_ig_welcome(db, service, channel, customer, conversation, brand) -> None:
    """Instagram: How It Works card, then the catalogue carousel (per brand)."""
    client = instagram_client_for(channel)
    igsid = customer.instagram_id
    if brand.slug == "carboncraft":
        hiw_elements = build_carboncraft_howitworks_card()
        cat_elements = build_carboncraft_elements()
        cat_summary = carboncraft_catalogue_summary_text()
    else:  # metalexpress
        hiw_elements = build_howitworks_card()
        cat_elements = build_metalexpress_elements()
        cat_summary = catalogue_summary_text()
    try:
        resp = await client.send_generic_template(
            to_igsid=igsid, elements=hiw_elements, image_aspect_ratio=CATALOGUE_IMAGE_ASPECT_RATIO,
        )
        await _log_and_broadcast(db, service, conversation, customer, howitworks_summary_text(),
                                 ig_message_id=resp.get("message_id") or resp.get("mid"))
    except Exception as e:
        logger.error("First-touch how-it-works failed (IG)", conversation_id=str(conversation.id), error=str(e))
        await ig_send_guard.note_send_error(channel.id, e)
        return  # account-block or hard failure — don't immediately fire the 2nd card
    try:
        resp = await client.send_generic_template(
            to_igsid=igsid, elements=cat_elements, image_aspect_ratio=CATALOGUE_IMAGE_ASPECT_RATIO,
        )
        await _log_and_broadcast(db, service, conversation, customer, cat_summary,
                                 ig_message_id=resp.get("message_id") or resp.get("mid"))
    except Exception as e:
        logger.error("First-touch catalogue failed (IG)", conversation_id=str(conversation.id), error=str(e))
        await ig_send_guard.note_send_error(channel.id, e)


async def _send_wa_welcome(db, service, channel, customer, conversation, brand) -> None:
    """Send the brand's process, catalogue and optional additional cards in order.

    All cards use the conversation's sending channel and are logged individually.
    These are free CTA-URL messages within the 24h window, not paid templates.
    """
    cfg = wa_welcome_for(brand.slug)
    if cfg is None:
        return
    client = whatsapp_client_for(channel)
    phone = to_wa_send_number(customer.phone or "")
    if not phone:
        return
    if brand.slug == "carboncraft":
        from app.services.greeting_sequence import sequence_enabled, start_sequence
        if await sequence_enabled():
            await start_sequence(db, service, channel, customer, conversation, brand)
            return
    try:
        resp = await client.send_cta_url(
            to=phone, body_text=cfg.hiw_body, button_text=cfg.hiw_button,
            url=cfg.hiw_url, header_image_url=cfg.hiw_image_url,
            footer_text=cfg.hiw_footer,
        )
        await _log_and_broadcast(db, service, conversation, customer, cfg.hiw_summary,
                                 wa_message_id=(resp.get("messages") or [{}])[0].get("id"))
    except Exception as e:
        logger.error("First-touch how-it-works failed (WA)", conversation_id=str(conversation.id), error=str(e))
    try:
        resp = await client.send_cta_url(
            to=phone, body_text=cfg.cat_body, button_text=cfg.cat_button,
            url=cfg.cat_url, header_image_url=cfg.cat_image_url,
        )
        await _log_and_broadcast(db, service, conversation, customer, cfg.cat_summary,
                                 wa_message_id=(resp.get("messages") or [{}])[0].get("id"))
    except Exception as e:
        logger.error("First-touch catalogue failed (WA)", conversation_id=str(conversation.id), error=str(e))
    for card in cfg.extra_cards:
        try:
            resp = await client.send_cta_url(
                to=phone, body_text=card.body, button_text=card.button,
                url=card.url, header_image_url=card.image_url,
            )
            await _log_and_broadcast(db, service, conversation, customer, card.summary,
                                     wa_message_id=(resp.get("messages") or [{}])[0].get("id"))
        except Exception as e:
            logger.error("First-touch additional card failed (WA)",
                         conversation_id=str(conversation.id), card=card.summary, error=str(e))


async def send_first_touch(conversation_id: UUID, channel_id: UUID, customer_id: UUID) -> None:
    """
    Deliver the first-touch response: catalogue welcome for MetalExpress IG/WhatsApp,
    else the existing per-channel text greeting. Best-effort — any failure is logged
    and swallowed so it never affects inbound message processing.
    """
    try:
        async with async_session_maker() as db:
            channel = (await db.execute(select(Channel).where(Channel.id == channel_id))).scalar_one_or_none()
            if channel is None:
                return
            if channel.channel_type == ConversationChannel.INSTAGRAM and await ig_send_guard.is_blocked(channel.id):
                logger.warning(
                    "First-touch skipped — automated IG sends paused (account block)",
                    conversation_id=str(conversation_id), channel_id=str(channel.id),
                )
                return
            brand = (await db.execute(select(Brand).where(Brand.id == channel.brand_id))).scalar_one_or_none()

            # Non-catalogue channels keep the existing text greeting.
            if not _is_catalogue_welcome(channel, brand):
                await send_greeting(conversation_id, channel_id, customer_id)
                return

            customer = (await db.execute(select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
            conversation = (
                await db.execute(select(Conversation).where(Conversation.id == conversation_id))
            ).scalar_one_or_none()
            if customer is None or conversation is None:
                return

            service = WhatsAppService()
            if is_ig_catalogue_welcome(channel, brand):
                if not customer.instagram_id:
                    return
                await _send_ig_welcome(db, service, channel, customer, conversation, brand)
            else:  # WhatsApp catalogue welcome
                if not customer.phone:
                    return
                await _send_wa_welcome(db, service, channel, customer, conversation, brand)

            logger.info("First-touch welcome sent",
                        conversation_id=str(conversation_id), channel=channel.channel_type.value)
    except Exception as e:
        logger.error("Failed to send first-touch", conversation_id=str(conversation_id), error=str(e))


async def maybe_schedule_wa_redirect(conversation_id, channel_type: str, brand_slug) -> None:
    """
    Schedule the deferred "Contact us on WhatsApp" redirect for a new Instagram DM.

    The greeting/first-touch is unaffected; this is an INDEPENDENT, delayed nudge so the
    customer browses the catalogue first, then is funnelled to WhatsApp. Enabled for both
    brands that have a WhatsApp number (CarbonCraft + MetalExpress) — it does NOT depend on
    greeting_enabled, so CarbonCraft (greeting off) still gets it.

    Best-effort — never breaks inbound processing:
      - a Redis NX key throttles to at most once per cooldown per conversation,
      - the deferred job's `_job_id` dedups concurrent messages within the delay window,
      - the task itself re-checks idempotency (redirect marker + messaging window) at fire
        time, so arq's at-least-once delivery can't double-send.

    Takes primitives (not ORM objects) because the caller invokes it AFTER commit.
    """
    from app.core.config import settings
    from app.services.catalogue import whatsapp_redirect_url

    if not settings.ig_whatsapp_redirect_enabled:
        return
    if channel_type != ConversationChannel.INSTAGRAM.value:
        return
    if not brand_slug or whatsapp_redirect_url(brand_slug) is None:
        return

    try:
        from app.queue.client import enqueue, get_arq_pool

        pool = await get_arq_pool()
        key = f"cc:waredir:sched:{conversation_id}"
        # Throttle: schedule at most once per cooldown per conversation.
        scheduled = await pool.set(key, "1", nx=True, ex=settings.ig_whatsapp_redirect_cooldown_seconds)
        if not scheduled:
            return
        try:
            await enqueue(
                "send_ig_whatsapp_redirect_task",
                str(conversation_id),
                _defer_by=settings.ig_whatsapp_redirect_delay_seconds,
                _job_id=f"waredir:{conversation_id}",
            )
        except Exception:
            await pool.delete(key)  # release the throttle so a later message can reschedule
            raise
        logger.info(
            "Scheduled IG->WhatsApp redirect",
            conversation_id=str(conversation_id), brand=brand_slug,
            delay_s=settings.ig_whatsapp_redirect_delay_seconds,
        )
    except Exception as e:
        logger.warning(
            "Failed to schedule IG->WhatsApp redirect",
            conversation_id=str(conversation_id), error=str(e),
        )
