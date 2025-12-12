"""
CarbonCraft AI System - Quick Reply Model

Stores reusable quick reply messages for agents.
Quick replies are categorized by intent and globally available to all agents.
Admins manage the global list; all agents can use them.
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class QuickReply(Base):
    """
    Reusable quick reply messages for agents.

    Quick replies are categorized by intent (pricing, greeting, order, etc.)
    and can be used by any agent to quickly respond to customer queries.
    Admins manage the global list; all agents see the same replies.
    """

    __tablename__ = "quick_replies"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Reply content
    text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="The quick reply message content",
    )

    # Category for grouping (pricing, greeting, order, delivery, design, nfc, safety, default)
    category: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Category for grouping: pricing, greeting, order, delivery, design, nfc, safety, default",
    )

    # Display order within category
    display_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Order for display sorting within category",
    )

    # Soft delete flag
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Whether this quick reply is active (soft delete)",
    )

    # Audit fields
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    created_by_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        comment="Agent who created this quick reply",
    )

    def __repr__(self) -> str:
        return f"<QuickReply(category='{self.category}', text='{self.text[:30]}...')>"

    def to_dict(self) -> dict:
        """Convert quick reply to dictionary for API response."""
        return {
            "id": str(self.id),
            "text": self.text,
            "category": self.category,
            "display_order": self.display_order,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
