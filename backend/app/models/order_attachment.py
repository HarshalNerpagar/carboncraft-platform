"""
CarbonCraft AI System - Order Attachment Model

File attachments for orders (card images, documents, audio).
"""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.order import Order


class AttachmentType(str, enum.Enum):
    """Type of attachment."""

    IMAGE = "image"  # Card photos, design references
    AUDIO = "audio"  # Voice notes
    DOCUMENT = "document"  # PDFs, documents
    VIDEO = "video"  # Video messages


class CardSide(str, enum.Enum):
    """Side of card for images."""

    FRONT = "front"
    BACK = "back"
    OTHER = "other"


class OrderAttachment(Base):
    """
    Order attachment model for file uploads.

    Stores card images, voice notes, and documents related to orders.
    Files are stored externally; this table stores metadata.
    """

    __tablename__ = "order_attachments"
    __table_args__ = (UniqueConstraint('order_id', 'source_message_id', name='uq_order_attachment_source_message'),)

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Foreign Key (nullable for pre-upload before order creation)
    order_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    # File Info
    file_type: Mapped[AttachmentType] = mapped_column(
        Enum(AttachmentType, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        comment="Type of file: image, audio, document, video",
    )
    file_path: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        comment="Path to file in storage",
    )
    file_name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        comment="Original filename",
    )
    file_size: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        comment="File size in bytes",
    )
    mime_type: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="MIME type of the file",
    )

    # Storage Info
    storage_provider: Mapped[str] = mapped_column(
        String(50),
        default="local",
        nullable=False,
        comment="Storage provider: local, s3, cloudinary",
    )
    public_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Public URL for accessing the file",
    )

    # Card-specific Fields
    card_side: Mapped[Optional[CardSide]] = mapped_column(
        Enum(CardSide, values_callable=lambda x: [e.value for e in x]),
        nullable=True,
        comment="Which side of card (for card images)",
    )

    # Description
    description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Description or notes about the attachment",
    )

    # Payment proof: True when this attachment is a customer's payment screenshot
    # (UPI/QR advance) awaiting/used for supervisor verification — distinguishes it
    # from card photos so the dashboard can surface it on the order for verification.
    is_payment_proof: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="True if this is a payment screenshot (for manual advance verification)",
    )

    source_message_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey('messages.id', ondelete='SET NULL'), nullable=True,
    )
    payment_proof_reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    receipt_metadata: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    # WhatsApp Integration
    whatsapp_media_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="WhatsApp media ID if received via WhatsApp",
    )

    # Timestamps
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    order: Mapped[Optional["Order"]] = relationship(
        "Order",
        back_populates="attachments",
    )

    @property
    def is_image(self) -> bool:
        """Check if attachment is an image."""
        return self.file_type == AttachmentType.IMAGE

    @property
    def file_size_mb(self) -> float:
        """Get file size in MB."""
        if self.file_size:
            return round(self.file_size / (1024 * 1024), 2)
        return 0.0

    def __repr__(self) -> str:
        return f"<OrderAttachment({self.file_name}, {self.file_type.value})>"
