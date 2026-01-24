"""
CarbonCraft AI System - Conversation Value Model

Tracks temporal credit assignment for conversion attribution.
Implements exponential decay credit assignment to measure the value
of each message in driving conversions.
"""

import enum
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.conversation import Conversation
    from app.models.message import Message
    from app.models.order import Order


class ValueEventType(str, enum.Enum):
    """Type of value-generating event."""

    ORDER_CREATED = "order_created"
    PAYMENT_RECEIVED = "payment_received"
    ORDER_DELIVERED = "order_delivered"
    CUSTOMER_RETAINED = "customer_retained"


class ConversationValue(Base):
    """
    Conversation Value Attribution Model.

    Implements temporal credit assignment using exponential decay:
    credit(t) = conversion_value * e^(-λt)

    Where:
    - λ (lambda) = 0.1 (decay constant, half-life ~7 days)
    - t = time difference between message and conversion (in days)
    - conversion_value = monetary value of the conversion (order amount)

    This model allows us to:
    1. Attribute conversion value to all messages in the conversation
    2. Handle multi-touch attribution fairly
    3. Measure the effectiveness of different conversation stages
    4. Track agent/AI contribution to revenue
    """

    __tablename__ = "conversation_values"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Foreign Keys
    conversation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    message_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        comment="Specific message receiving credit (null = conversation-level attribution)",
    )
    order_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Order that generated this value",
    )

    # Value Attribution
    event_type: Mapped[ValueEventType] = mapped_column(
        Enum(ValueEventType, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        comment="Type of value event",
    )
    conversion_value: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Total conversion value (order amount, payment, etc.)",
    )
    attributed_credit: Mapped[Decimal] = mapped_column(
        Numeric(10, 4),
        nullable=False,
        comment="Credit assigned to this message using exponential decay",
    )

    # Decay Calculation Parameters
    time_delta_days: Mapped[Decimal] = mapped_column(
        Numeric(10, 4),
        nullable=False,
        comment="Time difference between message and conversion (in days)",
    )
    decay_lambda: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        default=Decimal("0.1"),
        nullable=False,
        comment="Decay constant (λ) used in calculation",
    )
    decay_factor: Mapped[Decimal] = mapped_column(
        Numeric(10, 8),
        nullable=False,
        comment="e^(-λt) - the decay multiplier applied",
    )

    # Multi-touch Attribution
    total_touches: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Total number of messages in conversation before conversion",
    )
    touch_index: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        comment="Index of this message (1 = first, N = last before conversion)",
    )

    # Metadata
    message_sender_type: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        comment="Sender type: customer, ai, agent",
    )
    conversion_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="When the conversion event occurred",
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
        foreign_keys=[conversation_id],
    )
    message: Mapped[Optional["Message"]] = relationship(
        "Message",
        foreign_keys=[message_id],
    )
    order: Mapped["Order"] = relationship(
        "Order",
        foreign_keys=[order_id],
    )

    def __repr__(self) -> str:
        return f"<ConversationValue(id={self.id}, event={self.event_type.value}, credit={self.attributed_credit})>"
