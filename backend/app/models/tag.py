"""
CarbonCraft AI System - Tag Model

Stores conversation tags that can be assigned to conversations.
Tags are managed by admins and used for categorization and filtering.
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Tag(Base):
    """
    Conversation tags for categorization and filtering.

    Tags have a unique name (slug), display label, optional emoji,
    and color for UI display. Tags can be soft-deleted by setting
    is_active=False.
    """

    __tablename__ = "tags"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Tag identifier (slug) - used in API and database references
    name: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
        index=True,
        comment="Tag identifier (slug), e.g., 'hot_lead'",
    )

    # Display label - shown in UI
    label: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Display label, e.g., 'Hot Lead'",
    )

    # Optional emoji for visual display
    emoji: Mapped[Optional[str]] = mapped_column(
        String(10),
        nullable=True,
        comment="Emoji for tag, e.g., '🔥'",
    )

    # Color for UI (tailwind color names)
    color: Mapped[str] = mapped_column(
        String(20),
        default="gray",
        nullable=False,
        comment="Color for UI display, e.g., 'orange', 'blue', 'green'",
    )

    # Soft delete flag
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Whether this tag is active (soft delete)",
    )

    # Audit fields
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    created_by_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        comment="Agent who created this tag",
    )

    def __repr__(self) -> str:
        return f"<Tag(name='{self.name}', label='{self.label}', emoji='{self.emoji}')>"

    def to_dict(self) -> dict:
        """Convert tag to dictionary for API response."""
        return {
            "id": str(self.id),
            "name": self.name,
            "label": self.label,
            "emoji": self.emoji,
            "color": self.color,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
