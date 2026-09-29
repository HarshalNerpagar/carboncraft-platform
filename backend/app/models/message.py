"""
CarbonCraft AI System - Message Model

Stores individual messages within conversations.
"""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.conversation import Conversation


class SenderType(str, enum.Enum):
    """Type of message sender."""

    CUSTOMER = "customer"
    AI = "ai"
    AGENT = "agent"


class MessageType(str, enum.Enum):
    """Type of message content."""

    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    DOCUMENT = "document"
    STICKER = "sticker"
    LOCATION = "location"


class Message(Base):
    """
    Message model for storing chat messages.

    Each message belongs to a conversation and tracks
    delivery status and metadata.
    """

    __tablename__ = "messages"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Foreign Key
    conversation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Authoring agent (the HUMAN who sent this message). NULL for customer
    # messages, AI messages, and automated outbound (greetings/notifications/
    # system sends) — even though those are stored as sender_type=AGENT. This is
    # the keystone for per-agent performance attribution: NULL here means "not a
    # human agent action".
    agent_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Human agent who authored this message (NULL = customer/AI/automation)",
    )

    # Message Details
    sender_type: Mapped[SenderType] = mapped_column(
        Enum(SenderType, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    message_type: Mapped[MessageType] = mapped_column(
        Enum(MessageType, values_callable=lambda x: [e.value for e in x]),
        default=MessageType.TEXT,
        nullable=False,
    )

    # WhatsApp Integration
    whatsapp_message_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        index=True,
        comment="Message ID from WhatsApp API",
    )
    # Instagram Integration. IG message ids (mid) are long base64-ish strings
    # (~150+ chars), so this is wider than the WhatsApp id field.
    instagram_message_id: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        index=True,
        comment="Message ID (mid) from Instagram messaging API",
    )

    # Reply threading - reference to message being replied to
    reply_to_message_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Message ID this message is replying to (for threading)",
    )

    # Provider ordering and unresolved replies survive delayed/out-of-order delivery.
    provider_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reply_to_whatsapp_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Media URL (for images, documents, etc.)
    media_url: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="URL for media content (images, documents, etc.)",
    )

    # Vector Embedding for Semantic Search
    content_embedding: Mapped[Optional[List[float]]] = mapped_column(
        Vector(384),
        nullable=True,
        comment="384-dimensional embedding from sentence-transformers for semantic similarity search",
    )

    # Delivery Status Timestamps
    delivered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    read_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    failed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    failure_reason: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="Short human-readable reason a WhatsApp send failed (from status webhook)",
    )

    # Customer Reaction (on outbound messages)
    customer_reaction_emoji: Mapped[Optional[str]] = mapped_column(
        String(10),
        nullable=True,
        comment="Emoji the customer reacted with (e.g., thumbs up, heart)",
    )
    customer_reaction_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp when the customer reacted",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # Relationships
    conversation: Mapped["Conversation"] = relationship(
        "Conversation",
        back_populates="messages",
    )

    # Self-referential relationship for reply threading
    reply_to_message: Mapped[Optional["Message"]] = relationship(
        "Message",
        remote_side=[id],
        foreign_keys=[reply_to_message_id],
        uselist=False,
    )

    @property
    def delivery_status(self) -> Optional[str]:
        """
        Computed WhatsApp delivery tick for this message.

        Returns one of "sent" | "delivered" | "read" | "failed" for outbound
        (agent/AI) messages that went out via WhatsApp, or None for customer
        messages and Instagram messages (no ticks there). This is the single
        source of truth for tick computation — every serializer must use it.
        """
        if self.sender_type == SenderType.CUSTOMER:
            return None
        if not self.whatsapp_message_id:
            return None
        if self.failed_at is not None:
            return "failed"
        if self.read_at is not None:
            return "read"
        if self.delivered_at is not None:
            return "delivered"
        return "sent"

    def __repr__(self) -> str:
        content_preview = self.content[:30] + "..." if len(self.content) > 30 else self.content
        return f"<Message(id={self.id}, sender={self.sender_type.value}, content='{content_preview}')>"
