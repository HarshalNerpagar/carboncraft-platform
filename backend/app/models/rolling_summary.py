"""
CarbonCraft AI System - Rolling Summary Model

Rolling summary that updates every N messages during active conversation.
Unlike ConversationSummary which only generates on CLOSE, this updates progressively.
This is a key component of the Smart Context Management System for token optimization.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional, List, Dict, Any

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.conversation import Conversation


class RollingSummary(Base):
    """
    Rolling summary that updates every N messages during active conversation.

    This model stores a progressive summary of the conversation that is updated
    periodically (every 10 messages) to provide optimal context for AI responses
    while minimizing token usage.

    Key features:
    - Auto-generated every 10 messages (configurable)
    - Tracks key conversation points and objections
    - Stores extracted customer preferences
    - Enables 50-60% token reduction vs sending all messages
    """

    __tablename__ = "rolling_summaries"

    # Primary Key
    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Foreign Key - one rolling summary per conversation
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )

    # Summary content - 2-3 sentence summary of conversation so far
    summary_text: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="2-3 sentence summary of conversation progress",
    )

    # Key extracted information
    customer_intent: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Primary intent: purchase_inquiry, pricing_question, process_question, support, complaint, follow_up",
    )

    # Products customer has shown interest in
    interested_products: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="List of products mentioned: matte_black, glossy, gold, rose_gold, nfc_card",
    )

    # Objections raised by customer
    mentioned_objections: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="Objections raised: price, trust, safety, timing, nfc, process",
    )

    # Objections that have been addressed satisfactorily
    resolved_objections: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="Objections that were addressed and resolved",
    )

    # Customer preferences extracted from conversation
    customer_preferences: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB,
        default=dict,
        nullable=True,
        comment="Extracted preferences: budget, timeline, customization, card_type, etc.",
    )

    # Conversation stage tracking
    stage: Mapped[str] = mapped_column(
        String(50),
        default="inquiry",
        nullable=False,
        comment="Conversation stage: inquiry, qualification, objection, closing, converted, lost",
    )

    # Tracking metrics
    messages_summarized: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Number of messages included in this summary",
    )

    last_message_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        nullable=True,
        comment="ID of last message that was summarized",
    )

    # Sentiment tracking (0=negative, 0.5=neutral, 1=positive)
    sentiment_trend: Mapped[float] = mapped_column(
        Float,
        default=0.5,
        nullable=False,
        comment="Sentiment score: 0.0 (negative) to 1.0 (positive)",
    )

    # Key points extracted (for quick reference)
    key_points: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="Important points from conversation for quick reference",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        onupdate=func.now(),
        nullable=True,
    )

    # Relationship
    conversation: Mapped["Conversation"] = relationship(
        "Conversation",
        back_populates="rolling_summary",
    )

    def __repr__(self) -> str:
        return (
            f"<RollingSummary(id={self.id}, "
            f"conversation_id={self.conversation_id}, "
            f"stage={self.stage}, "
            f"messages_summarized={self.messages_summarized})>"
        )

    def get_unresolved_objections(self) -> List[str]:
        """Get list of objections that haven't been resolved yet."""
        mentioned = self.mentioned_objections or []
        resolved = self.resolved_objections or []
        return [obj for obj in mentioned if obj not in resolved]

    def to_context_dict(self) -> Dict[str, Any]:
        """Convert to dictionary format suitable for AI context building."""
        return {
            "summary": self.summary_text,
            "intent": self.customer_intent,
            "interested_products": self.interested_products or [],
            "objections": {
                "mentioned": self.mentioned_objections or [],
                "resolved": self.resolved_objections or [],
                "unresolved": self.get_unresolved_objections(),
            },
            "preferences": self.customer_preferences or {},
            "stage": self.stage,
            "sentiment": self.sentiment_trend,
            "key_points": self.key_points or [],
        }
