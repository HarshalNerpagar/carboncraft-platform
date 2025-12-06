"""
CarbonCraft AI System - Conversation Summary Model

Stores AI-generated summaries of conversations for memory and context.
"""

from datetime import datetime
from typing import TYPE_CHECKING, Optional
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.conversation import Conversation
    from app.models.customer import Customer


class ConversationSummary(Base):
    """
    Stores conversation summaries for customer memory.

    Used to provide context to AI about past interactions with a customer.
    """

    __tablename__ = "conversation_summaries"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Foreign Keys
    customer_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )

    # Summary Content
    summary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="AI-generated summary of the conversation",
    )

    # Extracted Information (stored as JSON)
    customer_preferences: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Extracted customer preferences (card type, design, etc.)",
    )
    discussed_products: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Products discussed in the conversation",
    )
    issues_mentioned: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Any issues or concerns raised",
    )
    action_items: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Follow-up actions needed",
    )

    # Metrics
    message_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    sentiment_score: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        comment="Overall sentiment: -2 to 2 (very negative to very positive)",
    )

    # Timestamps
    conversation_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    conversation_ended_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    customer: Mapped["Customer"] = relationship(
        "Customer",
        lazy="selectin",
    )
    conversation: Mapped["Conversation"] = relationship(
        "Conversation",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<ConversationSummary(id={self.id}, customer_id={self.customer_id})>"
