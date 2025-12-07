"""
CarbonCraft AI System - WhatsApp Payment API Endpoints

Endpoints for creating and managing WhatsApp UPI payment orders.
"""

from decimal import Decimal
from typing import Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.whatsapp_payment_service import (
    WhatsAppPaymentError,
    WhatsAppPaymentService,
    get_product_catalog,
)

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/whatsapp-payments", tags=["WhatsApp Payments"])


# =============================================================================
# Request/Response Schemas
# =============================================================================


class CreatePaymentOrderRequest(BaseModel):
    """Request schema for creating a payment order."""

    customer_phone: str = Field(
        ...,
        description="Customer phone number (10 digits, with or without country code)",
        examples=["9876543210", "919876543210"],
    )
    customer_name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Customer name",
        examples=["John Doe"],
    )
    amount: Decimal = Field(
        ...,
        ge=1,
        le=10000,
        description="Order amount in INR (1-10000)",
        examples=[2999],
    )
    product_type: str = Field(
        ...,
        description="Product type key",
        examples=["matte_black_metal", "gold_metal", "custom_design"],
    )
    description: Optional[str] = Field(
        None,
        max_length=500,
        description="Optional order description",
    )
    expiry_minutes: int = Field(
        60,
        ge=15,
        le=1440,
        description="Payment link expiry time in minutes (15-1440)",
    )

    @field_validator("customer_phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        """Validate Indian phone number format."""
        cleaned = "".join(filter(str.isdigit, v))
        if len(cleaned) == 10:
            if not cleaned[0] in "6789":
                raise ValueError("Indian mobile numbers must start with 6, 7, 8, or 9")
            return cleaned
        elif len(cleaned) == 12 and cleaned.startswith("91"):
            if not cleaned[2] in "6789":
                raise ValueError("Indian mobile numbers must start with 6, 7, 8, or 9")
            return cleaned
        else:
            raise ValueError("Phone number must be 10 digits (or 12 with 91 prefix)")
        return cleaned


class PaymentOrderResponse(BaseModel):
    """Response schema for payment order operations."""

    success: bool
    order_id: str
    order_number: str
    reference_id: str
    whatsapp_message_id: Optional[str] = None
    status: str
    amount: Optional[float] = None
    currency: Optional[str] = None
    product: Optional[str] = None
    customer_phone: Optional[str] = None
    customer_name: Optional[str] = None
    expires_at: Optional[str] = None
    payment_id: Optional[str] = None


class ResendPaymentRequest(BaseModel):
    """Request schema for resending payment message."""

    expiry_minutes: int = Field(
        60,
        ge=15,
        le=1440,
        description="New expiry time in minutes",
    )


class CancelOrderRequest(BaseModel):
    """Request schema for cancelling an order."""

    reason: Optional[str] = Field(
        None,
        max_length=200,
        description="Cancellation reason",
    )


class PaymentOrderItem(BaseModel):
    """Schema for payment order list item."""

    id: str
    order_number: str
    customer_name: str
    customer_phone: str
    amount: float
    product: Optional[str] = None
    status: str
    payment_status: str
    created_at: str
    reference_id: Optional[str] = None


class PaymentOrderListResponse(BaseModel):
    """Response schema for payment orders list."""

    orders: list[PaymentOrderItem]
    total: int
    page: int
    per_page: int
    total_pages: int


class ProductCatalogResponse(BaseModel):
    """Response schema for product catalog."""

    products: list[dict]
    expiry_options: list[dict]


# =============================================================================
# API Endpoints
# =============================================================================


@router.get("/catalog", response_model=ProductCatalogResponse)
async def get_catalog():
    """Get product catalog and configuration options."""
    return get_product_catalog()


@router.get("", response_model=PaymentOrderListResponse)
async def list_payment_orders(
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    status: Optional[str] = Query(
        default=None,
        description="Filter by payment status: pending, paid, advance_paid",
    ),
    db: AsyncSession = Depends(get_db),
):
    """
    Get paginated list of WhatsApp payment orders.

    - **page**: Page number (1-indexed)
    - **per_page**: Items per page (max 100)
    - **status**: Filter by payment status
    """
    service = WhatsAppPaymentService(db)
    result = await service.get_payment_orders(
        page=page,
        per_page=per_page,
        status=status,
    )

    return PaymentOrderListResponse(
        orders=[PaymentOrderItem(**o) for o in result["orders"]],
        total=result["total"],
        page=result["page"],
        per_page=result["per_page"],
        total_pages=result["total_pages"],
    )


@router.post("/create", response_model=PaymentOrderResponse, status_code=status.HTTP_201_CREATED)
async def create_payment_order(
    data: CreatePaymentOrderRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new payment order and send WhatsApp payment message.

    This will:
    1. Create or lookup the customer
    2. Create a new order with pending payment status
    3. Send WhatsApp order_details message with UPI payment button
    4. Return order details including reference_id for tracking

    The customer will receive a WhatsApp message with a "Review and Pay" button
    that opens their UPI app for payment.
    """
    logger.info(
        "Creating WhatsApp payment order",
        customer_phone=data.customer_phone,
        amount=float(data.amount),
        product_type=data.product_type,
    )

    service = WhatsAppPaymentService(db)

    try:
        result = await service.create_payment_order(
            customer_phone=data.customer_phone,
            customer_name=data.customer_name,
            amount=data.amount,
            product_type=data.product_type,
            description=data.description,
            expiry_minutes=data.expiry_minutes,
        )

        return PaymentOrderResponse(**result)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except WhatsAppPaymentError as e:
        logger.error(
            "WhatsApp payment error",
            error=e.message,
            error_code=e.error_code,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "message": e.message,
                "error_code": e.error_code,
                "details": e.details,
            },
        )


@router.post("/{order_id}/resend", response_model=PaymentOrderResponse)
async def resend_payment_message(
    order_id: UUID,
    data: ResendPaymentRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Resend payment message for a pending order.

    Use this if the customer didn't receive the message or the link expired.
    A new reference_id will be generated.
    """
    logger.info(
        "Resending payment message",
        order_id=str(order_id),
        expiry_minutes=data.expiry_minutes,
    )

    service = WhatsAppPaymentService(db)

    try:
        result = await service.resend_payment_message(
            order_id=order_id,
            expiry_minutes=data.expiry_minutes,
        )

        return PaymentOrderResponse(**result)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except WhatsAppPaymentError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "message": e.message,
                "error_code": e.error_code,
            },
        )


@router.post("/{order_id}/cancel", response_model=PaymentOrderResponse)
async def cancel_payment_order(
    order_id: UUID,
    data: CancelOrderRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Cancel a pending payment order.

    This will:
    1. Mark the order as cancelled
    2. Send a cancellation notification to the customer via WhatsApp
    """
    logger.info(
        "Cancelling payment order",
        order_id=str(order_id),
        reason=data.reason,
    )

    service = WhatsAppPaymentService(db)

    try:
        result = await service.cancel_payment_order(
            order_id=order_id,
            reason=data.reason,
        )

        return PaymentOrderResponse(**result)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


# =============================================================================
# Webhook Endpoint
# =============================================================================


class PaymentWebhookPayload(BaseModel):
    """Schema for WhatsApp payment webhook payload."""

    reference_id: str
    transaction_id: str
    status: str
    amount_paise: int


@router.post("/webhook/payment-status")
async def payment_status_webhook(
    payload: PaymentWebhookPayload,
    db: AsyncSession = Depends(get_db),
):
    """
    Webhook endpoint for receiving payment status updates.

    This is called by the WhatsApp payment webhook processor when
    a payment is completed or fails.
    """
    logger.info(
        "Processing payment webhook",
        reference_id=payload.reference_id,
        transaction_id=payload.transaction_id,
        status=payload.status,
    )

    service = WhatsAppPaymentService(db)

    result = await service.process_payment_webhook(
        reference_id=payload.reference_id,
        transaction_id=payload.transaction_id,
        status=payload.status,
        amount_paise=payload.amount_paise,
    )

    return result
