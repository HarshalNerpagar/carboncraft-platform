"""
CarbonCraft AI System - Auto-Greeting Service

Sends a deterministic first-touch greeting when a customer messages a channel that
has greeting_enabled. This is NOT AI — it's a static, per-channel template that
acknowledges the customer and sets expectations; a human still handles the
conversation (the greeting never clears needs_attention or marks the thread replied).

The decision to greet (and setting conversation.last_greeted_at) is made by the
webhook inside its row-locked transaction so concurrent messages can't double-greet;
this module only performs the delivery afterward.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.integrations.instagram_client import instagram_client_for
from app.integrations.whatsapp_client import whatsapp_client_for
from app.models import Channel, Conversation, Customer, MessageType, SenderType
from app.models.conversation import ConversationChannel
from app.services.whatsapp_service import WhatsAppService
from app.utils.phone import to_wa_send_number
from app.websocket.events import ConversationListUpdateEvent, NewMessageEvent
from app.websocket.manager import connection_manager

logger = structlog.get_logger(__name__)

# Don't auto-greet again within this window (dedup rapid messages / new session only).
GREETING_COOLDOWN = timedelta(hours=24)


def should_greet(channel: Channel, conversation: Conversation, now: datetime) -> bool:
    """
    Decide whether to auto-greet. Call this inside the conversation's locked txn.

    Greet only when: the channel has greeting enabled + text, no human has replied
    yet (don't interrupt a real conversation), and we haven't greeted within the
    cooldown.
    """
    if not channel.greeting_enabled or not channel.greeting_message:
        return False
    if conversation.last_agent_reply_at is not None:
        return False
    if conversation.last_greeted_at is not None and (now - conversation.last_greeted_at) < GREETING_COOLDOWN:
        return False
    return True


async def send_greeting(conversation_id: UUID, channel_id: UUID, customer_id: UUID) -> None:
    """
    Deliver the greeting on the conversation's channel and record it in the inbox.

    Best-effort: any failure is logged and swallowed so it never affects inbound
    message processing. Assumes the caller already committed last_greeted_at.
    """
    try:
        async with async_session_maker() as db:
            channel = (await db.execute(select(Channel).where(Channel.id == channel_id))).scalar_one_or_none()
            customer = (await db.execute(select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
            conversation = (
                await db.execute(select(Conversation).where(Conversation.id == conversation_id))
            ).scalar_one_or_none()
            if not channel or not customer or not conversation or not channel.greeting_message:
                return

            text = channel.greeting_message
            wa_message_id: Optional[str] = None
            ig_message_id: Optional[str] = None

            if channel.channel_type == ConversationChannel.INSTAGRAM:
                if not customer.instagram_id:
                    return
                resp = await instagram_client_for(channel).send_text_message(
                    to_igsid=customer.instagram_id, message=text
                )
                ig_message_id = resp.get("message_id") or resp.get("mid")
            else:
                phone = to_wa_send_number(customer.phone or "")
                if not phone:
                    return
                resp = await whatsapp_client_for(channel).send_text_message(to=phone, message=text)
                wa_message_id = resp.get("messages", [{}])[0].get("id")

            # Record the greeting in the thread. sender_type=AGENT, but we do NOT set
            # last_agent_reply_at — it stays an automated message and the conversation
            # remains needs_attention for a human.
            service = WhatsAppService()
            msg = await service.save_message(
                db=db,
                conversation_id=conversation.id,
                content=text,
                sender_type=SenderType.AGENT,
                message_type=MessageType.TEXT,
                whatsapp_message_id=wa_message_id,
                instagram_message_id=ig_message_id,
            )
            await db.commit()

            # Broadcast so the greeting appears live in the open conversation + list.
            try:
                ws_event = NewMessageEvent.create(
                    message_id=str(msg.id),
                    conversation_id=str(conversation.id),
                    customer_id=str(customer.id),
                    content=text,
                    message_type=MessageType.TEXT.value,
                    direction="outbound",
                    sender_name="Auto-greeting",
                    media_url=None,
                    created_at=msg.created_at.isoformat() if msg.created_at else None,
                    is_ai_generated=False,
                    delivery_status=msg.delivery_status,
                )
                list_event = ConversationListUpdateEvent.create(
                    conversation_id=str(conversation.id),
                    last_message_preview=text[:80],
                    last_message_at=msg.created_at.isoformat()
                    if msg.created_at
                    else datetime.now(timezone.utc).isoformat(),
                    direction="outbound",
                    sender_name="Auto-greeting",
                    is_ai_generated=False,
                )
                await connection_manager.broadcast_new_message(
                    conversation_id=conversation.id,
                    full_event=ws_event,
                    list_event=list_event,
                    assigned_agent_id=conversation.assigned_to_id,
                )
            except Exception as e:
                logger.warning("Failed to broadcast greeting", error=str(e))

            logger.info(
                "Auto-greeting sent",
                conversation_id=str(conversation.id),
                channel=channel.channel_type.value,
            )
    except Exception as e:
        logger.error("Failed to send auto-greeting", conversation_id=str(conversation_id), error=str(e))
