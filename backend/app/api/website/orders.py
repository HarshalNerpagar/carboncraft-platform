"""
CarbonCraft AI System - Website Order API

Handles order creation from website checkout.
Maintains Laravel API response format.
Sends WhatsApp order confirmation notifications.
"""

import asyncio
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional, Union

import razorpay
import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db, async_session_maker
from app.api.website.deps import get_website_brand, get_brand_whatsapp_channel
from app.integrations.whatsapp_client import whatsapp_client_for
from app.models import Brand
from app.models.order import CardType, ServiceType
from app.models.payment import PaymentType
from app.schemas.order import OrderCreate
from app.services.order_service import OrderService
from app.services.payment_service import PaymentService
from app.services.notification_service import notification_service
from app.services.email_service import email_service

# Per-brand customer-facing order tracking URL base (None = omit a track link).
BRAND_TRACK_URL = {
    "carboncraft": "https://carboncraft.in/track?order=",
}

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/orders", tags=["website-orders"])


# Request format matching Laravel/React frontend
class ProductDetails(BaseModel):
    """Product details from checkout form."""

    name: str
    price: float
    id: Optional[Union[str, int]] = None
    sku: Optional[str] = None


class PaymentDetails(BaseModel):
    """Payment details from checkout form."""

    price: float
    total: float
    payNow: float
    discount: Optional[float] = 0


class WebsiteOrderCreate(BaseModel):
    """Matches React frontend StreamlinedOrderForm payload."""

    customerName: str = Field(..., max_length=100)
    whatsappNumber: str = Field(..., max_length=20)
    email: Optional[str] = Field(None, max_length=255)

    service: str = Field(..., description="'diy' or 'full-service'")
    selectedColor: Optional[str] = None
    namePosition: Optional[str] = Field(default="front")
    nameOnCard: Optional[str] = Field(None, max_length=100)

    paymentOption: str = Field(..., description="'full-payment', 'installment', 'cod'")

    razorpayPaymentId: Optional[str] = None
    razorpayOrderId: Optional[str] = None
    razorpaySignature: Optional[str] = None

    product: ProductDetails
    paymentDetails: PaymentDetails

    requirements: Optional[str] = Field(None, max_length=2000)
    needsPickup: bool = False

    # Shipping (optional - some flows collect later)
    shippingAddress: Optional[str] = None
    shippingCity: Optional[str] = None
    shippingState: Optional[str] = None
    shippingPincode: Optional[str] = None


class WebsiteOrderResponse(BaseModel):
    """Matches Laravel OrderApiController response."""

    success: bool = True
    order_id: int  # Numeric ID for display
    order_number: str  # CC-YYMM-NNNN format
    message: str
    delivery_date: str


class OrderTrackRequest(BaseModel):
    """Order tracking request."""

    orderNumber: str
    phone: str


class OrderTrackResponse(BaseModel):
    """Order tracking response."""

    success: bool
    order: Optional[dict] = None
    message: Optional[str] = None


class RazorpayOrderResponse(BaseModel):
    """Razorpay order creation response."""

    success: bool = True
    razorpay_order_id: str
    razorpay_key_id: str
    amount: int  # Amount in paise
    currency: str = "INR"


def _map_card_type(product_name: str, selected_color: Optional[str]) -> CardType:
    """Map product name or color to CardType enum."""
    name_lower = (product_name or "").lower()
    color_lower = (selected_color or "").lower()

    if "gold" in name_lower and "rose" in name_lower:
        return CardType.ROSE_GOLD
    elif "rose" in color_lower:
        return CardType.ROSE_GOLD
    elif "gold" in name_lower or "gold" in color_lower:
        return CardType.GOLD
    elif "glossy" in name_lower or "glossy" in color_lower:
        return CardType.GLOSSY
    elif "matte" in name_lower or "black" in name_lower or "matte" in color_lower:
        return CardType.MATTE_BLACK
    elif "custom" in name_lower:
        return CardType.CUSTOM
    else:
        return CardType.MATTE_BLACK  # Default


async def _send_order_confirmation_notification(
    phone: str,
    customer_name: str,
    order_number: str,
    product_name: str,
    amount: Decimal,
    payment_type: str,
    estimated_delivery: str,
    brand_id,
    brand_name: str,
    brand_color: str,
    brand_slug: str,
    email: Optional[str],
) -> None:
    """
    Background task: send branded WhatsApp + HTML email order confirmations.

    Runs asynchronously without blocking the order response. WhatsApp goes from
    the brand's OWN number (never another brand's); email is brand-themed. Both
    are best-effort — failures are logged, never raised.
    """
    track_url_base = BRAND_TRACK_URL.get(brand_slug)
    track_url = f"{track_url_base}{order_number}" if track_url_base else None

    # --- WhatsApp (from the brand's number) ---
    try:
        async with async_session_maker() as db:
            channel = await get_brand_whatsapp_channel(db, brand_id)
            client = whatsapp_client_for(channel) if channel else None
            success = await notification_service.send_order_confirmation(
                phone=phone,
                customer_name=customer_name,
                order_number=order_number,
                product_name=product_name,
                amount=amount,
                payment_type=payment_type,
                estimated_delivery=estimated_delivery,
                db=db,
                brand_name=brand_name,
                track_url=track_url,
                client=client,
                brand_id=brand_id,
            )
            logger.info(
                "WhatsApp order confirmation processed",
                order_number=order_number,
                brand=brand_slug,
                sent=success,
            )
    except Exception as e:
        logger.error(
            "Failed to send WhatsApp order confirmation",
            order_number=order_number,
            error=str(e),
        )

    # --- Email (branded HTML, fail-open) ---
    try:
        await email_service.send_order_confirmation_email(
            to_email=email,
            brand_name=brand_name,
            brand_color=brand_color,
            order_number=order_number,
            product_name=product_name,
            amount=amount,
            estimated_delivery=estimated_delivery,
            track_url=track_url,
        )
    except Exception as e:
        logger.error(
            "Failed to send order confirmation email",
            order_number=order_number,
            error=str(e),
        )


@router.post("/create", response_model=WebsiteOrderResponse)
async def create_website_order(
    data: WebsiteOrderCreate,
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    POST /api/v1/orders/create
    Create order from website checkout (brand resolved from the API key).
    Same request/response format as Laravel for compatibility.
    """
    logger.info(
        "Website order creation",
        customer_name=data.customerName,
        product=data.product.name,
        payment_option=data.paymentOption,
        brand=brand.slug,
    )

    # Map service type
    service_type = ServiceType.DIY if data.service == "diy" else ServiceType.FULL_SERVICE

    # Map payment option
    payment_option = "advance"  # default
    if data.paymentOption == "full-payment":
        payment_option = "full"
    elif data.paymentOption == "cod":
        payment_option = "cod"

    # Map card type
    card_type = _map_card_type(data.product.name, data.selectedColor)

    # Create order
    order_service = OrderService(db)

    # Calculate subtotal: product price + pickup fee if applicable
    # The pickup fee (₹350) is an add-on service charged in the advance payment.
    # It must be included in order.amount so balance = amount - paid is correct.
    PICKUP_FEE = Decimal("350")
    subtotal = Decimal(str(data.paymentDetails.price))
    if data.needsPickup:
        subtotal += PICKUP_FEE

    order_data = OrderCreate(
        customer_name=data.customerName,
        customer_phone=data.whatsappNumber,
        customer_email=data.email,
        service_type=service_type,
        card_type=card_type,
        card_design=data.product.name,
        customization_notes=data.requirements,
        name_on_card=data.nameOnCard,
        name_position=data.namePosition or "front",
        shipping_name=data.customerName,
        shipping_phone=data.whatsappNumber,
        shipping_address=data.shippingAddress or "To be collected",
        shipping_city=data.shippingCity or "To be collected",
        shipping_state=data.shippingState or "To be collected",
        shipping_pincode=data.shippingPincode or "000000",
        subtotal=subtotal,
        discount=Decimal(str(data.paymentDetails.discount or 0)),
        payment_option=payment_option,
        razorpay_payment_id=data.razorpayPaymentId,
        razorpay_order_id=data.razorpayOrderId,
        source="website",
        brand_id=brand.id,
    )

    try:
        order = await order_service.create_order(order_data)

        # Record payment if Razorpay details provided
        if data.razorpayPaymentId and data.razorpayOrderId:
            payment_service = PaymentService(db)

            payment_type = PaymentType.FULL if payment_option == "full" else PaymentType.ADVANCE
            # The amount parameter is for reference only — the actual recorded
            # amount comes from Razorpay API via _verify_razorpay_amount().
            # We pass order.amount as a reference; the verification validates
            # the Razorpay amount against the ORDER context (not this value).
            reference_amount = order.amount

            try:
                # SECURITY: Verifies signature + validates Razorpay amount against order context
                # Records the ACTUAL Razorpay amount (handles pickup fee automatically)
                await payment_service.record_website_payment(
                    order_id=order.id,
                    amount=reference_amount,
                    payment_type=payment_type,
                    razorpay_payment_id=data.razorpayPaymentId,
                    razorpay_order_id=data.razorpayOrderId,
                    razorpay_signature=data.razorpaySignature,
                )
                logger.info(
                    "Payment recorded for website order (Razorpay-verified)",
                    order_id=str(order.id),
                    order_number=order.order_number,
                )
            except ValueError as e:
                # Payment verification failed — log alert but still create order
                logger.critical(
                    "WEBSITE_PAYMENT_VERIFICATION_FAILED",
                    order_id=str(order.id),
                    order_number=order.order_number,
                    error=str(e),
                    razorpay_payment_id=data.razorpayPaymentId,
                )
                # Flag order for manual review
                order.flagged_for_review = True
                order.flag_reason = f"Payment verification failed: {e}"
                await db.commit()
            except Exception as e:
                logger.warning(
                    "Payment recording failed for website order",
                    order_id=str(order.id),
                    error=str(e),
                )

        # Calculate delivery date (5-7 working days)
        delivery_date = date.today() + timedelta(days=7)

        # Extract numeric order ID from order number (CC-YYMM-NNNN -> NNNN)
        order_num_parts = order.order_number.split("-")
        order_id_numeric = int(order_num_parts[-1]) if len(order_num_parts) >= 3 else 1

        logger.info(
            "Website order created successfully",
            order_number=order.order_number,
            order_id=str(order.id),
        )

        # Send WhatsApp order confirmation notification (in background)
        # Using asyncio.create_task to run async notification without blocking response
        asyncio.create_task(
            _send_order_confirmation_notification(
                phone=data.whatsappNumber,
                customer_name=data.customerName,
                order_number=order.order_number,
                product_name=data.product.name,
                amount=Decimal(str(data.paymentDetails.payNow)),
                payment_type=payment_option,
                estimated_delivery=delivery_date.strftime("%d %B %Y"),
                brand_id=brand.id,
                brand_name=brand.name,
                brand_color=brand.color,
                brand_slug=brand.slug,
                email=data.email,
            )
        )

        return WebsiteOrderResponse(
            success=True,
            order_id=order_id_numeric,
            order_number=order.order_number,
            message="Order created successfully",
            delivery_date=delivery_date.strftime("%Y-%m-%d"),
        )

    except Exception as e:
        logger.error("Website order creation failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": str(e)},
        )


@router.post("/track", response_model=OrderTrackResponse)
async def track_order(
    data: OrderTrackRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    POST /api/v1/orders/track
    Track order by order number and phone.
    """
    logger.info(
        "Order tracking request",
        order_number=data.orderNumber,
        phone=data.phone[-4:] if len(data.phone) > 4 else "****",
    )

    order_service = OrderService(db)

    order = await order_service.get_order_by_number(data.orderNumber.upper())

    if not order:
        return OrderTrackResponse(success=False, message="Order not found")

    # Verify phone number matches (normalize and check last 10 digits)
    order_phone = (order.shipping_phone or "").replace(" ", "").replace("-", "")
    input_phone = data.phone.replace(" ", "").replace("-", "")

    # Get last 10 digits for comparison
    order_phone_last10 = order_phone[-10:] if len(order_phone) >= 10 else order_phone
    input_phone_last10 = input_phone[-10:] if len(input_phone) >= 10 else input_phone

    if order_phone_last10 != input_phone_last10:
        return OrderTrackResponse(
            success=False,
            message="Phone number does not match order",
        )

    return OrderTrackResponse(
        success=True,
        order={
            "order_number": order.order_number,
            "status": order.status.value,
            "status_display": order.status.value.replace("_", " ").title(),
            "product": order.card_design,
            "card_type": order.card_type.value if order.card_type else None,
            "total": float(order.amount),
            "payment_status": order.payment_status.value,
            "tracking_number": order.tracking_number,
            "courier": order.courier,
            "estimated_delivery": order.estimated_delivery.isoformat()
            if order.estimated_delivery
            else None,
            "created_at": order.created_at.isoformat(),
            "confirmed_at": order.confirmed_at.isoformat() if order.confirmed_at else None,
            "shipped_at": order.shipped_at.isoformat() if order.shipped_at else None,
            "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
        },
    )


@router.post("/create-razorpay-order", response_model=RazorpayOrderResponse)
async def create_razorpay_order_for_checkout(
    amount: float = Query(..., gt=0, description="Amount in INR"),
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    Create Razorpay order for website checkout.
    Called before payment to get razorpay_order_id.

    SECURITY: Validates that the requested amount matches a valid product price
    for the requesting brand. Rejects arbitrary amounts (price manipulation).
    """
    from app.services.payment_service import get_price_catalog

    PRODUCT_PRICE_CATALOG = get_price_catalog(brand.slug)

    logger.info("Creating Razorpay order for website", amount=amount, brand=brand.slug)

    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"success": False, "message": "Payment gateway not configured"},
        )

    # SECURITY: Validate amount against product catalog
    # Build set of all valid amounts (base prices, min prices, and advance amounts)
    requested = Decimal(str(amount))
    valid_amounts = set()
    for product_key, prices in PRODUCT_PRICE_CATALOG.items():
        base = prices["base"]
        min_price = prices["min"]
        # Full payment: any amount between min and base
        # Advance payment: ₹1000 is standard advance
        valid_amounts.add(base)
        valid_amounts.add(min_price)
        valid_amounts.add(Decimal("1000"))  # Standard advance
        # Also allow amounts with ₹350 pickup fee added
        valid_amounts.add(base + Decimal("350"))
        valid_amounts.add(min_price + Decimal("350"))
        valid_amounts.add(Decimal("1350"))  # Advance + pickup

    # Check if amount is valid (exact match against any valid price point)
    # Allow any amount that falls within a product's min-max range
    amount_valid = False
    for product_key, prices in PRODUCT_PRICE_CATALOG.items():
        base = prices["base"]
        min_price = prices["min"]
        # Full payment range (with/without pickup)
        if min_price <= requested <= base + Decimal("350"):
            amount_valid = True
            break
        # Standard advance (₹1000 or ₹1350 with pickup)
        if requested in (Decimal("1000"), Decimal("1350")):
            amount_valid = True
            break

    if not amount_valid:
        logger.warning(
            "PRICE_MANIPULATION_BLOCKED: Invalid checkout amount",
            requested_amount=amount,
            valid_ranges=str({k: f"₹{v['min']}-₹{v['base']}" for k, v in PRODUCT_PRICE_CATALOG.items()}),
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "success": False,
                "message": f"Invalid payment amount ₹{amount}. Amount must match a valid product price.",
            },
        )

    client = razorpay.Client(
        auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
    )

    amount_paise = int(amount * 100)

    try:
        razorpay_order = client.order.create(
            {
                "amount": amount_paise,
                "currency": "INR",
                "receipt": f"web_{int(datetime.now().timestamp())}",
            }
        )

        logger.info(
            "Razorpay order created (price-validated)",
            razorpay_order_id=razorpay_order["id"],
            amount=amount,
        )

        return RazorpayOrderResponse(
            success=True,
            razorpay_order_id=razorpay_order["id"],
            razorpay_key_id=settings.razorpay_key_id,
            amount=amount_paise,
            currency="INR",
        )

    except Exception as e:
        logger.error("Razorpay order creation failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"success": False, "message": f"Payment gateway error: {str(e)}"},
        )


@router.get("/status/{order_number}")
async def get_order_status(
    order_number: str,
    db: AsyncSession = Depends(get_db),
):
    """
    GET /api/v1/orders/status/{order_number}
    Get order status by order number (public, no phone verification).
    Returns minimal info for status display.
    """
    order_service = OrderService(db)
    order = await order_service.get_order_by_number(order_number.upper())

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"success": False, "message": "Order not found"},
        )

    return {
        "success": True,
        "order_number": order.order_number,
        "status": order.status.value,
        "status_display": order.status.value.replace("_", " ").title(),
        "payment_status": order.payment_status.value,
        "tracking_number": order.tracking_number,
        "courier": order.courier,
    }
