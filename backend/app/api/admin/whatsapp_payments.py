"""
CarbonCraft AI System - WhatsApp Payment API Endpoints

Endpoints for creating and managing WhatsApp UPI payment orders.

SECURITY: All payment amounts are validated against the product catalog.
Maximum discount is Rs.500 per product to prevent price manipulation.
"""

from decimal import Decimal
from typing import Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.api.deps import get_current_agent
from app.models.agent import Agent
from app.services.whatsapp_payment_service import (
    WhatsAppPaymentError,
    WhatsAppPaymentService,
    get_product_catalog,
)

logger = structlog.get_logger(__name__)

# =============================================================================
# SECURITY: Price Validation Catalog
# All payment orders are validated against these prices.
# Prices aligned with Claude prompt (CLAUDE.md) - the AI's source of truth.
# =============================================================================

VALID_PRODUCT_PRICES = {
    "matte_black_metal": {"base": Decimal("2999"), "min": Decimal("2499")},
    "glossy_metal": {"base": Decimal("2999"), "min": Decimal("2499")},
    "gold_metal": {"base": Decimal("4999"), "min": Decimal("4499")},
    "rose_gold_metal": {"base": Decimal("4999"), "min": Decimal("4499")},
    "custom_design": {"base": Decimal("3499"), "min": Decimal("3499")},  # NO discount
    "nfc_card": {"base": Decimal("6999"), "min": Decimal("6499")},
}

# Maximum allowed discount - used as fallback for legacy validation
MAX_DISCOUNT_AMOUNT = Decimal("500")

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
    current_agent: Agent = Depends(get_current_agent),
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
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Create a new payment order and send WhatsApp payment message.

    This will:
    1. Validate amount against product catalog (SECURITY)
    2. Create or lookup the customer
    3. Create a new order with pending payment status
    4. Send WhatsApp order_details message with UPI payment button
    5. Return order details including reference_id for tracking

    SECURITY: Amount is validated against catalog price. Maximum discount is Rs.500.
    """
    # ==========================================================================
    # SECURITY: Price validation to prevent manipulation
    # ==========================================================================

    # Check if product exists in catalog
    if data.product_type not in VALID_PRODUCT_PRICES:
        logger.warning(
            "Invalid product type in payment request",
            product_type=data.product_type,
            customer_phone=data.customer_phone[-4:],
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid product type: {data.product_type}. Valid products: {list(VALID_PRODUCT_PRICES.keys())}",
        )

    price_info = VALID_PRODUCT_PRICES[data.product_type]
    base_price = price_info["base"]
    min_price = price_info["min"]
    requested_amount = Decimal(str(data.amount))

    # Calculate discount amount
    discount_amount = base_price - requested_amount

    # Check if amount is above catalog price (suspicious)
    if requested_amount > base_price:
        logger.warning(
            "Amount exceeds catalog price",
            requested=float(requested_amount),
            base_price=float(base_price),
            customer_phone=data.customer_phone[-4:],
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Amount Rs.{requested_amount} exceeds catalog price Rs.{base_price} for {data.product_type}",
        )

    # Check if amount is below minimum allowed
    if requested_amount < min_price:
        logger.warning(
            "PRICE MANIPULATION ATTEMPT BLOCKED",
            requested=float(requested_amount),
            base_price=float(base_price),
            min_price=float(min_price),
            discount_requested=float(discount_amount),
            customer_phone=data.customer_phone[-4:],
            product_type=data.product_type,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Amount Rs.{requested_amount} is below minimum allowed Rs.{min_price} for {data.product_type}. "
                f"Base price: Rs.{base_price}."
            ),
        )

    # Log valid order creation
    logger.info(
        "Creating WhatsApp payment order",
        customer_phone=data.customer_phone[-4:],
        amount=float(data.amount),
        base_price=float(base_price),
        min_price=float(min_price),
        discount=float(discount_amount) if discount_amount > 0 else 0,
        product_type=data.product_type,
    )

    service = WhatsAppPaymentService(db)

    # Determine discount reason for audit trail
    discount_reason = None
    if discount_amount > 0:
        discount_reason = "manual_discount_api"  # Manual discount via API (not verified)

    try:
        result = await service.create_payment_order(
            customer_phone=data.customer_phone,
            customer_name=data.customer_name,
            amount=data.amount,
            product_type=data.product_type,
            description=data.description,
            expiry_minutes=data.expiry_minutes,
            agent_id=current_agent.id,  # attribute the conversion to the creating agent
            discount_reason=discount_reason,
            quote_verified=False,  # API orders are not verified against conversation history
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
    current_agent: Agent = Depends(get_current_agent),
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
    current_agent: Agent = Depends(get_current_agent),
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
# Advance Payment Endpoint (for AI agent)
# =============================================================================


class CreateAdvancePaymentRequest(BaseModel):
    """Request schema for creating an order with advance payment."""

    customer_phone: str = Field(
        ...,
        description="Customer phone number (10 digits)",
        examples=["9876543210"],
    )
    customer_name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Customer name",
    )
    advance_amount: Decimal = Field(
        ...,
        ge=100,
        le=10000,
        description="Advance amount to collect (e.g., 1000)",
    )
    total_amount: Decimal = Field(
        ...,
        ge=1000,
        le=50000,
        description="Total order amount",
    )
    product_type: str = Field(
        ...,
        description="Product type key",
        examples=["matte_black_metal", "custom_design"],
    )
    description: Optional[str] = Field(
        None,
        max_length=500,
        description="Order description",
    )
    expiry_minutes: int = Field(
        60,
        ge=15,
        le=1440,
        description="Payment link expiry in minutes",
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


@router.post("/create-advance", response_model=PaymentOrderResponse, status_code=status.HTTP_201_CREATED)
async def create_advance_payment_order(
    data: CreateAdvancePaymentRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Create an order and send ADVANCE payment request via WhatsApp.

    This is used when:
    - Customer wants to pay Rs.1,000 advance first
    - Balance will be collected after production

    Flow:
    1. Create order with total_amount
    2. Send WhatsApp payment link for advance_amount only
    3. Balance collected later via send_balance_payment_request

    Unlike /create, this does NOT validate advance_amount against product catalog.
    The total_amount should match catalog pricing.
    """
    # Validate product type exists
    if data.product_type not in VALID_PRODUCT_PRICES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid product type: {data.product_type}",
        )

    # Validate total_amount is reasonable for product
    price_info = VALID_PRODUCT_PRICES[data.product_type]
    min_total = price_info["min"]
    if data.total_amount < min_total:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Total amount Rs.{data.total_amount} is below minimum Rs.{min_total} for {data.product_type}",
        )

    # Validate advance is less than total
    if data.advance_amount >= data.total_amount:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Advance amount must be less than total amount",
        )

    logger.info(
        "Creating order with advance payment",
        customer_phone=data.customer_phone[-4:],
        advance_amount=float(data.advance_amount),
        total_amount=float(data.total_amount),
        product_type=data.product_type,
    )

    service = WhatsAppPaymentService(db)

    try:
        # Step 1: Create the order (without sending payment - we'll send advance separately)
        # We need to create order manually here
        from app.models.customer import Customer, CustomerSource
        from app.models.order import Order, OrderStatus, PaymentStatus, OrderSource, ServiceType
        from app.services.order_service import OrderService
        from app.utils.phone import normalize_phone_for_db
        from sqlalchemy import select

        # Get or create customer
        normalized_phone = normalize_phone_for_db(data.customer_phone)
        result = await db.execute(
            select(Customer).where(Customer.phone == normalized_phone)
        )
        customer = result.scalar_one_or_none()

        if not customer:
            customer = Customer(
                phone=normalized_phone,
                name=data.customer_name,
                source=CustomerSource.WHATSAPP,
            )
            db.add(customer)
            await db.flush()
        elif customer.name != data.customer_name:
            customer.name = data.customer_name

        # Get product info
        product = VALID_PRODUCT_PRICES[data.product_type]
        from app.models.order import CardType
        card_type_map = {
            "matte_black_metal": CardType.MATTE_BLACK,
            "glossy_metal": CardType.GLOSSY,
            "gold_metal": CardType.GOLD,
            "rose_gold_metal": CardType.ROSE_GOLD,
            "custom_design": CardType.CUSTOM,
            "nfc_card": CardType.NFC,
        }
        card_type = card_type_map.get(data.product_type, CardType.MATTE_BLACK)

        # Generate order number
        order_service = OrderService(db)
        order_number = await order_service.generate_order_number()

        # Resolve brand from the customer's most recent conversation (brand slicing).
        brand_id = await service._resolve_customer_brand_id(customer.id)

        # Create order with total amount + agent attribution (for KPIs/incentives)
        from app.models.order import OrderCreatedByType
        order = Order(
            order_number=order_number,
            customer_id=customer.id,
            card_type=card_type,
            card_design=data.description or f"{data.product_type} card",
            service_type=ServiceType.FULL_SERVICE,
            amount=data.total_amount,
            subtotal=data.total_amount,
            advance_amount=data.advance_amount,  # Expected advance
            original_price=product["base"],
            status=OrderStatus.PENDING,
            payment_status=PaymentStatus.PENDING,
            source=OrderSource.WHATSAPP,
            brand_id=brand_id,
            agent_id=current_agent.id,
            created_by_agent_id=current_agent.id,
            created_by_type=OrderCreatedByType.AGENT,
        )
        db.add(order)
        await db.flush()

        # Step 2: Send advance payment request
        result = await service.send_advance_payment_request(
            order_id=order.id,
            advance_amount=float(data.advance_amount),
            product_type=data.product_type,
            expiry_minutes=data.expiry_minutes,
        )

        await db.commit()

        return PaymentOrderResponse(
            success=True,
            order_id=str(order.id),
            order_number=order.order_number,
            reference_id=result.get("reference_id", ""),
            whatsapp_message_id=result.get("whatsapp_message_id"),
            status="pending",
            amount=float(data.advance_amount),
            currency="INR",
            product=data.product_type,
            customer_phone=data.customer_phone,
            customer_name=data.customer_name,
            payment_id=result.get("payment_id"),
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
    except WhatsAppPaymentError as e:
        logger.error(
            "WhatsApp advance payment error",
            error=e.message,
            error_code=e.error_code,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "message": e.message,
                "error_code": e.error_code,
            },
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
    request: Request,
    db: AsyncSession = Depends(get_db),
    _: Agent = Depends(get_current_agent),
):
    """
    Webhook endpoint for receiving payment status updates.

    SECURITY: requires an authenticated agent (this router IS publicly
    reachable via /admin — the previous "internal network only" claim was
    incorrect, leaving a writable payment endpoint unauthenticated).

    NOTE: this endpoint currently has no callers — the live payment flow calls
    WhatsAppPaymentService.process_payment_webhook directly from the WhatsApp
    webhook processor (api/webhooks/whatsapp.py). Candidate for removal in the
    dead-code cleanup phase.
    """
    # Log source for audit trail
    client_ip = request.client.host if request.client else "unknown"
    logger.info(
        "Processing payment webhook",
        reference_id=payload.reference_id,
        transaction_id=payload.transaction_id,
        status=payload.status,
        amount_paise=payload.amount_paise,
        source_ip=client_ip,
    )

    service = WhatsAppPaymentService(db)

    result = await service.process_payment_webhook(
        reference_id=payload.reference_id,
        transaction_id=payload.transaction_id,
        status=payload.status,
        amount_paise=payload.amount_paise,
    )

    return result
