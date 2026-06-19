"""
CarbonCraft AI System - Payment Model

Tracks payment transactions for orders.
"""

import enum
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.brand import Brand
    from app.models.order import Order


class PaymentType(str, enum.Enum):
    """Type of payment transaction."""

    ADVANCE = "advance"  # Initial advance payment
    BALANCE = "balance"  # Remaining balance payment
    FULL = "full"  # Full payment at once
    REFUND = "refund"  # Refund transaction


class TransactionStatus(str, enum.Enum):
    """Status of payment transaction."""

    PENDING = "pending"  # Payment initiated but not confirmed
    SUCCESS = "success"  # Payment successful
    FAILED = "failed"  # Payment failed
    REFUNDED = "refunded"  # Payment refunded


class PaymentMethod(str, enum.Enum):
    """Payment method used."""

    UPI = "upi"
    CARD = "card"
    NETBANKING = "netbanking"
    WALLET = "wallet"
    COD = "cod"  # Cash on Delivery
    BANK_TRANSFER = "bank_transfer"  # Direct bank transfer


class Payment(Base):
    """
    Payment model for tracking all payment transactions.

    Records individual payment transactions linked to orders.
    Stores Razorpay details and payment verification status.
    """

    __tablename__ = "payments"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Foreign Key
    order_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    brand_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Brand this payment belongs to (denormalized from order)",
    )

    # Amount
    amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Payment amount in INR",
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        default="INR",
        nullable=False,
        comment="Currency code",
    )

    # Payment Details
    payment_type: Mapped[PaymentType] = mapped_column(
        Enum(PaymentType, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        comment="Type of payment: advance, balance, full, refund",
    )
    status: Mapped[TransactionStatus] = mapped_column(
        Enum(TransactionStatus, values_callable=lambda x: [e.value for e in x]),
        default=TransactionStatus.PENDING,
        nullable=False,
        comment="Transaction status",
    )
    method: Mapped[Optional[PaymentMethod]] = mapped_column(
        Enum(PaymentMethod, values_callable=lambda x: [e.value for e in x]),
        nullable=True,
        comment="Payment method used",
    )

    # Razorpay Details
    razorpay_payment_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        index=True,
        comment="Razorpay payment ID",
    )
    razorpay_order_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        index=True,
        comment="Razorpay order ID",
    )
    razorpay_signature: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="Razorpay signature for verification",
    )

    # Payment Link (for WhatsApp sharing)
    payment_link: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Razorpay payment link URL",
    )
    payment_link_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Razorpay payment link ID",
    )

    # Bank Transfer Details (for manual verification)
    bank_reference: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Bank reference number for transfers",
    )
    upi_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="UPI ID used for payment",
    )

    # Verified amount from payment gateway (audit trail)
    verified_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(10, 2),
        nullable=True,
        comment="Amount verified from Razorpay API (for audit trail)",
    )

    # Response Data
    gateway_response: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Raw response from payment gateway",
    )
    error_code: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        comment="Error code if payment failed",
    )
    error_description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Error description if payment failed",
    )

    # Notes
    notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Additional notes about the payment",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When payment was verified",
    )
    refunded_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When payment was refunded",
    )

    # Relationships
    order: Mapped["Order"] = relationship(
        "Order",
        back_populates="payments",
    )
    brand: Mapped[Optional["Brand"]] = relationship("Brand")

    @property
    def is_successful(self) -> bool:
        """Check if payment was successful."""
        return self.status == TransactionStatus.SUCCESS

    @property
    def is_verified(self) -> bool:
        """Check if payment is verified."""
        return self.verified_at is not None

    def __repr__(self) -> str:
        return f"<Payment({self.id}, amount={self.amount}, status={self.status.value})>"
