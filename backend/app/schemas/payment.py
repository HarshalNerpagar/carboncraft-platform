"""
CarbonCraft AI System - Payment Schemas

Pydantic schemas for payment data validation and serialization.
"""

from datetime import datetime
from decimal import Decimal
from typing import Dict, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.payment import PaymentMethod, PaymentType, TransactionStatus


class PaymentCreate(BaseModel):
    """Schema for recording a payment."""

    order_id: UUID
    amount: Decimal = Field(..., gt=Decimal("0"), description="Payment amount in INR")
    payment_type: PaymentType = Field(..., description="Type of payment: advance, balance, full, refund")
    method: Optional[PaymentMethod] = Field(None, description="Payment method used")

    # Razorpay details
    razorpay_payment_id: Optional[str] = Field(None, max_length=100)
    razorpay_order_id: Optional[str] = Field(None, max_length=100)
    razorpay_signature: Optional[str] = Field(None, max_length=255)

    # Bank transfer details
    bank_reference: Optional[str] = Field(None, max_length=100)
    upi_id: Optional[str] = Field(None, max_length=100)

    # Notes
    notes: Optional[str] = Field(None, max_length=1000)


class PaymentVerify(BaseModel):
    """Schema for verifying Razorpay payment signature."""

    razorpay_order_id: str = Field(..., max_length=100)
    razorpay_payment_id: str = Field(..., max_length=100)
    razorpay_signature: str = Field(..., max_length=255)


class RazorpayOrderCreate(BaseModel):
    """Schema for creating a Razorpay order."""

    order_id: UUID = Field(..., description="Internal order ID")
    amount: Decimal = Field(..., gt=Decimal("0"), description="Amount in INR")
    notes: Optional[Dict[str, str]] = Field(None, description="Additional notes for Razorpay")


class PaymentResponse(BaseModel):
    """Payment response schema."""

    id: UUID
    order_id: UUID
    order_number: Optional[str] = None  # From related order
    amount: Decimal
    currency: str = "INR"
    payment_type: PaymentType
    status: TransactionStatus
    method: Optional[PaymentMethod] = None

    # Razorpay details
    razorpay_payment_id: Optional[str] = None
    razorpay_order_id: Optional[str] = None

    # Bank details
    bank_reference: Optional[str] = None
    upi_id: Optional[str] = None

    # Payment link
    payment_link: Optional[str] = None

    # Notes
    notes: Optional[str] = None

    # Timestamps
    created_at: datetime
    verified_at: Optional[datetime] = None
    refunded_at: Optional[datetime] = None

    model_config = {"from_attributes": True}

    @classmethod
    def from_payment(cls, payment) -> "PaymentResponse":
        """Create response from payment model with order_number populated."""
        data = {
            "id": payment.id,
            "order_id": payment.order_id,
            "order_number": payment.order.order_number if payment.order else None,
            "amount": payment.amount,
            "currency": "INR",
            "payment_type": payment.payment_type,
            "status": payment.status,
            "method": payment.method,
            "razorpay_payment_id": payment.razorpay_payment_id,
            "razorpay_order_id": payment.razorpay_order_id,
            "bank_reference": payment.bank_reference,
            "upi_id": payment.upi_id,
            "payment_link": payment.payment_link,
            "notes": payment.notes,
            "created_at": payment.created_at,
            "verified_at": payment.verified_at,
            "refunded_at": payment.refunded_at,
        }
        return cls(**data)


class PaymentLinkCreate(BaseModel):
    """Schema for creating a payment link."""

    order_id: UUID
    amount: Decimal = Field(..., gt=Decimal("0"))
    description: Optional[str] = Field(None, max_length=200)
    customer_name: Optional[str] = Field(None, max_length=100)
    customer_phone: Optional[str] = Field(None, max_length=15)
    customer_email: Optional[str] = Field(None, max_length=255)


class PaymentLinkResponse(BaseModel):
    """Response for generated payment link."""

    payment_link: str
    payment_link_id: str
    amount: Decimal
    order_id: UUID
    short_url: Optional[str] = None
    expires_at: Optional[datetime] = None


class RazorpayOrderResponse(BaseModel):
    """Response from Razorpay order creation."""

    razorpay_order_id: str
    amount: int  # Amount in paise
    currency: str = "INR"
    receipt: str  # Internal order number
    status: str
    key_id: str  # Razorpay key ID for frontend


class PaymentStats(BaseModel):
    """Payment statistics for dashboard."""

    total_collected: Decimal
    today_collected: Decimal
    pending_advance: Decimal
    pending_balance: Decimal
    total_refunded: Decimal
