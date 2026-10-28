"""
CarbonCraft AI System - Channel Model

A Channel is one connected messaging account belonging to a Brand — e.g. a
specific WhatsApp Cloud API number (identified by its Meta phone_number_id) or
(future) an Instagram account. It is the routing source of truth: inbound
webhooks are matched to a Channel by phone_number_id, and outbound replies are
sent using the Channel's identity (number + token) so an agent can never reply
from the wrong brand's number.

This is a DB-backed registry: adding a new brand's number later is inserting a
row, not a code change.
"""

from datetime import datetime, timezone
from typing import TYPE_CHECKING, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.conversation import ConversationChannel

if TYPE_CHECKING:
    from app.models.brand import Brand
    from app.models.comment import Comment


class Channel(Base):
    """
    A connected messaging account (one WhatsApp number / Instagram account).

    The channel_type reuses ConversationChannel (whatsapp/instagram). For
    WhatsApp, external_id is the Meta phone_number_id. access_token is an
    optional per-channel override; when null the shared settings.whatsapp_token
    is used (valid when all numbers live under one Meta App/WABA).
    """

    __tablename__ = "channels"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Owning brand
    brand_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # Channel type (reuses the conversation channel enum)
    channel_type: Mapped[ConversationChannel] = mapped_column(
        Enum(ConversationChannel, values_callable=lambda x: [e.value for e in x]),
        default=ConversationChannel.WHATSAPP,
        nullable=False,
    )

    # Provider account identifier. For WhatsApp this is the Meta phone_number_id;
    # this is what inbound webhooks are matched against.
    phone_number_id: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
        comment="Meta phone_number_id (WhatsApp) used to route inbound webhooks",
    )

    # Human-readable number/handle for display in the dashboard
    display_phone_number: Mapped[Optional[str]] = mapped_column(
        String(32),
        nullable=True,
        comment="Display number/handle, e.g., '+91 98765 43210'",
    )

    # Optional per-channel access token override (falls back to settings.whatsapp_token)
    access_token: Mapped[Optional[str]] = mapped_column(
        String(512),
        nullable=True,
        comment="Per-channel access token override; null = use shared settings token",
    )

    # Soft delete / disable flag
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Whether this channel is active for routing",
    )

    # Auto-greeting: a one-time first-touch reply sent when a customer messages.
    # Deterministic (not AI) — just acknowledges + sets expectations; a human still
    # handles the conversation. Configurable per channel (WhatsApp vs Instagram).
    greeting_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether to auto-send a greeting on first contact for this channel",
    )
    greeting_message: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Greeting text sent to new customers (per channel; WhatsApp may use *bold*)",
    )

    # Instagram-Login tokens live 60 days and must be refreshed while still valid
    # (instagram_token_service). Null for WhatsApp rows and for unknown history.
    token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    token_refreshed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Audit fields
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    brand: Mapped["Brand"] = relationship(
        "Brand",
        back_populates="channels",
    )
    comments: Mapped[List["Comment"]] = relationship(
        "Comment",
        back_populates="channel",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return (
            f"<Channel(type={self.channel_type.value}, "
            f"phone_number_id='{self.phone_number_id}', brand_id={self.brand_id})>"
        )

    def to_dict(self) -> dict:
        """Convert channel to dictionary for API response (token omitted)."""
        return {
            "id": str(self.id),
            "brand_id": str(self.brand_id),
            "channel_type": self.channel_type.value,
            "phone_number_id": self.phone_number_id,
            "display_phone_number": self.display_phone_number,
            "is_active": self.is_active,
        }
