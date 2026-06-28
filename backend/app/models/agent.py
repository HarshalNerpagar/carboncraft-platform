"""
CarbonCraft AI System - Agent Model

Stores team members who handle customer conversations.
"""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Enum, Float, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.call import Call
    from app.models.conversation import Conversation
    from app.models.agent_performance import AgentPerformanceSnapshot, AgentTarget, ConversationRating
    from app.models.order import Order


class AgentRole(str, enum.Enum):
    """Role types for agents."""

    ADMIN = "admin"
    AGENT = "agent"
    VIEWER = "viewer"


class Agent(Base):
    """
    Agent model for team members who handle conversations.

    Supports different roles with varying permissions.
    """

    __tablename__ = "agents"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Authentication
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )
    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # Profile
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    phone: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
    )
    avatar_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
    )

    # Role & Permissions
    role: Mapped[AgentRole] = mapped_column(
        Enum(AgentRole, values_callable=lambda x: [e.value for e in x]),
        default=AgentRole.AGENT,
        nullable=False,
    )

    # Status
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    is_online: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    # Performance Stats (denormalized for quick access)
    conversations_handled: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    messages_sent: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    avg_response_time_seconds: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Average response time in seconds",
    )

    # New Performance Metrics
    current_satisfaction_score: Mapped[float] = mapped_column(
        Float,
        default=0,
        server_default="0",
        nullable=False,
        comment="Current average customer satisfaction (1-5)",
    )
    total_ratings_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
        comment="Total number of ratings received",
    )
    current_resolution_rate: Mapped[float] = mapped_column(
        Float,
        default=0,
        server_default="0",
        nullable=False,
        comment="Current resolution rate (0-1)",
    )
    performance_tier: Mapped[str] = mapped_column(
        String(20),
        default="standard",
        server_default="'standard'",
        nullable=False,
        comment="Performance tier: top, standard, needs_improvement",
    )

    # Timestamps
    last_login: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Real presence heartbeat: updated (throttled) while an agent has a live
    # WebSocket connection. Live "online" = last_seen_at within a few minutes,
    # which replaces the stale login/logout-only is_online flag for KPIs.
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Last WebSocket heartbeat; drives real online/availability status",
    )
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

    # Relationships
    assigned_conversations: Mapped[List["Conversation"]] = relationship(
        "Conversation",
        back_populates="assigned_agent",
        foreign_keys="Conversation.assigned_to_id",
    )
    performance_snapshots: Mapped[List["AgentPerformanceSnapshot"]] = relationship(
        "AgentPerformanceSnapshot",
        back_populates="agent",
        cascade="all, delete-orphan",
    )
    targets: Mapped[List["AgentTarget"]] = relationship(
        "AgentTarget",
        back_populates="agent",
        cascade="all, delete-orphan",
    )
    ratings_received: Mapped[List["ConversationRating"]] = relationship(
        "ConversationRating",
        back_populates="agent",
    )
    orders: Mapped[List["Order"]] = relationship(
        "Order",
        back_populates="agent",
        foreign_keys="[Order.agent_id]",
    )

    def __repr__(self) -> str:
        return f"<Agent(id={self.id}, email={self.email}, role={self.role.value})>"
