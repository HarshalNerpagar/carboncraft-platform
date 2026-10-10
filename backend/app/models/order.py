"""
CarbonCraft AI System - Order Model

Tracks customer orders for metal cards.
Extended with full CRM functionality for unified dashboard.
"""

import enum
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Enum, ForeignKey, Index, Integer, Numeric, String, Text, func, text, select, or_
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, column_property

from app.core.database import Base
from app.models.order_attachment import OrderAttachment as AttachmentRecord

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.brand import Brand
    from app.models.conversation import Conversation
    from app.models.customer import Customer
    from app.models.order_attachment import OrderAttachment
    from app.models.order_item import OrderItem
    from app.models.payment import Payment
    from app.models.product import Product
    from app.models.shipment import Shipment


class OrderStatus(str, enum.Enum):
    """Order fulfillment status - extended for full workflow."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    ADVANCE_RECEIVED = "advance_received"
    DESIGN_PENDING = "design_pending"
    DESIGN_APPROVED = "design_approved"
    IN_PRODUCTION = "in_production"
    QUALITY_CHECK = "quality_check"
    READY_TO_SHIP = "ready_to_ship"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class CardType(str, enum.Enum):
    """Available metal card types."""

    # Original types from CarbonCraft
    MATTE_BLACK = "matte_black"
    GLOSSY = "glossy"
    GOLD = "gold"
    ROSE_GOLD = "rose_gold"
    CUSTOM = "custom"

    # Extended types
    AMERICAN_EXPRESS = "american_express"
    WEBSITE_DESIGN = "website_design"
    CUSTOM_DESIGN = "custom_design"
    NFC = "nfc"


class ServiceType(str, enum.Enum):
    """Service type for order."""

    DIY = "diy"  # Customer transfers chip themselves
    FULL_SERVICE = "full_service"  # CarbonCraft handles everything


class PaymentStatus(str, enum.Enum):
    """Payment status for order."""

    PENDING = "pending"
    ADVANCE_PAID = "advance_paid"
    FULLY_PAID = "fully_paid"
    COD = "cod"  # Cash on delivery
    REFUNDED = "refunded"


class OrderSource(str, enum.Enum):
    """Source of order creation."""

    WEBSITE = "website"
    WHATSAPP = "whatsapp"
    INSTAGRAM = "instagram"
    DASHBOARD = "dashboard"  # Created manually by agent


class OrderCreatedByType(str, enum.Enum):
    """Who created the order - for tracking and incentives."""

    WEBSITE = "website"      # Customer ordered directly from website
    AGENT = "agent"          # Agent created order from dashboard
    SYSTEM = "system"        # System-generated (WhatsApp payment flow, etc.)


class Order(Base):
    """
    Order model for tracking metal card orders.

    Links to customer and originating conversation.
    Tracks pricing, status, shipping, and full CRM details.
    """

    __tablename__ = "orders"

    __table_args__ = (
        CheckConstraint('card_quantity IS NULL OR card_quantity > 0', name='ck_order_card_quantity'),
        # At most ONE order per Razorpay order — the hard DB backstop that makes the
        # website success-callback and the Razorpay webhook converge onto a single order
        # instead of duplicating it. Partial so the many non-website orders (NULL
        # razorpay_order_id) are unaffected. Also serves equality lookups by id.
        Index(
            "uq_orders_razorpay_order_id",
            "razorpay_order_id",
            unique=True,
            postgresql_where=text("razorpay_order_id IS NOT NULL"),
        ),
    )

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    has_payment_proof: Mapped[bool] = column_property(select(AttachmentRecord.id).where(
        AttachmentRecord.order_id == id, AttachmentRecord.is_payment_proof.is_(True)
    ).correlate_except(AttachmentRecord).exists())
    payment_screenshot_verification_needed: Mapped[bool] = column_property(select(AttachmentRecord.id).where(
        AttachmentRecord.order_id == id, AttachmentRecord.is_payment_proof.is_(True),
        AttachmentRecord.storage_provider == 'mira_payment_proof',
        AttachmentRecord.payment_proof_reviewed_at.is_(None),
        or_(AttachmentRecord.receipt_metadata['payment_state'].astext.is_(None),
            AttachmentRecord.receipt_metadata['payment_state'].astext != 'failed')
    ).correlate_except(AttachmentRecord).exists())

    # Order Number (human-readable, unique)
    order_number: Mapped[Optional[str]] = mapped_column(
        String(20),
        unique=True,
        index=True,
        nullable=True,
        comment="Human-readable order number: CC-YYMM-NNNN",
    )

    # Foreign Keys
    customer_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    brand_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Brand this order belongs to",
    )
    conversation_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    agent_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        comment="Agent currently assigned to handle the order",
    )
    created_by_agent_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Agent who CREATED the order (for incentive tracking)",
    )
    verified_by_agent_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        comment="Admin/supervisor who verified the order",
    )
    product_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        comment="Primary product for this order",
    )

    # Order Creation Tracking (for anti-cheat and audit)
    created_by_type: Mapped[OrderCreatedByType] = mapped_column(
        Enum(OrderCreatedByType, values_callable=lambda x: [e.value for e in x]),
        default=OrderCreatedByType.WEBSITE,
        nullable=False,
        comment="Who created: website, agent, or system",
    )
    creation_ip_address: Mapped[Optional[str]] = mapped_column(
        String(45),
        nullable=True,
        comment="IP address when order was created (for audit)",
    )
    flagged_for_review: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Flagged for admin review (suspicious activity)",
    )
    flag_reason: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Reason for flagging",
    )
    awaiting_payment_verification: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Agent QR/UPI order whose advance screenshot a supervisor must verify",
    )

    # Order Details
    card_type: Mapped[CardType] = mapped_column(
        Enum(CardType, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
    )
    service_type: Mapped[ServiceType] = mapped_column(
        Enum(ServiceType, values_callable=lambda x: [e.value for e in x]),
        default=ServiceType.DIY,
        nullable=False,
    )
    card_design: Mapped[Optional[str]] = mapped_column(
        String(200),
        nullable=True,
        comment="Product/design name (e.g., 'Matte Black Metal Card')",
    )
    design_description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Custom design details if applicable",
    )
    customization_notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Special customization requests",
    )
    name_on_card: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Name to be engraved on the card",
    )
    name_position: Mapped[Optional[str]] = mapped_column(
        String(20),
        default="front",
        nullable=True,
        comment="Position of name: front, back",
    )

    # --- Card details to engrave (self-serve card-details page) ---
    # Sensitive fields are stored ENCRYPTED at rest (app/core/crypto.py). The
    # engraved name reuses name_on_card above; note + timestamp are plaintext.
    card_number_enc: Mapped[Optional[str]] = mapped_column(
        String(512), nullable=True, comment="Encrypted card number to engrave"
    )
    card_expiry_enc: Mapped[Optional[str]] = mapped_column(
        String(256), nullable=True, comment="Encrypted expiry to engrave"
    )
    card_cvv_enc: Mapped[Optional[str]] = mapped_column(
        String(256), nullable=True, comment="Encrypted CVV to engrave"
    )
    card_front_code_enc: Mapped[Optional[str]] = mapped_column(
        String(256), nullable=True, comment="Encrypted front 4-digit code to engrave"
    )
    card_engraving_note: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True, comment="Customer note before printing"
    )
    card_member_since: Mapped[Optional[str]] = mapped_column(
        String(8), nullable=True, comment="Member-since 2-digit year to engrave (e.g. 26)"
    )
    card_details_submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the customer submitted card-engraving details",
    )

    # Status
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus, values_callable=lambda x: [e.value for e in x]),
        default=OrderStatus.PENDING,
        nullable=False,
    )
    payment_status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, values_callable=lambda x: [e.value for e in x]),
        default=PaymentStatus.PENDING,
        nullable=False,
    )

    # Pricing (in INR)
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
        comment="Subtotal before discount",
    )
    discount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        default=Decimal("0.00"),
        nullable=False,
        comment="Discount amount",
    )
    discount_code: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        comment="Applied discount/coupon code",
    )
    original_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(10, 2),
        nullable=True,
        comment="Original catalog price before any discount (for audit trail)",
    )
    discount_reason: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="Reason for discount: price_objection, loyalty, authorized_code, etc.",
    )
    quote_verified: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Agent verified conversation history before agreeing to price claim",
    )
    currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR", nullable=False)
    market: Mapped[str] = mapped_column(String(2), default="IN", server_default="IN", nullable=False)
    shipping_country: Mapped[str] = mapped_column(String(2), default="IN", server_default="IN", nullable=False)

    amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Total order amount in INR (after discount)",
    )
    advance_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        default=Decimal("1000.00"),
        nullable=False,
        comment="Required advance payment",
    )
    advance_paid: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        default=Decimal("0.00"),
        nullable=False,
        comment="Advance payment received",
    )
    balance_paid: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        default=Decimal("0.00"),
        nullable=False,
        comment="Balance payment received",
    )

    # Exact quantity captured on creation; legacy records stay unknown.
    card_quantity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Shipping Details
    shipping_name: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Recipient name for shipping",
    )
    shipping_phone: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        comment="Contact phone for shipping",
    )
    shipping_address: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Full shipping address",
    )
    shipping_city: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    shipping_state: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    shipping_pincode: Mapped[Optional[str]] = mapped_column(
        String(10),
        nullable=True,
    )
    tracking_number: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Courier tracking number",
    )
    courier: Mapped[Optional[str]] = mapped_column(
        String(50),
        default="Delhivery",
        nullable=True,
        comment="Courier service provider",
    )
    estimated_delivery: Mapped[Optional[date]] = mapped_column(
        Date,
        nullable=True,
        comment="Estimated delivery date",
    )

    # Shiprocket Integration
    shiprocket_order_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        index=True,
        comment="Shiprocket order ID",
    )
    shiprocket_shipment_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        comment="Shiprocket shipment ID",
    )
    shipping_mode: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        comment="Shipping mode: pickup or delivery",
    )
    shipping_landmark: Mapped[Optional[str]] = mapped_column(
        String(200),
        nullable=True,
        comment="Shipping landmark for address",
    )

    # Consolidated shipment this order is part of (N orders -> 1 Shipment/AWB).
    # The per-order shiprocket_*/tracking_number/courier columns above are kept as
    # denormalized mirrors written from the shipment, so existing order views work.
    shipment_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("shipments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Shipment grouping this order (one AWB for N orders)",
    )

    # Razorpay Integration
    # Uniqueness (partial) is enforced by the uq_orders_razorpay_order_id index in
    # __table_args__ — which also serves lookups, so no separate plain index here.
    razorpay_order_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Razorpay order ID",
    )
    razorpay_payment_id: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Razorpay payment ID for advance",
    )

    # Source Tracking
    source: Mapped[OrderSource] = mapped_column(
        Enum(OrderSource, values_callable=lambda x: [e.value for e in x]),
        default=OrderSource.WEBSITE,
        nullable=False,
        comment="Where the order originated",
    )

    # Internal Notes
    pickup_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    acquisition: Mapped[Optional[dict]] = mapped_column(
        JSONB, nullable=True,
        comment="First website acquisition labels; browser-reported provenance, no customer data",
    )

    internal_notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Internal notes for agents",
    )

    # Priority flag
    is_priority: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Flag for priority orders",
    )

    # Timestamps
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
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When order was confirmed",
    )
    production_started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When production started",
    )
    shipped_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When order was shipped",
    )
    delivered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When order was delivered",
    )

    # Relationships
    customer: Mapped["Customer"] = relationship(
        "Customer",
        back_populates="orders",
    )
    brand: Mapped[Optional["Brand"]] = relationship("Brand")
    shipment: Mapped[Optional["Shipment"]] = relationship(
        "Shipment",
        back_populates="orders",
        foreign_keys=[shipment_id],
    )
    conversation: Mapped[Optional["Conversation"]] = relationship(
        "Conversation",
        back_populates="orders",
    )
    agent: Mapped[Optional["Agent"]] = relationship(
        "Agent",
        back_populates="orders",
        foreign_keys=[agent_id],
    )
    created_by_agent: Mapped[Optional["Agent"]] = relationship(
        "Agent",
        foreign_keys=[created_by_agent_id],
        lazy="selectin",
    )
    verified_by_agent: Mapped[Optional["Agent"]] = relationship(
        "Agent",
        foreign_keys=[verified_by_agent_id],
        lazy="selectin",
    )
    product: Mapped[Optional["Product"]] = relationship(
        "Product",
        back_populates="orders",
    )
    payments: Mapped[List["Payment"]] = relationship(
        "Payment",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    items: Mapped[List["OrderItem"]] = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    attachments: Mapped[List["OrderAttachment"]] = relationship(
        "OrderAttachment",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    @property
    def balance_due(self) -> Decimal:
        """Calculate remaining balance."""
        return self.amount - self.advance_paid - self.balance_paid

    @property
    def is_fully_paid(self) -> bool:
        """Check if order is fully paid."""
        return self.balance_due <= Decimal("0.00")

    @property
    def is_cod(self) -> bool:
        """Cash-on-delivery order — payment is collected at delivery, not before dispatch."""
        return self.payment_status == PaymentStatus.COD

    @property
    def total_paid(self) -> Decimal:
        """Calculate total amount paid."""
        return self.advance_paid + self.balance_paid

    def __repr__(self) -> str:
        order_num = self.order_number or str(self.id)[:8]
        return f"<Order({order_num}, card={self.card_type.value}, status={self.status.value})>"
