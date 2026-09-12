"""
CarbonCraft AI System - WhatsApp Service

Service layer for WhatsApp message processing and customer management.
"""

from typing import Any, Dict, Optional, Tuple
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Channel,
    Conversation,
    ConversationChannel,
    ConversationStatus,
    Customer,
    CustomerSource,
    Message,
    MessageType,
    SenderType,
)
from app.schemas.message import WhatsAppMessage
from app.utils.phone import is_indian_mobile, normalize_phone_for_db

logger = structlog.get_logger(__name__)


class WhatsAppService:
    """Service for handling WhatsApp message operations."""

    def parse_incoming_message(self, message: WhatsAppMessage) -> Dict[str, Any]:
        """
        Parse incoming WhatsApp message and extract content.

        Args:
            message: WhatsAppMessage object from webhook

        Returns:
            Dictionary with parsed message data:
            - content: Message text or media caption
            - message_type: MessageType enum value
            - media_id: Media ID if applicable
            - whatsapp_message_id: Original message ID
        """
        content = ""
        message_type = MessageType.TEXT
        media_id = None

        if message.type == "text" and message.text:
            content = message.text.body
            message_type = MessageType.TEXT

        elif message.type == "image" and message.image:
            content = message.image.caption or "[Image]"
            message_type = MessageType.IMAGE
            media_id = message.image.id

        elif message.type == "audio" and message.audio:
            content = "[Audio message]"
            message_type = MessageType.AUDIO
            media_id = message.audio.id

        elif message.type == "video" and message.video:
            content = message.video.caption or "[Video message]"
            message_type = MessageType.VIDEO
            media_id = message.video.id

        elif message.type == "document" and message.document:
            content = message.document.caption or f"[Document: {message.document.filename or 'file'}]"
            message_type = MessageType.DOCUMENT
            media_id = message.document.id

        elif message.type == "sticker":
            content = "[Sticker]"
            message_type = MessageType.STICKER

        elif message.type == "location":
            content = "[Location shared]"
            message_type = MessageType.LOCATION

        elif message.type == "reaction":
            # Reactions should NOT trigger AI responses or create new messages
            # Instead, return reaction data so it can be processed separately
            if message.reaction:
                logger.info(
                    "Reaction message received",
                    reacted_message_id=message.reaction.message_id,
                    emoji=message.reaction.emoji,
                )
                return {
                    "is_reaction": True,
                    "reacted_message_id": message.reaction.message_id,
                    "emoji": message.reaction.emoji,
                }
            logger.warning("Reaction message without reaction payload")
            return None

        else:
            content = f"[Unsupported message type: {message.type}]"
            message_type = MessageType.TEXT
            logger.warning("Unsupported message type", message_type=message.type)

        return {
            "content": content,
            "message_type": message_type,
            "media_id": media_id,
            "whatsapp_message_id": message.id,
            "timestamp": message.timestamp,
        }

    async def get_or_create_customer(
        self,
        db: AsyncSession,
        phone: str,
        name: Optional[str] = None,
    ) -> Tuple[Customer, bool]:
        """
        Get existing customer by phone or create new one.

        Args:
            db: Database session
            phone: Customer phone number
            name: Optional customer name from WhatsApp profile

        Returns:
            Tuple of (Customer model instance, is_new_customer: bool)
        """
        # Normalize phone number to consistent 10-digit Indian format
        normalized_phone = self._normalize_indian_phone(phone)

        # Try to find existing customer with normalized phone
        result = await db.execute(
            select(Customer).where(Customer.phone == normalized_phone)
        )
        customer = result.scalar_one_or_none()

        # If not found, also try searching with alternative formats
        # This handles legacy data that may have been stored differently
        if not customer:
            # Try with 91 prefix
            result = await db.execute(
                select(Customer).where(Customer.phone == f"91{normalized_phone}")
            )
            customer = result.scalar_one_or_none()

            # If found with wrong format, update to normalized format
            if customer:
                logger.info(
                    "Found customer with legacy phone format, normalizing",
                    old_phone=customer.phone,
                    new_phone=normalized_phone,
                )
                customer.phone = normalized_phone
                await db.commit()

        # Legacy mangled rows: the old normalizer truncated foreign numbers to
        # their last 10 digits, so this person's history may live under that
        # truncated phone. Heal the row to the full number — but only when the
        # stored value cannot be a real Indian mobile, so a digit coincidence
        # can never hijack an Indian customer's row. (Indian-looking truncations
        # are repaired from message wamids by scripts/fix_foreign_phone_numbers.py.)
        if not customer and len(normalized_phone) > 10:
            truncated = normalized_phone[-10:]
            if not is_indian_mobile(truncated):
                result = await db.execute(
                    select(Customer).where(Customer.phone == truncated)
                )
                customer = result.scalar_one_or_none()
                if customer:
                    logger.info(
                        "Healing legacy truncated foreign phone",
                        old_phone=truncated,
                        new_phone=normalized_phone,
                        customer_id=str(customer.id),
                    )
                    customer.phone = normalized_phone
                    await db.commit()

        if customer:
            # Update name if provided and not already set
            if name and not customer.name:
                customer.name = name
                await db.commit()
                logger.info(
                    "Updated customer name",
                    customer_id=str(customer.id),
                    name=name,
                )
            return customer, False  # Existing customer

        # Create new customer with normalized phone.
        # Guard against the create-create race: when the same brand-new person
        # messages two brand numbers near-simultaneously, both workers can reach
        # here and try to INSERT the same phone. The unique constraint lets exactly
        # one win; the loser re-reads the now-existing row instead of failing.
        customer = Customer(
            phone=normalized_phone,
            name=name,
            source=CustomerSource.WHATSAPP,
        )
        db.add(customer)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            result = await db.execute(
                select(Customer).where(Customer.phone == normalized_phone)
            )
            existing = result.scalar_one_or_none()
            if existing is None:
                # Conflict on something other than phone — surface it.
                raise
            logger.info(
                "Customer create raced; using existing row",
                customer_id=str(existing.id),
                phone=normalized_phone,
            )
            if name and not existing.name:
                existing.name = name
                await db.commit()
            return existing, False
        await db.refresh(customer)

        logger.info(
            "Created new customer",
            customer_id=str(customer.id),
            phone=normalized_phone,
            name=name,
        )

        return customer, True  # New customer

    async def get_or_create_customer_by_instagram(
        self,
        db: AsyncSession,
        igsid: str,
        username: Optional[str] = None,
    ) -> Tuple[Customer, bool]:
        """
        Get or create a customer keyed by Instagram-scoped ID (IGSID).

        Separate from the phone-based path: Instagram users have no phone. The
        same create-create race guard as get_or_create_customer applies (the
        unique instagram_id constraint lets exactly one writer win).
        """
        result = await db.execute(
            select(Customer).where(Customer.instagram_id == igsid)
        )
        customer = result.scalar_one_or_none()
        if customer:
            if username and not customer.instagram_username:
                customer.instagram_username = username
                if not customer.name:
                    customer.name = username
                await db.commit()
            return customer, False

        customer = Customer(
            instagram_id=igsid,
            instagram_username=username,
            name=username,
            source=CustomerSource.INSTAGRAM,
        )
        db.add(customer)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            existing = (
                await db.execute(select(Customer).where(Customer.instagram_id == igsid))
            ).scalar_one_or_none()
            if existing is None:
                raise
            return existing, False
        await db.refresh(customer)
        logger.info("Created new Instagram customer", customer_id=str(customer.id), igsid=igsid[-6:])
        return customer, True

    def _normalize_indian_phone(self, phone: str) -> str:
        """
        Normalize a raw phone number / wa_id to the storage format.

        Indian numbers are stored as 10 digits; non-Indian numbers keep
        their full international form. See app.utils.phone for the rules.
        """
        return normalize_phone_for_db(phone)

    async def get_channel_by_phone_number_id(
        self,
        db: AsyncSession,
        phone_number_id: str,
    ) -> Optional[Channel]:
        """
        Resolve the connected account (Channel) an inbound webhook arrived on.

        Returns None if no active channel matches — the caller MUST treat this as
        a fail-closed condition (drop the message, alert) rather than guessing a
        brand, to avoid misattributing a customer to the wrong business.
        """
        result = await db.execute(
            select(Channel).where(
                Channel.phone_number_id == phone_number_id,
                Channel.is_active.is_(True),
            )
        )
        return result.scalar_one_or_none()

    async def get_or_create_conversation(
        self,
        db: AsyncSession,
        customer_id: UUID,
        channel_account: "Channel",
    ) -> Conversation:
        """
        Get existing conversation or create new one for a customer on a specific
        connected account (brand's WhatsApp number / channel).

        Strategy: Single conversation per customer per connected account. The same
        person messaging two brands' numbers gets two brand-tagged threads.
        - If a conversation exists for this (customer, channel), reopen/reuse it.
        - Closed conversations are reopened when the customer sends a new message.
        - Manual-only inbox: conversations always land as WAITING + needs_attention.

        Args:
            db: Database session
            customer_id: Customer UUID
            channel_account: The Channel (connected account) this message arrived on

        Returns:
            Conversation model instance
        """
        # Find the most recent conversation for this customer on this channel
        # account, regardless of status (we'll reopen closed ones).
        result = await db.execute(
            select(Conversation)
            .where(
                Conversation.customer_id == customer_id,
                Conversation.channel_id == channel_account.id,
            )
            .order_by(Conversation.started_at.desc())
            .limit(1)
        )
        conversation = result.scalar_one_or_none()

        if conversation:
            # If conversation was closed, reopen it for the agent (manual inbox).
            if conversation.status == ConversationStatus.CLOSED:
                conversation.status = ConversationStatus.WAITING
                conversation.ai_handled = False
                conversation.needs_attention = True
                conversation.ended_at = None
                await db.commit()
                logger.info(
                    "Reopened closed conversation",
                    conversation_id=str(conversation.id),
                    previous_status="closed",
                )
            else:
                logger.debug(
                    "Found existing conversation",
                    conversation_id=str(conversation.id),
                    status=conversation.status.value,
                )
            return conversation

        # Create new conversation (first time this customer messages this channel).
        # Manual-only inbox: new conversations need a human agent.
        conversation = Conversation(
            customer_id=customer_id,
            channel=channel_account.channel_type,
            channel_id=channel_account.id,
            brand_id=channel_account.brand_id,
            status=ConversationStatus.WAITING,
            ai_handled=False,
            needs_attention=True,
        )
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)

        logger.info(
            "Created new conversation",
            conversation_id=str(conversation.id),
            customer_id=str(customer_id),
            channel_id=str(channel_account.id),
            brand_id=str(channel_account.brand_id),
            status=ConversationStatus.WAITING.value,
        )

        return conversation

    async def save_message(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        content: str,
        sender_type: SenderType,
        message_type: MessageType = MessageType.TEXT,
        whatsapp_message_id: Optional[str] = None,
        instagram_message_id: Optional[str] = None,
        media_url: Optional[str] = None,
        reply_to_message_id: Optional[UUID] = None,
        agent_id: Optional[UUID] = None,
    ) -> Message:
        """
        Save a message to the database.

        Args:
            db: Database session
            conversation_id: Conversation UUID
            content: Message content
            sender_type: Who sent the message
            message_type: Type of message
            whatsapp_message_id: WhatsApp's message ID
            instagram_message_id: Instagram's message id (mid)
            media_url: URL for media content (images, documents, etc.)
            reply_to_message_id: UUID of message being replied to (for threading)
            agent_id: Human agent who authored this message (None for customer/AI/
                automation). Drives per-agent performance attribution.

        Returns:
            Message model instance
        """
        message = Message(
            conversation_id=conversation_id,
            content=content,
            sender_type=sender_type,
            message_type=message_type,
            whatsapp_message_id=whatsapp_message_id,
            instagram_message_id=instagram_message_id,
            media_url=media_url,
            reply_to_message_id=reply_to_message_id,
            agent_id=agent_id,
        )
        db.add(message)
        await db.commit()
        await db.refresh(message)

        logger.info(
            "Saved message",
            message_id=str(message.id),
            conversation_id=str(conversation_id),
            sender_type=sender_type.value,
        )

        return message

    async def log_outbound_message(
        self,
        db: AsyncSession,
        *,
        content: str,
        customer_id: Optional[UUID] = None,
        phone: Optional[str] = None,
        whatsapp_message_id: Optional[str] = None,
        instagram_message_id: Optional[str] = None,
        brand_id=None,
        channel_type: ConversationChannel = ConversationChannel.WHATSAPP,
        commit: bool = True,
    ) -> Optional[Message]:
        """
        Persist ANY outbound message we send a customer (notifications, payment
        links, system/auto messages) into their conversation thread so it is
        visible in the dashboard.

        Set commit=False to flush within the caller's transaction (e.g. payment
        flows that commit later).

        Robust by design: finds the customer's existing conversation on the target
        channel, or creates a valid brand-tagged one (channel_id + brand_id, so it
        never violates the NOT NULL constraints). Recorded as an AGENT message but
        does NOT set last_agent_reply_at — system/auto sends are not human replies.
        Returns the saved Message, or None if it truly can't be attributed.
        """
        # Resolve customer (by id or phone).
        customer = None
        if customer_id:
            customer = (
                await db.execute(select(Customer).where(Customer.id == customer_id))
            ).scalar_one_or_none()
        elif phone:
            norm = self._normalize_indian_phone(phone)
            customer = (
                await db.execute(
                    select(Customer)
                    .where((Customer.phone == norm) | (Customer.phone == f"91{norm}"))
                    .order_by(Customer.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
        if not customer:
            logger.warning("log_outbound_message: customer not found; message not logged")
            return None

        # An explicit sending brand must never reuse another brand's newer
        # conversation, including a row whose denormalized brand is inconsistent
        # with its channel. The channel is the actual sending identity.
        conversation_query = select(Conversation).where(
            Conversation.customer_id == customer.id,
            Conversation.channel == channel_type,
        )
        if brand_id is not None:
            conversation_query = conversation_query.join(
                Channel, Channel.id == Conversation.channel_id,
            ).where(
                Conversation.brand_id == brand_id,
                Channel.brand_id == brand_id,
                Channel.channel_type == channel_type,
                Channel.is_active.is_(True),
            )
        conversation = (
            await db.execute(
                conversation_query.order_by(Conversation.started_at.desc()).limit(1)
            )
        ).scalar_one_or_none()

        # Otherwise create a conversation on an active channel of the sending
        # brand. Only legacy callers without a brand may use any active channel.
        if conversation is None:
            chan_query = select(Channel).where(
                Channel.channel_type == channel_type, Channel.is_active.is_(True)
            )
            if brand_id is not None:
                chan_query = chan_query.where(Channel.brand_id == brand_id)
            channel = (
                await db.execute(chan_query.order_by(Channel.created_at).limit(1))
            ).scalar_one_or_none()
            if channel is None:
                logger.error("log_outbound_message: no active channel for sending brand",
                             brand_id=str(brand_id) if brand_id is not None else None)
                return None
            conversation = Conversation(
                customer_id=customer.id,
                channel=channel.channel_type,
                channel_id=channel.id,
                brand_id=channel.brand_id,
                status=ConversationStatus.ACTIVE,
                ai_handled=False,
            )
            db.add(conversation)
            await db.flush()

        message = Message(
            conversation_id=conversation.id,
            content=content,
            sender_type=SenderType.AGENT,
            message_type=MessageType.TEXT,
            whatsapp_message_id=whatsapp_message_id,
            instagram_message_id=instagram_message_id,
        )
        db.add(message)
        if commit:
            await db.commit()
            await db.refresh(message)
        else:
            await db.flush()
        logger.info(
            "Logged outbound message to inbox",
            message_id=str(message.id),
            conversation_id=str(conversation.id),
        )
        return message

    async def get_conversation_history(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        limit: int = 10,
    ) -> list[Message]:
        """
        Get recent messages from a conversation.

        Args:
            db: Database session
            conversation_id: Conversation UUID
            limit: Maximum number of messages to return

        Returns:
            List of Message objects, newest first
        """
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        messages = result.scalars().all()

        # Reverse to get chronological order
        return list(reversed(messages))
