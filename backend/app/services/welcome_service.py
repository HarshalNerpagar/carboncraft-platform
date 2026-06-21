"""
CarbonCraft AI System - First-touch Welcome Service

Decides and delivers the first-touch auto-response when a customer messages.
For **MetalExpress on Instagram** this is a deterministic CATALOGUE WELCOME — the
"How it works" card FIRST, then the product catalogue carousel — NOT AI. For every
other channel it falls back to the existing per-channel text greeting.

Like the greeting, each sent template is recorded in the inbox thread (so agents
see exactly what the customer received) but it NEVER marks the conversation as
agent-replied — a human still picks it up (needs_attention stays set). The decision
(and last_greeted_at) is made by the webhook inside its row-locked transaction so
concurrent messages can't double-send; this module only delivers afterward.
"""

from datetime import datetime, timezone
from uuid import UUID

import structlog
from sqlalchemy import select

from app.core.database import async_session_maker
from app.integrations.instagram_client import instagram_client_for
from app.models import Brand, Channel, Conversation, Customer, MessageType, SenderType
from app.models.conversation import ConversationChannel
from app.services.catalogue import (
    build_howitworks_card,
    build_metalexpress_elements,
    catalogue_summary_text,
    howitworks_summary_text,
    CATALOGUE_IMAGE_ASPECT_RATIO,
)
from app.services.greeting_service import (
    GREETING_COOLDOWN,
    send_greeting,
    should_greet as greeting_should_greet,
)
from app.services.whatsapp_service import WhatsAppService
from app.websocket.events import ConversationListUpdateEvent, NewMessageEvent
from app.websocket.manager import connection_manager

logger = structlog.get_logger(__name__)

# Brand (on Instagram) that gets the catalogue welcome instead of a text greeting.
CATALOGUE_WELCOME_BRAND_SLUG = "metalexpress"

# How the auto first-touch shows up as the sender in the inbox/list.
FIRST_TOUCH_SENDER = "Auto first-touch"


def is_catalogue_welcome(channel: Channel, brand) -> bool:
    """True for the channel(s) that should auto-send the catalogue welcome (ME on IG)."""
    return (
        brand is not None
        and brand.slug == CATALOGUE_WELCOME_BRAND_SLUG
        and channel.channel_type == ConversationChannel.INSTAGRAM
    )


def should_send_first_touch(channel: Channel, brand, conversation: Conversation, now: datetime) -> bool:
    """
    First-touch gate. Call inside the conversation's locked txn (caller sets
    last_greeted_at). Catalogue-welcome channels send the catalogue welcome;
    all others fall back to the existing text-greeting rules.

    `greeting_enabled` is the on/off switch for both paths; the 24h cooldown and
    "no agent has replied yet" guard apply to both.
    """
    if is_catalogue_welcome(channel, brand):
        if not channel.greeting_enabled:
            return False
        if conversation.last_agent_reply_at is not None:
            return False
        if conversation.last_greeted_at is not None and (now - conversation.last_greeted_at) < GREETING_COOLDOWN:
            return False
        return True
    return greeting_should_greet(channel, conversation, now)


async def _log_and_broadcast(db, service, conversation, customer, content: str, ig_message_id) -> None:
    """Record a sent template as an outbound summary line + push it live to the dashboard."""
    msg = await service.save_message(
        db=db,
        conversation_id=conversation.id,
        content=content,
        sender_type=SenderType.AGENT,  # outbound, but we do NOT set last_agent_reply_at
        message_type=MessageType.TEXT,
        instagram_message_id=ig_message_id,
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


async def send_first_touch(conversation_id: UUID, channel_id: UUID, customer_id: UUID) -> None:
    """
    Deliver the first-touch response: catalogue welcome for MetalExpress IG, else
    the existing per-channel text greeting. Best-effort — any failure is logged and
    swallowed so it never affects inbound message processing.
    """
    try:
        async with async_session_maker() as db:
            channel = (await db.execute(select(Channel).where(Channel.id == channel_id))).scalar_one_or_none()
            if channel is None:
                return
            brand = (await db.execute(select(Brand).where(Brand.id == channel.brand_id))).scalar_one_or_none()

            # Non-catalogue channels keep the existing text greeting.
            if not is_catalogue_welcome(channel, brand):
                await send_greeting(conversation_id, channel_id, customer_id)
                return

            customer = (await db.execute(select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
            conversation = (
                await db.execute(select(Conversation).where(Conversation.id == conversation_id))
            ).scalar_one_or_none()
            if customer is None or conversation is None or not customer.instagram_id:
                return

            client = instagram_client_for(channel)
            service = WhatsAppService()
            igsid = customer.instagram_id

            # 1) "How it works" FIRST.
            try:
                resp = await client.send_generic_template(
                    to_igsid=igsid,
                    elements=build_howitworks_card(),
                    image_aspect_ratio=CATALOGUE_IMAGE_ASPECT_RATIO,
                )
                await _log_and_broadcast(
                    db, service, conversation, customer,
                    howitworks_summary_text(), resp.get("message_id") or resp.get("mid"),
                )
            except Exception as e:
                logger.error("First-touch how-it-works failed", conversation_id=str(conversation_id), error=str(e))

            # 2) Catalogue AFTER.
            try:
                resp = await client.send_generic_template(
                    to_igsid=igsid,
                    elements=build_metalexpress_elements(),
                    image_aspect_ratio=CATALOGUE_IMAGE_ASPECT_RATIO,
                )
                await _log_and_broadcast(
                    db, service, conversation, customer,
                    catalogue_summary_text(), resp.get("message_id") or resp.get("mid"),
                )
            except Exception as e:
                logger.error("First-touch catalogue failed", conversation_id=str(conversation_id), error=str(e))

            logger.info("First-touch catalogue welcome sent", conversation_id=str(conversation_id))
    except Exception as e:
        logger.error("Failed to send first-touch", conversation_id=str(conversation_id), error=str(e))
