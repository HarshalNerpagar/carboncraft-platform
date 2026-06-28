"""
Agent Performance Models

Models for tracking agent performance metrics and targets.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    CheckConstraint,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class AgentPerformanceSnapshot(Base):
    """Daily snapshot of agent performance metrics."""

    __tablename__ = "agent_performance_snapshots"

    id: UUID = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    agent_id: UUID = Column(PGUUID(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    date: date = Column(Date, nullable=False)

    # Brand / channel slice. The nightly rollup writes one row per
    # agent x day x brand x channel, so KPIs/trends can be filtered by brand
    # (CarbonCraft vs MetalExpress) and channel (WhatsApp vs Instagram).
    brand_id: Optional[UUID] = Column(PGUUID(as_uuid=True), ForeignKey("brands.id", ondelete="CASCADE"), nullable=True)
    channel: Optional[str] = Column(String(20), nullable=True)  # 'whatsapp' | 'instagram'

    # Volume Metrics
    conversations_handled: int = Column(Integer, server_default="0", nullable=False)  # distinct convos the agent messaged in
    conversations_assigned: int = Column(Integer, server_default="0", nullable=False)
    conversations_resolved: int = Column(Integer, server_default="0", nullable=False)
    conversations_transferred: int = Column(Integer, server_default="0", nullable=False)
    messages_sent: int = Column(Integer, server_default="0", nullable=False)
    new_chats_engaged: int = Column(Integer, server_default="0", nullable=False)  # convos whose first agent touch was this agent

    # Time Metrics (in seconds)
    avg_first_response_time: Optional[int] = Column(Integer, nullable=True)
    avg_response_time: Optional[int] = Column(Integer, nullable=True)
    avg_handle_time: Optional[int] = Column(Integer, nullable=True)

    # Quality Metrics
    resolution_rate: Optional[float] = Column(Float, nullable=True)
    customer_satisfaction: Optional[float] = Column(Float, nullable=True)
    escalation_count: int = Column(Integer, server_default="0", nullable=False)

    # Conversion / Cash Metrics (the headline for this sales-support team)
    orders_created: int = Column(Integer, server_default="0", nullable=False)
    paid_orders: int = Column(Integer, server_default="0", nullable=False)
    advance_collected: Decimal = Column(Numeric(12, 2), server_default="0", nullable=False)  # advance ₹ received this day
    revenue_generated: Decimal = Column(Numeric(12, 2), server_default="0", nullable=False)   # all paid ₹ received this day

    created_at: datetime = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    agent = relationship("Agent", back_populates="performance_snapshots")

    __table_args__ = (
        UniqueConstraint("agent_id", "date", "brand_id", "channel", name="uq_agent_date_brand_channel_snapshot"),
    )


class AgentTarget(Base):
    """KPI targets for agents (NULL agent_id = team default)."""

    __tablename__ = "agent_targets"

    id: UUID = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    agent_id: Optional[UUID] = Column(PGUUID(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), nullable=True)

    # Daily Targets
    daily_conversations_target: int = Column(Integer, server_default="20", nullable=False)
    daily_messages_target: int = Column(Integer, server_default="100", nullable=False)
    daily_resolutions_target: int = Column(Integer, server_default="15", nullable=False)

    # Quality Targets
    target_first_response_seconds: int = Column(Integer, server_default="120", nullable=False)  # 2 minutes
    target_avg_response_seconds: int = Column(Integer, server_default="300", nullable=False)    # 5 minutes
    target_resolution_rate: float = Column(Float, server_default="0.85", nullable=False)        # 85%
    target_satisfaction: float = Column(Float, server_default="4.0", nullable=False)            # 4/5

    # Conversion Targets
    daily_conversions_target: int = Column(Integer, server_default="3", nullable=False)

    effective_from: date = Column(Date, nullable=False)
    effective_until: Optional[date] = Column(Date, nullable=True)
    created_at: datetime = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    agent = relationship("Agent", back_populates="targets")


class ConversationRating(Base):
    """Customer ratings for conversations."""

    __tablename__ = "conversation_ratings"

    id: UUID = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    conversation_id: UUID = Column(PGUUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False)
    agent_id: Optional[UUID] = Column(PGUUID(as_uuid=True), ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)

    rating: int = Column(Integer, nullable=False)
    feedback_text: Optional[str] = Column(Text, nullable=True)
    rated_at: datetime = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    conversation = relationship("Conversation", back_populates="rating")
    agent = relationship("Agent", back_populates="ratings_received")

    __table_args__ = (
        CheckConstraint("rating >= 1 AND rating <= 5", name="ck_rating_range"),
        UniqueConstraint("conversation_id", name="uq_conversation_rating"),
    )


class AgentPresenceSession(Base):
    """
    A single live-presence span for an agent, opened on WebSocket connect and
    closed on disconnect (or by the stale-session reaper if the socket dies).
    `last_heartbeat_at` is bumped (throttled) while connected so a crash can be
    detected and the session closed at its last heartbeat. Online-time / active
    hours / occupancy per day are derived by overlapping these spans with the day.
    """

    __tablename__ = "agent_presence_sessions"

    id: UUID = Column(PGUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    agent_id: UUID = Column(
        PGUUID(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    started_at: datetime = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    last_heartbeat_at: datetime = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ended_at: Optional[datetime] = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_presence_agent_started", "agent_id", "started_at"),
    )
