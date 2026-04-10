"""
CarbonCraft AI System - WhatsApp Service

Service layer for WhatsApp message processing and customer management.
"""

from typing import Any, Dict, Optional, Tuple
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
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
from app.services.settings_service import settings_service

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

        # Create new customer with normalized phone
        customer = Customer(
            phone=normalized_phone,
            name=name,
            source=CustomerSource.WHATSAPP,
        )
        db.add(customer)
        await db.commit()
        await db.refresh(customer)

        logger.info(
            "Created new customer",
            customer_id=str(customer.id),
            phone=normalized_phone,
            name=name,
        )

        return customer, True  # New customer

    def _normalize_indian_phone(self, phone: str) -> str:
        """
        Normalize phone number to consistent 10-digit Indian format.

        Handles various input formats:
        - +918149804558 -> 8149804558
        - 918149804558 -> 8149804558
        - 08149804558 -> 8149804558
        - 8149804558 -> 8149804558
        - +91 8149804558 -> 8149804558

        Args:
            phone: Raw phone number in any format

        Returns:
            10-digit phone number without country code
        """
        # Remove all non-digit characters
        digits = ''.join(c for c in phone if c.isdigit())

        # Handle various formats
        if len(digits) == 12 and digits.startswith('91'):
            # 918149804558 -> 8149804558
            return digits[2:]
        elif len(digits) == 11 and digits.startswith('0'):
            # 08149804558 -> 8149804558
            return digits[1:]
        elif len(digits) == 10:
            # Already correct format
            return digits
        elif len(digits) > 10:
            # Take last 10 digits as fallback
            return digits[-10:]
        else:
            # Return as-is for shorter numbers
            return digits

    async def get_or_create_conversation(
        self,
        db: AsyncSession,
        customer_id: UUID,
        channel: ConversationChannel = ConversationChannel.WHATSAPP,
    ) -> Conversation:
        """
        Get existing conversation or create new one.

        Strategy: Single conversation per customer per channel.
        - If any conversation exists, reopen/reuse it
        - Closed conversations are reopened when customer sends new message
        - This ensures conversation history is preserved

        Args:
            db: Database session
            customer_id: Customer UUID
            channel: Communication channel

        Returns:
            Conversation model instance
        """
        # Try to find the most recent conversation for this customer/channel
        # regardless of status (we'll reopen closed ones)
        result = await db.execute(
            select(Conversation)
            .where(
                Conversation.customer_id == customer_id,
                Conversation.channel == channel,
            )
            .order_by(Conversation.started_at.desc())
            .limit(1)
        )
        conversation = result.scalar_one_or_none()

        if conversation:
            # If conversation was closed, reopen it
            if conversation.status == ConversationStatus.CLOSED:
                ai_enabled = await settings_service.is_ai_enabled(db)
                conversation.status = ConversationStatus.AI_HANDLING if ai_enabled else ConversationStatus.WAITING
                conversation.ai_handled = ai_enabled
                conversation.needs_attention = not ai_enabled
                conversation.ended_at = None
                await db.commit()
                logger.info(
                    "Reopened closed conversation",
                    conversation_id=str(conversation.id),
                    previous_status="closed",
                    ai_enabled=ai_enabled,
                )
            else:
                logger.debug(
                    "Found existing conversation",
                    conversation_id=str(conversation.id),
                    status=conversation.status.value,
                )
            return conversation

        # Create new conversation (first time customer)
        # Check system settings to determine if AI should handle this conversation
        ai_enabled = await settings_service.is_ai_enabled(db)
        initial_status = ConversationStatus.AI_HANDLING if ai_enabled else ConversationStatus.ACTIVE

        conversation = Conversation(
            customer_id=customer_id,
            channel=channel,
            status=initial_status,
            ai_handled=ai_enabled,
        )
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)

        logger.info(
            "Created new conversation",
            conversation_id=str(conversation.id),
            customer_id=str(customer_id),
            ai_enabled=ai_enabled,
            status=initial_status.value,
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
        media_url: Optional[str] = None,
        reply_to_message_id: Optional[UUID] = None,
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
            media_url: URL for media content (images, documents, etc.)
            reply_to_message_id: UUID of message being replied to (for threading)

        Returns:
            Message model instance
        """
        message = Message(
            conversation_id=conversation_id,
            content=content,
            sender_type=sender_type,
            message_type=message_type,
            whatsapp_message_id=whatsapp_message_id,
            media_url=media_url,
            reply_to_message_id=reply_to_message_id,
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
