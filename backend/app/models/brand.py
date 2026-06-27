"""
CarbonCraft AI System - Brand Model

A Brand is an internal business identity (e.g. CarbonCraft, Metal Express).
To the public these are independent businesses with separate storefronts and
messaging accounts; internally they are one operation sharing this dashboard.

Each Brand owns one or more Channels (connected WhatsApp numbers / Instagram
accounts) and every Conversation/Order is tagged with the Brand it belongs to.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Numeric, String
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.channel import Channel


class Brand(Base):
    """
    Internal business identity grouping one or more messaging channels.

    Brands are managed by admins. A brand can be soft-deleted by setting
    is_active=False (its channels stop routing) without losing history.
    """

    __tablename__ = "brands"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Brand identifier (slug) - stable reference used in API/config
    slug: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
        index=True,
        comment="Brand identifier (slug), e.g., 'carboncraft', 'metalexpress'",
    )

    # Display name - shown in UI
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Display name, e.g., 'CarbonCraft'",
    )

    # Color for UI chip (hex)
    color: Mapped[str] = mapped_column(
        String(20),
        default="#6b7280",
        nullable=False,
        comment="Hex color for the brand chip, e.g., '#16a34a'",
    )

    # Order-number prefix (e.g. 'CC', 'ME') so each brand has its own numbering
    order_prefix: Mapped[str] = mapped_column(
        String(8),
        default="CC",
        nullable=False,
        comment="Prefix for this brand's order numbers, e.g., 'CC', 'ME'",
    )

    # Shiprocket pickup location nickname for this brand. The full pickup/seller
    # address lives in the Shiprocket panel; we only reference the nickname so the
    # right seller/return identity prints on this brand's labels (e.g. 'work' for
    # CarbonCraft, 'MetalExpress-HQ' for MetalExpress).
    shiprocket_pickup_location: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Shiprocket registered pickup-location nickname for this brand",
    )
    # Default parcel weight (kg) used when an order has no per-item weight; the
    # create-shipment dialog can override it.
    default_weight_kg: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(7, 3),
        nullable=True,
        comment="Default per-item parcel weight in kg for this brand's shipments",
    )

    # Soft delete flag
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Whether this brand is active (soft delete)",
    )

    # Audit fields
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    channels: Mapped[List["Channel"]] = relationship(
        "Channel",
        back_populates="brand",
    )

    def __repr__(self) -> str:
        return f"<Brand(slug='{self.slug}', name='{self.name}')>"

    def to_dict(self) -> dict:
        """Convert brand to dictionary for API response."""
        return {
            "id": str(self.id),
            "slug": self.slug,
            "name": self.name,
            "color": self.color,
            "order_prefix": self.order_prefix,
            "is_active": self.is_active,
        }
