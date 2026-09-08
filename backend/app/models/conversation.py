"""
CarbonCraft AI System - Conversation Model

Tracks chat sessions between customers and AI/agents.
"""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.agent_performance import ConversationRating
    from app.models.brand import Brand
    from app.models.call import Call
    from app.models.channel import Channel
    from app.models.conversation_lock import ConversationLock
    from app.models.customer import Customer
    from app.models.lead_score import LeadScoreHistory
    from app.models.message import Message
    from app.models.order import Order
    from app.models.rolling_summary import RollingSummary


class ConversationStatus(str, enum.Enum):
    """
    Status of a conversation.

    Flow:
    - NEW/UNREAD: Customer sent message, not yet seen by agent
    - WAITING: Customer waiting for response (AI is OFF, needs agent attention)
    - AI_HANDLING: AI is actively handling this conversation
    - AGENT_HANDLING: Human agent is actively handling
    - CLOSED: Conversation resolved/ended
    - ESCALATED: AI escalated to human (complex query or customer requested)
    """

    UNREAD = "unread"           # New message, not seen by agent
    WAITING = "waiting"          # Needs agent attention (AI off or escalated)
    AI_HANDLING = "ai_handling"  # AI is handling this chat
    ACTIVE = "active"            # Agent actively handling (legacy/compat)
    CLOSED = "closed"            # Conversation resolved
    ESCALATED = "escalated"      # AI escalated, needs human


class ConversationChannel(str, enum.Enum):
    """Communication channel for the conversation."""

    WHATSAPP = "whatsapp"
    INSTAGRAM = "instagram"


class Conversation(Base):
    """
    Conversation model for tracking chat sessions.

    Each conversation belongs to a customer and contains messages.
    Can be handled by AI or escalated to human agents.
    """

    __tablename__ = "conversations"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Foreign Key
    customer_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Conversation Details
    status: Mapped[ConversationStatus] = mapped_column(
        Enum(ConversationStatus, values_callable=lambda x: [e.value for e in x]),
        default=ConversationStatus.ACTIVE,
        nullable=False,
        index=True,  # Frequently filtered by status
    )
    channel: Mapped[ConversationChannel] = mapped_column(
        Enum(ConversationChannel, values_callable=lambda x: [e.value for e in x]),
        default=ConversationChannel.WHATSAPP,
        nullable=False,
    )

    # Brand / Channel routing (multi-brand inbox).
    # channel_id is the routing source of truth (which number/token to send from).
    # brand_id is denormalized from the channel for fast inbox filtering/display;
    # it is immutable and always equals channels[channel_id].brand_id.
    # Both are nullable during the additive migration window, then set NOT NULL.
    channel_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("channels.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Connected account this conversation belongs to (routing identity)",
    )
    brand_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Brand this conversation belongs to (denormalized from channel)",
    )

    # Ad attribution — FIRST touch only, written once and never overwritten.
    # Set by ad_attribution_service on the first inbound message that carries
    # Meta's click-to-message `referral` or an `[ad:<slug>]` prefill. Every touch
    # (including later ones) is also appended to ad_referrals, so keeping these
    # frozen costs no analysis and keeps cost-per-conversation stable.
    # The inbox "Ads" filter predicate is exactly `first_ad_at IS NOT NULL`.
    first_ad_slug: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        comment="Creative slug from the [ad:<slug>] prefill (our own naming)",
    )
    first_ad_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        comment="Meta ad id (referral.source_id); null when only a prefill was seen",
    )
    first_ad_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the first ad touch arrived; NOT NULL means ad-sourced",
    )
    first_ad_source: Mapped[Optional[str]] = mapped_column(
        String(16),
        nullable=True,
        comment="How it was attributed: ctwa | prefill | website_ref",
    )

    # Agent Assignment
    assigned_to_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Currently assigned agent",
    )
    assigned_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the conversation was assigned",
    )
    handled_by: Mapped[Optional[List[str]]] = mapped_column(
        ARRAY(String),
        nullable=True,
        default=list,
        comment="List of agent IDs who participated in this conversation",
    )
    ai_handled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    # Tracking fields for agent monitoring
    last_customer_message_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,  # Frequently sorted for inbox ordering
        comment="When customer last sent a message",
    )
    last_agent_reply_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When an agent (human) last replied",
    )
    last_ai_reply_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When AI last replied",
    )
    agent_last_viewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When an agent last viewed this conversation",
    )
    needs_attention: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        index=True,  # Frequently filtered for agent attention queue
        comment="Flag if conversation needs human attention",
    )
    last_greeted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When an auto-greeting was last sent (dedup + re-greet cooldown)",
    )
    # Instagram history backfill: True once the importer has paginated this
    # thread to the end of available history. Lets re-runs skip finished threads
    # so the rate-limit budget goes to threads still being backfilled.
    ig_history_complete: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Instagram historical messages fully imported for this conversation",
    )
    ai_confidence_low: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="AI flagged low confidence in handling",
    )

    # Conversation Tags (for Opus analysis)
    tags: Mapped[Optional[List[str]]] = mapped_column(
        ARRAY(String),
        nullable=True,
        default=list,
        comment="Tags for conversation classification (converted, lost, objection_price, etc.)",
    )

    # ULTRATHINK+ Regional A/B Testing
    customer_region: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        index=True,
        comment="Customer region for A/B testing: delhi_ncr, mumbai, bangalore, etc.",
    )

    # Vector Embedding for Semantic Search
    summary_embedding: Mapped[Optional[List[float]]] = mapped_column(
        Vector(384),
        nullable=True,
        comment="384-dimensional embedding from sentence-transformers for semantic similarity search",
    )

    # Performance Tracking Fields
    first_agent_response_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When an agent first responded to this conversation",
    )
    resolution_type: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        comment="How conversation ended: resolved, transferred, escalated, abandoned",
    )
    handle_time_seconds: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        comment="Total time in seconds from assignment to resolution",
    )

    # Timestamps
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,  # Frequently sorted/filtered by date
    )
    ended_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Relationships
    customer: Mapped["Customer"] = relationship(
        "Customer",
        back_populates="conversations",
    )
    channel_account: Mapped[Optional["Channel"]] = relationship(
        "Channel",
        foreign_keys=[channel_id],
    )
    brand: Mapped[Optional["Brand"]] = relationship(
        "Brand",
        foreign_keys=[brand_id],
    )
    assigned_agent: Mapped[Optional["Agent"]] = relationship(
        "Agent",
        back_populates="assigned_conversations",
        foreign_keys=[assigned_to_id],
    )
    messages: Mapped[List["Message"]] = relationship(
        "Message",
        back_populates="conversation",
        order_by="Message.created_at",
    )
    orders: Mapped[List["Order"]] = relationship(
        "Order",
        back_populates="conversation",
    )

    # Rolling summary for smart context management
    rolling_summary: Mapped[Optional["RollingSummary"]] = relationship(
        "RollingSummary",
        back_populates="conversation",
        uselist=False,
    )

    # Customer rating for this conversation
    rating: Mapped[Optional["ConversationRating"]] = relationship(
        "ConversationRating",
        back_populates="conversation",
        uselist=False,
    )

    # Lead score events associated with this conversation
    score_events: Mapped[List["LeadScoreHistory"]] = relationship(
        "LeadScoreHistory",
        back_populates="conversation",
    )

    # Conversation lock for preventing concurrent agent access
    lock: Mapped[Optional["ConversationLock"]] = relationship(
        "ConversationLock",
        back_populates="conversation",
        uselist=False,
    )

    def __repr__(self) -> str:
        return f"<Conversation(id={self.id}, status={self.status.value}, channel={self.channel.value})>"
