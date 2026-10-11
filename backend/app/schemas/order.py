"""
CarbonCraft AI System - Order Schemas

Pydantic schemas for order data validation and serialization.
Extended for CRM functionality.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, computed_field, field_validator

from app.models.order import CardType, OrderCreatedByType, OrderSource, OrderStatus, PaymentStatus, ServiceType
from app.schemas.shipment import ShipmentSummary
from app.schemas.acquisition import WebsiteAcquisition
from app.utils.phone import normalize_phone_for_db


# ============ Basic Nested Schemas ============

class CustomerBasic(BaseModel):
    """Basic customer info for order responses."""
    id: UUID
    name: Optional[str] = None
    phone: str
    email: Optional[str] = None

    model_config = {"from_attributes": True}


class ProductBasic(BaseModel):
    """Basic product info for order responses."""
    id: UUID
    name: str
    sku: str
    final_price: Decimal

    model_config = {"from_attributes": True}


class AgentBasic(BaseModel):
    """Basic agent info for order created_by responses."""
    id: UUID
    name: str

    model_config = {"from_attributes": True}


class BrandBasic(BaseModel):
    """Basic brand info for order responses (multi-brand differentiation)."""
    id: UUID
    slug: str
    name: str
    color: Optional[str] = None

    model_config = {"from_attributes": True}


# ============ Order Base Schemas ============

class OrderBase(BaseModel):
    """Base order schema with shared fields."""

    card_type: CardType = Field(..., examples=[CardType.AMERICAN_EXPRESS])
    design_description: Optional[str] = Field(
        None,
        max_length=1000,
        examples=["Custom logo on front, name engraved on back"],
    )


class OrderCreate(BaseModel):
    """Schema for creating a new order (extended for CRM).

    Supports both dashboard creation (minimal fields) and website creation (full fields).
    """

    currency: str = Field(default="INR", pattern="^(INR|AED)$")
    market: str = Field(default="IN", pattern="^(IN|AE)$")
    shipping_country: str = Field(default="IN", pattern="^(IN|AE)$")

    # Customer (either existing ID or new customer info)
    customer_id: Optional[UUID] = None
    customer_name: Optional[str] = Field(None, max_length=100)
    customer_phone: Optional[str] = Field(None, max_length=32)

    @field_validator("customer_phone")
    @classmethod
    def validate_customer_phone(cls, value: Optional[str]) -> Optional[str]:
        return normalize_phone_for_db(value) if value else None

    customer_email: Optional[str] = Field(None, max_length=255)

    # Link to conversation (for WhatsApp orders)
    conversation_id: Optional[UUID] = None

    # Brand this order belongs to (multi-brand commerce)
    brand_id: Optional[UUID] = None

    # Order details
    card_type: CardType = Field(..., examples=[CardType.AMERICAN_EXPRESS])
    service_type: ServiceType = Field(default=ServiceType.DIY)
    product_id: Optional[UUID] = None
    card_design: Optional[str] = Field(None, max_length=200, description="Product/design name")
    design_description: Optional[str] = Field(None, max_length=1000)
    customization_notes: Optional[str] = Field(None, max_length=2000)
    name_on_card: Optional[str] = Field(None, max_length=100)
    name_position: str = Field(default="front", pattern="^(front|back)$")

    # Shipping (optional for dashboard creation, can be added later)
    shipping_name: Optional[str] = Field(None, max_length=100)
    shipping_phone: Optional[str] = Field(None, max_length=15)
    shipping_address: Optional[str] = Field(None, max_length=500)
    shipping_city: Optional[str] = Field(None, max_length=100)
    shipping_state: Optional[str] = Field(None, max_length=100)
    shipping_pincode: Optional[str] = Field(None, max_length=10)

    # Pricing - made more flexible for dashboard
    subtotal: Optional[Decimal] = Field(None, ge=Decimal("0"))
    unit_price: Optional[Decimal] = Field(None, ge=Decimal("0"), description="Unit price for dashboard")
    quantity: int = Field(default=1, ge=1)
    discount: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    discount_amount: Optional[Decimal] = Field(None, ge=Decimal("0"), description="Alias for discount")
    discount_code: Optional[str] = Field(None, max_length=50)

    # Payment
    payment_option: str = Field(
        default="advance",
        pattern="^(advance|full|cod)$",
        description="Payment option: advance (₹1000), full, or cod"
    )
    advance_payment: Optional[Decimal] = Field(None, ge=Decimal("0"), description="Advance payment amount received")
    # Website checkout's actual online advance (tier deposit + upfront add-ons).
    # When set, overrides the legacy ₹1,000 default in the advance/cod math.
    website_advance_amount: Optional[Decimal] = Field(None, ge=Decimal("0"))
    # Internal website builder sets this until the payment service verifies capture.
    website_payment_unverified: bool = False
    razorpay_payment_id: Optional[str] = None
    razorpay_order_id: Optional[str] = None

    # Source
    source: str = Field(default="dashboard")
    pickup_requested: bool = False
    acquisition: Optional[WebsiteAcquisition] = None

    # Special instructions (from dashboard)
    special_instructions: Optional[str] = Field(None, max_length=2000)

    # WhatsApp Payment Request (send payment link via WhatsApp after order creation)
    send_whatsapp_payment: bool = Field(
        default=False,
        description="Send WhatsApp payment request to customer after order creation"
    )


class OrderUpdate(BaseModel):
    """Schema for updating order information."""

    status: Optional[OrderStatus] = None
    payment_status: Optional[PaymentStatus] = None
    service_type: Optional[ServiceType] = None
    customization_notes: Optional[str] = Field(None, max_length=2000)
    name_on_card: Optional[str] = Field(None, max_length=100)
    name_position: Optional[str] = Field(None, pattern="^(front|back)$")

    # Shipping updates
    shipping_name: Optional[str] = Field(None, max_length=100)
    shipping_phone: Optional[str] = Field(None, max_length=15)
    shipping_address: Optional[str] = Field(None, max_length=500)
    shipping_city: Optional[str] = Field(None, max_length=100)
    shipping_state: Optional[str] = Field(None, max_length=100)
    shipping_pincode: Optional[str] = Field(None, max_length=10)

    # Tracking
    tracking_number: Optional[str] = Field(None, max_length=100)
    courier: Optional[str] = Field(None, max_length=50)

    # Notes
    internal_notes: Optional[str] = Field(None, max_length=5000)
    is_priority: Optional[bool] = None

    model_config = {"from_attributes": True}


class OrderStatusUpdate(BaseModel):
    """Schema for order status update."""
    status: OrderStatus
    notes: Optional[str] = Field(None, max_length=500)
    tracking_number: Optional[str] = Field(None, max_length=100, description="Required when status is 'shipped'")


class OrderTrackingUpdate(BaseModel):
    """Schema for adding tracking info."""
    tracking_number: str = Field(..., max_length=100)
    courier: str = Field(default="Delhivery", max_length=50)


class OrderResponse(BaseModel):
    currency: str = "INR"
    market: str = "IN"
    shipping_country: str = "IN"

    """Full order response schema (extended for CRM)."""

    id: UUID
    order_number: Optional[str] = None
    status: OrderStatus
    service_type: ServiceType
    payment_status: PaymentStatus

    # Customer (nested)
    customer: CustomerBasic
    customer_id: UUID

    # Product/Design
    card_type: CardType
    card_design: str
    design_description: Optional[str] = None
    customization_notes: Optional[str] = None
    name_on_card: Optional[str] = None
    name_position: Optional[str] = None
    # Card-engraving details: only a presence flag + the plaintext note here; the
    # sensitive values come solely from the auth-gated reveal endpoint.
    has_card_details: bool = False
    card_engraving_note: Optional[str] = None
    card_member_since: Optional[str] = None
    card_details_submitted_at: Optional[datetime] = None

    # QR-order verification: the customer's payment-screenshot URL + whether this
    # agent-created order is still awaiting supervisor payment verification.
    payment_proof_url: Optional[str] = None
    needs_payment_verification: bool = False
    has_payment_proof: bool = False
    payment_screenshot_verification_needed: bool = False
    payment_proof_attachment_id: Optional[UUID] = None
    payment_proof_received_at: Optional[datetime] = None
    post_payment_followup: Optional[dict] = None

    # Pricing
    subtotal: Decimal
    discount: Decimal
    amount: Decimal  # Total after discount

    @computed_field
    @property
    def total(self) -> Decimal:
        """Alias for amount (total after discount)."""
        return self.amount

    advance_amount: Decimal
    advance_paid: Decimal
    balance_paid: Decimal

    @computed_field
    @property
    def balance_amount(self) -> Decimal:
        """Calculate remaining balance."""
        return self.amount - self.advance_paid - self.balance_paid

    @computed_field
    @property
    def is_fully_paid(self) -> bool:
        """Check if order is fully paid."""
        return self.balance_amount <= Decimal("0.00")

    # Shipping
    shipping_name: Optional[str] = None
    shipping_phone: Optional[str] = None
    shipping_landmark: Optional[str] = None
    shipping_address: Optional[str] = None
    shipping_city: Optional[str] = None
    shipping_state: Optional[str] = None
    shipping_pincode: Optional[str] = None
    tracking_number: Optional[str] = None
    courier: Optional[str] = None
    estimated_delivery: Optional[date] = None

    # Consolidated Shiprocket shipment (drives the OrderDetails ShipmentPanel)
    shipment_id: Optional[UUID] = None
    shipment: Optional[ShipmentSummary] = None

    # Razorpay
    razorpay_order_id: Optional[str] = None
    razorpay_payment_id: Optional[str] = None

    # Dates
    created_at: datetime
    updated_at: datetime
    confirmed_at: Optional[datetime] = None
    shipped_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None

    # Source & Links
    source: OrderSource
    conversation_id: Optional[UUID] = None
    agent_id: Optional[UUID] = None

    # Flags
    is_priority: bool = False
    flagged_for_review: bool = False
    flag_reason: Optional[str] = None

    # Created By tracking
    created_by_type: Optional[OrderCreatedByType] = None
    created_by_agent: Optional[AgentBasic] = None

    # Brand (which business this order belongs to — for dashboard differentiation)
    brand: Optional[BrandBasic] = None

    model_config = {"from_attributes": True}


class OrderListResponse(BaseModel):
    """Paginated order list response."""
    orders: List[OrderResponse]
    total: int
    page: int
    per_page: int
    total_pages: int


class OrderStats(BaseModel):
    """Order statistics for dashboard."""
    total_orders: int
    pending_orders: int
    in_production: int
    shipped_today: int
    delivered_today: int

    total_revenue: Decimal
    today_revenue: Decimal
    pending_payments: Decimal

    # Agent QR orders awaiting supervisor payment verification.
    needs_verification_count: int = 0

    conversion_rate: float = 0.0  # orders from WhatsApp / total leads


class OrderSummary(BaseModel):
    """Minimal order info for lists."""

    id: UUID
    order_number: Optional[str] = None
    card_type: CardType
    amount: Decimal
    status: OrderStatus
    payment_status: PaymentStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class OrderWithCustomer(OrderResponse):
    """Order response with customer info (legacy compatibility)."""

    customer_name: Optional[str] = None
    customer_phone: str

    model_config = {"from_attributes": True}


# ===========================================
# Card Pricing Reference
# ===========================================


class CardPricing(BaseModel):
    """Card type pricing information."""

    card_type: CardType
    name: str
    base_price: Decimal
    description: str

    model_config = {"frozen": True}


# Standard pricing (as per CLAUDE.md)
CARD_PRICING = [
    CardPricing(
        card_type=CardType.MATTE_BLACK,
        name="Matte Black Metal Card",
        base_price=Decimal("2999.00"),
        description="Most popular choice with elegant matte finish",
    ),
    CardPricing(
        card_type=CardType.GLOSSY,
        name="Glossy Finish Metal Card",
        base_price=Decimal("3499.00"),
        description="Shiny glossy finish for a premium look",
    ),
    CardPricing(
        card_type=CardType.GOLD,
        name="Gold Metal Card",
        base_price=Decimal("4999.00"),
        description="Luxurious gold finish",
    ),
    CardPricing(
        card_type=CardType.ROSE_GOLD,
        name="Rose Gold Metal Card",
        base_price=Decimal("5999.00"),
        description="Elegant rose gold finish",
    ),
    CardPricing(
        card_type=CardType.CUSTOM,
        name="Custom Design Card",
        base_price=Decimal("2999.00"),
        description="Custom design starting from base price, +₹200-500 for complex designs",
    ),
]


def get_card_price(card_type: CardType) -> Decimal:
    """Get base price for a card type."""
    for pricing in CARD_PRICING:
        if pricing.card_type == card_type:
            return pricing.base_price
    return Decimal("2999.00")  # Default to matte black price
