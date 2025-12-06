"""
CarbonCraft AI System - Lead Scoring Models

Tracks lead scores, scoring events, and history for analytics.
Part of Phase 9: Lead Scoring System.
"""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.conversation import Conversation
    from app.models.customer import Customer


class ScoreEventType(str, enum.Enum):
    """Types of scoring events that affect lead score."""

    # Positive signals - Engagement
    SENT_CARD_PHOTO = "sent_card_photo"
    ASKED_SPECIFIC_DESIGN = "asked_specific_design"
    REQUESTED_MOCKUP = "requested_mockup"
    SHARED_CUSTOM_DESIGN = "shared_custom_design"
    QUICK_RESPONSE = "quick_response"
    MULTIPLE_MESSAGES = "multiple_messages"

    # Positive signals - Purchase Intent
    ASKED_PAYMENT = "asked_payment"
    ASKED_DELIVERY = "asked_delivery"
    DISCUSSED_SHIPPING = "discussed_shipping"
    MENTIONED_URGENCY = "mentioned_urgency"
    ASKED_COD = "asked_cod"
    COMPARING_PRODUCTS = "comparing_products"

    # Positive signals - Customer Profile
    RETURNING_CUSTOMER = "returning_customer"
    REFERRAL = "referral"
    BULK_INQUIRY = "bulk_inquiry"
    PREMIUM_INTEREST = "premium_interest"

    # Negative signals
    PRICE_ONLY_LEFT = "price_only_left"
    NO_RESPONSE_24H = "no_response_24h"
    NO_RESPONSE_48H = "no_response_48h"
    NO_RESPONSE_7D = "no_response_7d"
    PRICE_OBJECTION = "price_objection"
    DELAYED_DECISION = "delayed_decision"
    SPAM_MESSAGE = "spam_message"

    # Manual adjustments
    MANUAL_BOOST = "manual_boost"
    MANUAL_DECREASE = "manual_decrease"

    # Decay
    TIME_DECAY = "time_decay"

    # Conversion events
    ORDER_CREATED = "order_created"
    PAYMENT_RECEIVED = "payment_received"


class LeadScoreHistory(Base):
    """
    Tracks score changes over time for a customer.
    Used for analytics and understanding lead progression.
    """

    __tablename__ = "lead_score_history"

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
    conversation_id: Mapped[Optional[UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Score snapshot
    score_before: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    score_after: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    score_change: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Can be positive or negative",
    )

    # Event details
    event_type: Mapped[ScoreEventType] = mapped_column(
        String(50),
        nullable=False,
    )
    event_reason: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Human-readable reason for score change",
    )
    event_data: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Additional context (message content, matched keyword, etc.)",
    )

    # Metadata
    triggered_by: Mapped[str] = mapped_column(
        String(50),
        default="system",
        nullable=False,
        comment="Who triggered this: system, agent, automation",
    )
    agent_id: Mapped[Optional[UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Timestamp
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    customer: Mapped["Customer"] = relationship(
        "Customer",
        back_populates="score_history",
    )
    conversation: Mapped[Optional["Conversation"]] = relationship(
        "Conversation",
        back_populates="score_events",
    )
    agent: Mapped[Optional["Agent"]] = relationship("Agent")

    # Indexes for efficient queries
    __table_args__ = (
        Index("idx_score_history_customer", "customer_id"),
        Index("idx_score_history_created", "created_at"),
        Index("idx_score_history_event_type", "event_type"),
    )

    def __repr__(self) -> str:
        return f"<LeadScoreHistory(id={self.id}, customer_id={self.customer_id}, change={self.score_change})>"


class ScoringPattern(Base):
    """
    Configurable scoring patterns.
    Allows dynamic adjustment of scoring rules without code changes.
    """

    __tablename__ = "scoring_patterns"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Pattern identification
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
    )
    event_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="engagement, intent, profile, negative, conversion",
    )

    # Scoring
    base_points: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    max_occurrences: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
        comment="How many times this event can be counted per customer",
    )
    cooldown_hours: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Hours before same event can trigger again",
    )

    # Pattern matching
    keywords: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        nullable=True,
        comment="List of keywords/phrases to match in messages",
    )
    regex_pattern: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Regex pattern for complex matching",
    )
    requires_media: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether this pattern requires media (image/document)",
    )

    # Conditions
    min_message_length: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    language_filter: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        nullable=True,
        comment='Language filter: ["hi", "en", "hinglish"]',
    )

    # Status
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    priority: Mapped[int] = mapped_column(
        Integer,
        default=50,
        nullable=False,
        comment="Higher priority patterns are checked first",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Index for active patterns
    __table_args__ = (Index("idx_pattern_active", "is_active", "priority"),)

    def __repr__(self) -> str:
        return f"<ScoringPattern(name={self.name}, points={self.base_points})>"


class LeadScoreAlert(Base):
    """
    Alerts triggered by score changes.
    Notifies agents when leads become hot or go cold.
    """

    __tablename__ = "lead_score_alerts"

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
    conversation_id: Mapped[Optional[UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Alert details
    alert_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="hot_lead, going_cold, reengaged",
    )
    message: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    priority: Mapped[str] = mapped_column(
        String(20),
        default="medium",
        nullable=False,
        comment="high, medium, low",
    )

    # Score context
    current_score: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    previous_score: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
    )

    # Status
    is_read: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    is_actioned: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    actioned_by: Mapped[Optional[UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    actioned_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Auto-dismiss after this time",
    )

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer")
    conversation: Mapped[Optional["Conversation"]] = relationship("Conversation")

    # Index for unread alerts
    __table_args__ = (Index("idx_alert_unread", "is_read", "created_at"),)

    def __repr__(self) -> str:
        return f"<LeadScoreAlert(id={self.id}, type={self.alert_type}, score={self.current_score})>"
