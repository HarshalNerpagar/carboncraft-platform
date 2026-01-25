"""
CarbonCraft AI System - Reaction Service

Service for processing customer reactions on messages.
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import Message, SenderType

logger = structlog.get_logger(__name__)


class ReactionService:
    """Service for handling customer reactions on messages."""

    async def process_reaction(
        self,
        db: AsyncSession,
        reacted_message_whatsapp_id: str,
        emoji: str,
    ) -> Optional[dict]:
        """
        Process a customer reaction on a message.

        Args:
            db: Database session
            reacted_message_whatsapp_id: WhatsApp message ID being reacted to
            emoji: Reaction emoji (empty string means remove reaction)

        Returns:
            Dict with message_id and conversation_id if found, else None
        """
        # Find the message by whatsapp_message_id
        result = await db.execute(
            select(Message).where(
                Message.whatsapp_message_id == reacted_message_whatsapp_id
            )
        )
        message = result.scalar_one_or_none()

        if not message:
            logger.warning(
                "Reaction target message not found",
                whatsapp_message_id=reacted_message_whatsapp_id,
            )
            return None

        # Only track reactions on outbound messages (AI or agent responses)
        # Reactions on customer's own messages are not relevant for us
        if message.sender_type == SenderType.CUSTOMER:
            logger.debug(
                "Ignoring reaction on customer's own message",
                message_id=str(message.id),
            )
            return None

        # Update the reaction
        is_removal = emoji == ""
        if is_removal:
            # Remove reaction
            message.customer_reaction_emoji = None
            message.customer_reaction_at = None
            logger.info(
                "Customer removed reaction",
                message_id=str(message.id),
                conversation_id=str(message.conversation_id),
            )
        else:
            # Add or update reaction
            message.customer_reaction_emoji = emoji
            message.customer_reaction_at = datetime.now(timezone.utc)
            logger.info(
                "Customer reacted to message",
                message_id=str(message.id),
                conversation_id=str(message.conversation_id),
                emoji=emoji,
            )

        await db.commit()

        return {
            "message_id": message.id,
            "conversation_id": message.conversation_id,
            "emoji": emoji if not is_removal else None,
            "removed": is_removal,
        }


# Singleton instance
reaction_service = ReactionService()
