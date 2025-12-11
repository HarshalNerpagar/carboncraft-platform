"""
CarbonCraft AI System - Order Audit Log Model

Immutable audit trail for all order-related actions.
Used for tracking agent performance and detecting fraudulent activity.
"""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSON, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.order import Order


class OrderAuditAction(str, enum.Enum):
    """Types of actions that can be audited."""

    # Order lifecycle
    CREATED = "created"
    STATUS_CHANGED = "status_changed"
    PAYMENT_RECEIVED = "payment_received"
    PAYMENT_REFUNDED = "payment_refunded"

    # Modifications
    DETAILS_UPDATED = "details_updated"
    SHIPPING_UPDATED = "shipping_updated"
    TRACKING_ADDED = "tracking_added"

    # Assignment
    AGENT_ASSIGNED = "agent_assigned"
    AGENT_UNASSIGNED = "agent_unassigned"

    # Review actions
    FLAGGED_FOR_REVIEW = "flagged_for_review"
    FLAG_CLEARED = "flag_cleared"
    VERIFIED_BY_ADMIN = "verified_by_admin"

    # Cancellation
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class OrderAuditLog(Base):
    """
    Immutable audit log for order actions.

    This table should NEVER have UPDATE or DELETE operations.
    All changes are append-only for compliance and fraud detection.
    """

    __tablename__ = "order_audit_logs"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Foreign Keys
    order_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Agent who performed the action (null for system actions)",
    )

    # Action Details
    action: Mapped[OrderAuditAction] = mapped_column(
        Enum(OrderAuditAction, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        index=True,
    )
    description: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Human-readable description of the action",
    )

    # Change tracking
    old_value: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON,
        nullable=True,
        comment="Previous values before change",
    )
    new_value: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON,
        nullable=True,
        comment="New values after change",
    )

    # Request context (for fraud detection)
    ip_address: Mapped[Optional[str]] = mapped_column(
        String(45),
        nullable=True,
        comment="IP address of the request",
    )
    user_agent: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Browser/client user agent string",
    )

    # Timestamp (immutable)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # Relationships
    order: Mapped["Order"] = relationship(
        "Order",
        lazy="selectin",
    )
    agent: Mapped[Optional["Agent"]] = relationship(
        "Agent",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<OrderAuditLog(order_id={self.order_id}, action={self.action.value}, agent_id={self.agent_id})>"
