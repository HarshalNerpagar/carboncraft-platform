"""
CarbonCraft AI System - Website Order API

Handles order creation from website checkout.
Maintains Laravel API response format.
Sends WhatsApp order confirmation notifications.
"""

import asyncio
import base64
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Union
from uuid import UUID, uuid4

import razorpay
import structlog
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.crypto import encrypt_field
from app.core.database import get_db, async_session_maker
from app.api.website.deps import get_website_brand, get_brand_whatsapp_channel
from app.integrations.whatsapp_client import WhatsAppAPIError, whatsapp_client_for
from app.models import Brand
from app.models.order import CardType, Order, OrderStatus, PaymentStatus, ServiceType
from app.models.payment import PaymentType, TransactionStatus
from app.schemas.order import OrderCreate
from app.schemas.acquisition import WebsiteAcquisition
from app.utils.phone import normalize_phone_for_db, to_wa_send_number
from app.services.order_service import OrderService
from app.services.advance_offer import resolve_deposit, verify_offer
from app.services.market_checkout import validate_market_cart, validate_uae_address
from app.services.payment_service import (
    PaymentService,
    get_accepted_pickup_fees,
    get_advance_deposits,
    get_pickup_fee,
)
from app.services.order_message_templates import CARD_DETAILS_TEMPLATE_NAME, card_details_summary
from app.services.notification_service import notification_service
from app.services.email_service import email_service

# Per-brand customer-facing order tracking URL base (None = omit a track link).
BRAND_TRACK_URL = {
    "carboncraft": "https://carboncraft.in/track?order=",
}

# Cash-on-delivery surcharge (+20%) applied to the card price, server-side.
COD_SURCHARGE_MULTIPLIER = Decimal("1.20")

# New-site (2026-07) reserve-deposit per tier. A cart that carries one of these
# tiers uses the tier deposit as its online advance and the new COD model
# (+20% on the BALANCE only, never on the deposit). Legacy carts (no tier)
# keep the original ₹1,000-advance / +20%-on-price behavior untouched.
WEBSITE_TIER_DEPOSITS = {
    "classic": Decimal("1000"),
    "tapnpay": Decimal("2000"),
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

    method: Optional[str] = None
    market: str = Field(default="IN", pattern="^(IN|AE)$")
    currency: str = Field(default="INR", pattern="^(INR|AED)$")
    shippingCountry: str = Field(default="IN", pattern="^(IN|AE)$")

    # Optional so the storefront can defer contact details until AFTER payment
    # (pay-first checkout). When omitted, phone/email are read from the Razorpay
    # payment and the rest is collected later via /orders/complete-details.
    customerName: Optional[str] = Field(None, max_length=100)
    whatsappNumber: Optional[str] = Field(None, max_length=20)

    @field_validator("whatsappNumber")
    @classmethod
    def validate_whatsapp_number(cls, value: Optional[str]) -> Optional[str]:
        return normalize_phone_for_db(value) if value else None

    email: Optional[str] = Field(None, max_length=255)

    service: str = Field(default="diy", description="'diy' or 'full-service'")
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

    # --- New-site (2026-07) checkout extras — all optional so legacy carts stay valid.
    # tier drives the deposit (₹1,000 Classic / ₹2,000 TapNpay) + new COD math.
    tier: Optional[str] = Field(None, max_length=20, description="'classic' | 'tapnpay'")
    kind: Optional[str] = Field(None, max_length=20, description="'catalog' | 'custom'")
    plan: Optional[str] = Field(None, max_length=20, description="'deposit' | 'cod' (display only)")
    campaign: Optional[str] = Field(None, max_length=64)
    acquisition: Optional[WebsiteAcquisition] = None
    # Optional browser evidence, sanitized separately; never authorizes payment.
    journey_context: Optional[dict] = None
    # Signed server offer persists unchanged in the durable cart and callback recovery.
    advance_offer: Optional[dict] = None
    # OrderAttachment ids returned by /orders/custom-upload — linked to the order on create.
    customImageRefs: Optional[List[str]] = None
    # Catalog image of the selected design, injected SERVER-SIDE by the website proxy
    # (never trusted from the browser there). Downloaded into an OrderAttachment on
    # create so agents see which card was bought; host-whitelisted in _attach_product_image.
    productImage: Optional[str] = Field(None, max_length=500)


class WebsiteOrderResponse(BaseModel):
    """Matches Laravel OrderApiController response."""

    success: bool = True
    order_id: int  # Numeric ID for display
    order_number: str  # CC-YYMM-NNNN format
    message: str
    delivery_date: str
    payment_verified: bool = False
    verified_amount: Optional[float] = None
    verified_currency: Optional[str] = None
    details_pending: bool = False
    first_paid_event_id: Optional[str] = None
    # Pay-first flow: a stateless token authorising the post-payment details
    # update, plus any contact captured from Razorpay (to prefill that form).
    order_token: str = ""
    # Self-contained token for the card-details page (also usable as a WhatsApp link).
    card_link_token: str = ""
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None


class OrderCompleteDetails(BaseModel):
    """Post-payment details collected after the money is captured (pay-first)."""

    orderNumber: str
    orderToken: str
    market: Optional[str] = None
    shippingCountry: Optional[str] = None
    customerName: Optional[str] = Field(None, max_length=100)
    whatsappNumber: Optional[str] = Field(None, max_length=20)
    email: Optional[str] = Field(None, max_length=255)
    shippingAddress: Optional[str] = Field(None, max_length=500)
    shippingAddress2: Optional[str] = Field(None, max_length=255)
    shippingCity: Optional[str] = Field(None, max_length=100)
    shippingState: Optional[str] = Field(None, max_length=100)
    shippingPincode: Optional[str] = Field(None, max_length=10)
    nameOnCard: Optional[str] = Field(None, max_length=100)
    namePosition: Optional[str] = Field(None, max_length=20)
    requirements: Optional[str] = Field(None, max_length=2000)


class CardDetailsSubmit(BaseModel):
    """Engraving + shipping details from the self-serve "complete your order" page
    (token-authorised)."""

    token: str
    nameOnCard: Optional[str] = Field(None, max_length=100)
    cardNumber: Optional[str] = Field(None, max_length=40)
    expiry: Optional[str] = Field(None, max_length=10)
    cvv: Optional[str] = Field(None, max_length=8)
    frontCode: Optional[str] = Field(None, max_length=10)
    memberSince: Optional[str] = Field(None, max_length=8)
    note: Optional[str] = Field(None, max_length=1000)
    # Shipping (collected on the same page so the order is fully tracked).
    shippingName: Optional[str] = Field(None, max_length=100)
    shippingAddress: Optional[str] = Field(None, max_length=500)
    shippingCity: Optional[str] = Field(None, max_length=100)
    shippingState: Optional[str] = Field(None, max_length=100)
    shippingPincode: Optional[str] = Field(None, max_length=10)
    shippingPhone: Optional[str] = Field(None, max_length=20)


class BalancePaymentSubmit(BaseModel):
    """Browser-side finalize for an on-site balance payment (new site's /track page).
    Signature required (fail-closed); the recorded amount always comes from Razorpay."""

    orderNumber: str = Field(..., max_length=30)
    razorpayPaymentId: str = Field(..., max_length=64)
    razorpayOrderId: str = Field(..., max_length=64)
    razorpaySignature: str = Field(..., max_length=256)
    # Display-only extras the site includes; never trusted.
    kind: Optional[str] = None
    balance: Optional[float] = None


class RefundRequestSubmit(BaseModel):
    """Customer-initiated refund request from the website (pre-crafting only)."""

    orderNumber: str = Field(..., max_length=30)
    reason: Optional[str] = Field(None, max_length=1000)


# Order statuses a customer may still self-serve a refund request from
# ("refundable until engraving starts").
REFUND_REQUESTABLE_STATUSES = {
    OrderStatus.PENDING,
    OrderStatus.CONFIRMED,
    OrderStatus.ADVANCE_RECEIVED,
    OrderStatus.DESIGN_PENDING,
}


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


class StashCartRequest(BaseModel):
    """Stash a checkout cart for a Razorpay order minted client-side (CarbonCraft),
    so the webhook can build a COMPLETE order on a browser-callback miss. The cart is a
    raw dict (validated by the webhook on read, not here) so a shape mismatch can never
    reject the request and break checkout."""

    razorpay_order_id: str
    order: dict


def _map_card_type(product_name: str, selected_color: Optional[str]) -> CardType:
    """Map product name or color to CardType enum."""
    name_lower = (product_name or "").lower()
    color_lower = (selected_color or "").lower()

    # New catalogue sends an authoritative full finish description. Classify the
    # card body before looking for engraving colours or words in the design name.
    if color_lower.startswith("matte black"):
        return CardType.MATTE_BLACK
    if color_lower.startswith("brushed gold"):
        return CardType.GOLD
    if color_lower.startswith("brushed silver"):
        # The CRM has no silver enum; exact material/engraving lives in order notes.
        return CardType.WEBSITE_DESIGN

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


def _make_order_token(order_id) -> str:
    """
    Stateless token authorising a post-payment details update for an order.

    HMAC-SHA256(order_id, SECRET_KEY). The order id is a UUID (unguessable) and
    the token cannot be forged without the server secret, so it safely gates the
    public /orders/complete-details endpoint without a DB column.
    """
    return hmac.new(
        settings.secret_key.encode(), str(order_id).encode(), hashlib.sha256
    ).hexdigest()


def _make_card_link_token(order_id) -> str:
    """
    Self-contained token for the public card-details page: it both authorises the
    request AND identifies the order, so it fits a single URL variable (e.g. a
    WhatsApp button). Form: "<urlsafe_b64(order_id)>.<HMAC-SHA256(order_id)>".
    """
    oid = str(order_id)
    sig = hmac.new(settings.secret_key.encode(), oid.encode(), hashlib.sha256).hexdigest()
    b64 = base64.urlsafe_b64encode(oid.encode()).decode().rstrip("=")
    return f"{b64}.{sig}"


def _resolve_card_link_token(token: Optional[str]) -> Optional[str]:
    """Return the order id encoded in a card-link token, or None if invalid/forged."""
    try:
        b64, sig = (token or "").split(".", 1)
    except ValueError:
        return None
    try:
        padded = b64 + "=" * (-len(b64) % 4)
        oid = base64.urlsafe_b64decode(padded.encode()).decode()
    except Exception:
        return None
    expected = hmac.new(settings.secret_key.encode(), oid.encode(), hashlib.sha256).hexdigest()
    return oid if hmac.compare_digest(expected, sig) else None


async def _order_from_card_token(db: AsyncSession, token: Optional[str], brand: Brand):
    """Resolve a card-link token to the brand's order, or raise 403/404."""
    oid = _resolve_card_link_token(token)
    if not oid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"success": False, "message": "Invalid or expired link"},
        )
    try:
        order = await OrderService(db).get_order(UUID(oid))
    except Exception:
        order = None
    if not order or order.brand_id != brand.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"success": False, "message": "Order not found"},
        )
    return order


async def _forward_pickup_token(db, order):
    """Read an existing collection invitation; GET cannot enrol or book."""
    from app.models.shiprocket_pickup import ShiprocketPickupIntent
    from app.services.shiprocket_pickup_service import token_for
    intent = await db.scalar(select(ShiprocketPickupIntent).where(ShiprocketPickupIntent.order_id == order.id))
    return token_for(intent) if intent else None


async def _guard_confirmed_collection_address(db, order, updates):
    """Keep a confirmed inbound address stable while provider requests are running."""
    if not order.pickup_requested or not any(str(value or "").strip()
            and str(value).strip() != str(getattr(order, field, "") or "").strip()
            for field, value in updates.items()):
        return
    from app.models.shiprocket_pickup import ShiprocketPickupIntent
    await db.scalar(select(Order.id).where(Order.id == order.id).with_for_update())
    intent = await db.scalar(select(ShiprocketPickupIntent).where(
        ShiprocketPickupIntent.order_id == order.id).with_for_update())
    if intent and intent.confirmed_at and intent.state not in {"completed", "cancelled"}:
        raise HTTPException(409, "Your collection address is already confirmed. Contact the team before changing it.")


# Per-brand WhatsApp template name for the card-details link. Meta locks a deleted
# template's name for ~4 weeks, so CarbonCraft uses a versioned name while
# MetalExpress keeps the original. Each must be UTILITY category with the SAME
# structure: body vars {{1}}=customer name, {{2}}=order number; one dynamic URL
# button = the card-link token.
DEFAULT_CARD_DETAILS_TEMPLATE = "card_details_request"
CARD_DETAILS_TEMPLATES = {
    "metalexpress": "card_details_request",
    "carboncraft": CARD_DETAILS_TEMPLATE_NAME,
}


def needs_card_details_request(order, *, brand_slug: Optional[str] = None) -> bool:
    """Whether a paid order still needs the deferred engraving-details reminder."""
    # CarbonCraft's immediate combined confirmation already contains this link.
    # Rechecked by the worker too, so pre-deployment jobs cannot send a second message.
    if brand_slug == "carboncraft":
        return False
    if brand_slug != "carboncraft" and order.service_type != ServiceType.DIY:
        return False
    if order.card_details_submitted_at is not None:
        return False
    if order.status not in (
        OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ADVANCE_RECEIVED,
        OrderStatus.DESIGN_PENDING, OrderStatus.DESIGN_APPROVED,
    ):
        return False
    # A COD order still pays an advance online. COD alone is not proof of payment.
    return (
        order.payment_status in (
            PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID, PaymentStatus.COD,
        )
        and (order.advance_paid or Decimal("0")) + (order.balance_paid or Decimal("0")) > 0
    )


async def schedule_card_details_request(order, *, brand_slug: Optional[str] = None) -> bool:
    """Use the same delayed, conditional reminder for checkout and payment recovery."""
    if not needs_card_details_request(order, brand_slug=brand_slug):
        return False
    try:
        from app.queue.client import enqueue

        await enqueue(
            "send_card_details_request_task",
            str(order.id),
            _defer_by=settings.card_details_request_delay_seconds,
            _job_id=f"cardreq:{order.id}",
        )
        return True
    except Exception as e:
        logger.warning("Failed to schedule card_details_request",
                       order_number=order.order_number, error=str(e))
        return False


async def send_card_details_link(
    db: AsyncSession, order, *, force: bool = False, raise_on_failure: bool = False,
    template_name: Optional[str] = None,
) -> bool:
    """
    Send the approved `card_details_request` WhatsApp template — a tap-button to the
    self-serve "complete your order" page — to an order's customer, from that order's
    BRAND number. At-most-once per order via a Redis NX guard (so an arq retry or a
    later nudge never double-sends); pass force=True to bypass the guard (manual resend).
    Definitive API rejections release the claim so the next attempt can retry;
    ambiguous transport failures retain it to avoid duplicate accepted messages.

    This is a PURE send: callers own the gating. The deferred website nudge only fires
    for paid CarbonCraft orders missing details (other brands remain self-transfer
    only); the agent QR-order endpoint can send for any agent-created order.
    Returns True only when Meta accepted a message. The queue uses
    raise_on_failure=True to retry synchronous send failures.
    """
    import redis.asyncio as aioredis
    from sqlalchemy import select as _select

    from app.models import Customer
    from app.models.brand import Brand
    from app.services.whatsapp_service import WhatsAppService

    channel = await get_brand_whatsapp_channel(db, order.brand_id)
    if channel is None:
        logger.warning("card_details_link: brand has no WhatsApp channel", order=order.order_number)
        return False

    # Pick the brand's approved template name (see CARD_DETAILS_TEMPLATES).
    brand = (await db.execute(_select(Brand).where(Brand.id == order.brand_id))).scalar_one_or_none()
    configured_template = CARD_DETAILS_TEMPLATES.get(
        brand.slug if brand else None, DEFAULT_CARD_DETAILS_TEMPLATE,
    )
    allowed_templates = {configured_template}
    if brand and brand.slug == "carboncraft":
        allowed_templates.add(CARD_DETAILS_TEMPLATE_NAME)
    if template_name is not None and template_name not in allowed_templates:
        raise ValueError("Unsupported card-details template for this brand")
    template_name = template_name or configured_template

    customer = (
        await db.execute(_select(Customer).where(Customer.id == order.customer_id))
    ).scalar_one_or_none()
    phone = (customer.phone if customer else None) or order.shipping_phone
    if not phone:
        logger.warning("card_details_link: no phone for order", order=order.order_number)
        return False
    digits = to_wa_send_number(normalize_phone_for_db(str(phone)))
    name = (customer.name if customer and customer.name else None) or order.shipping_name or "there"
    if name.strip().lower() == "customer":
        name = "there"

    # Claim before sending; a unique value lets failures release only their own
    # claim (including when an explicit resend overlaps an earlier attempt).
    guard_key = f"cc:cardreq:sent:{order.id}"
    claim = str(uuid4())
    r = aioredis.from_url(settings.redis_url)
    try:
        fresh = await r.set(guard_key, claim, nx=True, ex=86400)
    finally:
        await r.aclose()
    if not fresh and not force:
        return False

    token = _make_card_link_token(order.id)
    definitive_failure = False
    try:
        res = await whatsapp_client_for(channel).send_template_message(
            to=digits,
            template_name=template_name,
            language_code="en",
            components=[
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": name},
                        {"type": "text", "text": order.order_number},
                    ],
                },
                {
                    "type": "button",
                    "sub_type": "url",
                    "index": "0",
                    "parameters": [{"type": "text", "text": token}],
                },
            ],
        )
        messages = res.get("messages") if isinstance(res, dict) else None
        wamid = messages[0].get("id") if messages else None
        if not wamid:
            definitive_failure = True
            raise ValueError("WhatsApp did not return an accepted message ID")
        if fresh:
            from app.services.order_confirmation_delivery import register_card_details_message

            try:
                await register_card_details_message(str(order.id), wamid, claim)
            except Exception as tracking_error:
                logger.warning("card_details_request accepted but delivery tracking unavailable",
                               order=order.order_number, error=str(tracking_error))
        try:
            await WhatsAppService().log_outbound_message(
                db,
                content=(card_details_summary(name, order.order_number)
                         if template_name == CARD_DETAILS_TEMPLATE_NAME
                         else f"📝 Card details request sent\n\n[Template: {template_name}]"),
                phone=digits,
                whatsapp_message_id=wamid,
                brand_id=order.brand_id,
            )
        except Exception:
            pass
        logger.info("card_details_request sent", order=order.order_number)
        return True
    except Exception as e:
        definitive_failure = definitive_failure or isinstance(e, WhatsAppAPIError)
        if fresh and definitive_failure:
            r = aioredis.from_url(settings.redis_url)
            try:
                await r.eval(
                    "if redis.call('get', KEYS[1]) == ARGV[1] then "
                    "return redis.call('del', KEYS[1]) else return 0 end",
                    1, guard_key, claim,
                )
            except Exception as guard_error:
                logger.warning("card_details_request claim release failed",
                               order=order.order_number, error=str(guard_error))
            finally:
                await r.aclose()
        logger.warning("card_details_request send failed", order=order.order_number, error=str(e))
        if not definitive_failure:
            logger.warning("card_details_request outcome uncertain; claim retained for review",
                           order=order.order_number)
        if raise_on_failure and definitive_failure:
            raise
        return False


def _fetch_razorpay_contact(payment_id: Optional[str]) -> dict:
    """
    Best-effort read of the payer's phone/email from the Razorpay payment.

    Used by the pay-first checkout, where the storefront collects nothing before
    payment — Razorpay's popup captures contact + email, which we read back here.
    Returns {} on any failure so order creation never breaks.
    """
    if not payment_id or not settings.razorpay_key_id or not settings.razorpay_key_secret:
        return {}
    try:
        client = razorpay.Client(
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
        )
        p = client.payment.fetch(payment_id)
        email = p.get("email") or None
        if email and email.lower() == "void@razorpay.com":  # Razorpay placeholder
            email = None
        return {"contact": p.get("contact") or None, "email": email}
    except Exception as e:
        logger.warning("Razorpay contact fetch failed", error=str(e))
        return {}


async def claim_order_confirmation(razorpay_order_id: Optional[str]) -> bool:
    """
    Claim the right to send the ONE order-confirmation for a Razorpay payment.

    The website success-callback and the Razorpay webhook can both finalize the same
    payment; this Redis NX guard (keyed by razorpay_order_id) makes exactly one of them
    win, so the customer never gets the confirmation twice. Returns True (unguarded) when
    there's no razorpay_order_id — nothing to dedupe (e.g. an agent/dashboard order).
    """
    if not razorpay_order_id:
        return True
    import redis.asyncio as aioredis

    r = aioredis.from_url(settings.redis_url)
    try:
        return bool(
            await r.set(f"cc:rzp:confirm:{razorpay_order_id}", "1", nx=True, ex=7 * 24 * 3600)
        )
    finally:
        await r.aclose()


async def release_order_confirmation(razorpay_order_id: Optional[str]) -> None:
    """Release the once-per-payment guard so the other path can retry after a failed send."""
    if not razorpay_order_id:
        return
    import redis.asyncio as aioredis

    r = aioredis.from_url(settings.redis_url)
    try:
        await r.delete(f"cc:rzp:confirm:{razorpay_order_id}")
    finally:
        await r.aclose()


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
    send_whatsapp: bool = True,
    send_email: bool = True,
    razorpay_order_id: Optional[str] = None,
    currency: str = "INR",
) -> None:
    """
    Background task: send branded WhatsApp + HTML email order confirmations.

    Runs asynchronously without blocking the order response. WhatsApp goes from
    the brand's OWN number (never another brand's); email is brand-themed. Both
    are best-effort — failures are logged, never raised.

    De-duplicated per Razorpay payment: the website callback and the webhook can both
    invoke this for the same order; only the first claim actually sends (see
    claim_order_confirmation). A claim whose WhatsApp send fails is released so the
    other path can still reach the customer.
    """
    # Once-per-payment guard.
    if not await claim_order_confirmation(razorpay_order_id):
        logger.info(
            "Order confirmation already sent for this payment — skipping duplicate",
            order_number=order_number,
            razorpay_order_id=razorpay_order_id,
        )
        return

    whatsapp_sent: Optional[bool] = False
    track_url_base = BRAND_TRACK_URL.get(brand_slug)
    track_url = f"{track_url_base}{order_number}" if track_url_base else None

    # --- WhatsApp (from the brand's number) ---
    if send_whatsapp:
        try:
            async with async_session_maker() as db:
                channel = await get_brand_whatsapp_channel(db, brand_id)
                if channel is None:
                    raise ValueError("Brand has no WhatsApp channel; confirmation was not sent")
                client = whatsapp_client_for(channel)
                card_link_token = None
                if brand_slug == "carboncraft":
                    linked_order = (await db.execute(select(Order).where(
                        Order.brand_id == brand_id, Order.order_number == order_number,
                    ))).scalar_one_or_none()
                    if linked_order is None:
                        raise ValueError("Confirmation order not found for this brand")
                    card_link_token = _make_card_link_token(linked_order.id)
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
                    brand_slug=brand_slug,
                    confirmation_payment_id=razorpay_order_id,
                    card_link_token=card_link_token,
                    currency=currency,
                )
                whatsapp_sent = success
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
    if send_email and email:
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
                currency=currency,
            )
        except Exception as e:
            logger.error(
                "Failed to send order confirmation email",
                order_number=order_number,
                error=str(e),
            )

    # Only a known rejection/no-send releases the claim. None means the response
    # was lost or uncertain; another finalize attempt could duplicate an accepted send.
    if razorpay_order_id and whatsapp_sent is False:
        await release_order_confirmation(razorpay_order_id)


def _build_website_order_create(
    data: WebsiteOrderCreate,
    brand: Brand,
    resolved_name: str,
    resolved_phone: Optional[str],
    resolved_email: Optional[str],
) -> OrderCreate:
    """
    Map a website checkout payload -> OrderCreate (pricing + card type + shipping).

    The SINGLE source of truth shared by the browser finalize endpoint
    (create_website_order) and the Razorpay webhook's stash-based capture, so both build
    an identical order and the pricing (COD surcharge, pickup fee) can never diverge.
    """
    validate_market_cart(data.model_dump(), settings.uae_checkout_price_aed)
    service_type = ServiceType.DIY if data.service == "diy" else ServiceType.FULL_SERVICE
    payment_option = "advance"
    if data.paymentOption == "full-payment":
        payment_option = "full"
    elif data.paymentOption == "cod":
        payment_option = "cod"

    # subtotal = (card price [+20% COD, applied server-side]) + brand pickup fee if chosen.
    # New-site carts carry a tier: their deposit is tier-based and COD adds +20% on the
    # BALANCE only (the deposit is exempt). Legacy carts keep the original model.
    tier_deposit = Decimal("49") if data.market == "AE" else WEBSITE_TIER_DEPOSITS.get(data.tier or "")
    if data.advance_offer is not None:
        tier_deposit = resolve_deposit(data.model_dump(), brand.slug, settings.website_api_key, check_age=False)
    pickup_fee = get_pickup_fee(brand.slug)
    if brand.slug == "carboncraft" and not tier_deposit:
        # Legacy CarbonCraft carts (retired site, stash lives ≤48h) charged ₹350.
        pickup_fee = Decimal("350")
    card_price = Decimal(str(data.paymentDetails.price))
    if payment_option == "cod":
        if tier_deposit:
            balance = card_price - tier_deposit
            card_price = tier_deposit + (balance * COD_SURCHARGE_MULTIPLIER).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        else:
            card_price = (card_price * COD_SURCHARGE_MULTIPLIER).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
    subtotal = card_price + (pickup_fee if data.needsPickup else Decimal("0"))

    # New-site online advance = tier deposit + pickup add-on (both charged upfront),
    # so order.balance stays exactly the customer-facing "balance before dispatch".
    website_advance = None
    if tier_deposit and payment_option in ("advance", "cod"):
        website_advance = tier_deposit + (pickup_fee if data.needsPickup else Decimal("0"))

    return OrderCreate(
        currency=data.currency, market=data.market, shipping_country=data.shippingCountry,
        customer_name=resolved_name,
        customer_phone=resolved_phone,
        customer_email=resolved_email,
        service_type=service_type,
        card_type=_map_card_type(data.product.name, data.selectedColor),
        card_design=data.product.name,
        # The verified storefront cart contains exactly one card/design.
        quantity=1,
        customization_notes=data.requirements,
        name_on_card=data.nameOnCard,
        name_position=data.namePosition or "front",
        shipping_name=resolved_name,
        shipping_phone=resolved_phone,
        shipping_address=data.shippingAddress or "To be collected",
        shipping_city=data.shippingCity or "To be collected",
        shipping_state=data.shippingState or "To be collected",
        shipping_pincode=data.shippingPincode or ("" if data.market == "AE" else "000000"),
        subtotal=subtotal,
        discount=Decimal(str(data.paymentDetails.discount or 0)),
        payment_option=payment_option,
        razorpay_payment_id=data.razorpayPaymentId,
        razorpay_order_id=data.razorpayOrderId,
        source="website",
        pickup_requested=data.needsPickup,
        brand_id=brand.id,
        website_advance_amount=website_advance,
        website_payment_unverified=brand.slug == "carboncraft",
        acquisition=data.acquisition or (
            WebsiteAcquisition(utm_campaign=data.campaign) if data.campaign else None
        ),
    )


async def _link_custom_uploads(db: AsyncSession, order, refs: Optional[List[str]]) -> None:
    """
    Attach pre-uploaded custom-design files (/orders/custom-upload, order_id=None)
    to a just-created order so they show on the dashboard order view. Best-effort:
    non-UUID refs (e.g. the frontend's testmode-N placeholders) and already-linked
    attachments are skipped silently — a bad ref must never fail order creation.
    """
    if not refs:
        return
    from app.models.order_attachment import OrderAttachment

    linked = 0
    for ref in refs[:10]:
        try:
            attachment_id = UUID(str(ref))
        except (ValueError, TypeError):
            continue
        attachment = await db.get(OrderAttachment, attachment_id)
        if attachment is not None and attachment.order_id is None:
            attachment.order_id = order.id
            linked += 1
    if linked:
        await db.commit()
        logger.info("Custom uploads linked to order", order_number=order.order_number, count=linked)


# Hosts the selected-card image may be fetched from. The catalog lives on the old
# Shopify CDN today; our own domains are allowed for when images move in-house.
_PRODUCT_IMAGE_HOSTS = {"cdn.shopify.com", "carboncraft.in", "www.carboncraft.in"}
_PRODUCT_IMAGE_MAX_BYTES = 8 * 1024 * 1024
_PRODUCT_IMAGE_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}


async def _attach_product_image(db: AsyncSession, order, image_url: Optional[str]) -> None:
    """
    Download the selected catalog design's image and store it as an OrderAttachment,
    so agents see the exact card the customer paid for (dashboard order drawer →
    Attachments). The URL is injected server-side by the website proxy, but is treated
    as hostile anyway: https only, host whitelist, no redirects, image content-type,
    size cap. Best-effort — never raises; a missed image must not affect the order.
    Idempotent across the browser and webhook create paths via the "Selected card"
    description marker (both may run for the same order).
    """
    if not image_url:
        return
    try:
        from urllib.parse import urlparse
        from uuid import uuid4

        import httpx
        from sqlalchemy import select as _select

        from app.models.order_attachment import AttachmentType, OrderAttachment
        from app.services.file_service import FileService

        parsed = urlparse(image_url)
        if parsed.scheme != "https" or parsed.hostname not in _PRODUCT_IMAGE_HOSTS:
            logger.warning(
                "Selected-card image URL rejected",
                order_number=order.order_number, url=image_url[:200],
            )
            return

        existing = await db.execute(
            _select(OrderAttachment.id)
            .where(
                OrderAttachment.order_id == order.id,
                OrderAttachment.description.like("Selected card:%"),
            )
            .limit(1)
        )
        if existing.scalar_one_or_none() is not None:
            return

        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
            resp = await client.get(image_url)
        content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
        if resp.status_code != 200 or content_type not in _PRODUCT_IMAGE_EXT:
            logger.warning(
                "Selected-card image fetch rejected",
                order_number=order.order_number, http_status=resp.status_code, content_type=content_type,
            )
            return
        if len(resp.content) > _PRODUCT_IMAGE_MAX_BYTES:
            logger.warning(
                "Selected-card image too large",
                order_number=order.order_number, size=len(resp.content),
            )
            return

        ext = _PRODUCT_IMAGE_EXT[content_type]
        target_dir = FileService.UPLOAD_BASE_DIR / "images"
        target_dir.mkdir(parents=True, exist_ok=True)
        file_path = target_dir / f"{uuid4()}{ext}"
        file_path.write_bytes(resp.content)

        db.add(
            OrderAttachment(
                order_id=order.id,
                file_type=AttachmentType.IMAGE,
                file_path=str(file_path),
                file_name=f"selected-card-{order.order_number}{ext}",
                file_size=len(resp.content),
                mime_type=content_type,
                description=f"Selected card: {order.card_design or 'catalog design'}",
                storage_provider="local",
            )
        )
        await db.commit()
        logger.info(
            "Selected-card image attached",
            order_number=order.order_number, card=order.card_design, size=len(resp.content),
        )
    except Exception as e:
        logger.warning(
            "Selected-card image attach failed",
            order_number=getattr(order, "order_number", None), error=str(e),
        )


async def _stash_pending_order(razorpay_order_id: str, order: dict, brand: Brand) -> None:
    """
    Stash the full checkout cart (raw dict) in Redis keyed by razorpay_order_id (TTL 48h)
    so the Razorpay webhook can build a COMPLETE order if the browser success-callback
    never fires (the UPI silent-leak case).

    Stored UNVALIDATED on purpose: this runs on the checkout hot path and must NEVER break
    payment. The webhook validates the cart when it reads it and falls back to a minimal
    placeholder if it doesn't parse. Best-effort — swallows its own errors.
    """
    if not razorpay_order_id or not isinstance(order, dict):
        return
    import redis.asyncio as aioredis

    r = aioredis.from_url(settings.redis_url)
    try:
        payload = {"brand": brand.slug, "order": order}
        await r.set(
            f"cc:rzp:pending:{razorpay_order_id}", json.dumps(payload, default=str), ex=48 * 3600
        )
    finally:
        await r.aclose()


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
    strict_payment = brand.slug == "carboncraft"
    if strict_payment and not all((data.razorpayPaymentId, data.razorpayOrderId, data.razorpaySignature)):
        return JSONResponse(status_code=400, content={
            "success": False, "payment_verified": False,
            "message": "A verified checkout payment is required to confirm this order.",
        })

    from app.services import journey_checkout
    intent = await journey_checkout.by_provider(db, data.razorpayOrderId, brand.id) if data.razorpayOrderId else None
    if intent:
        data = WebsiteOrderCreate.model_validate(
            journey_checkout.restore_callback_cart(intent, data.model_dump(exclude_none=True)))

    logger.info(
        "Website order creation",
        customer_name=data.customerName,
        product=data.product.name,
        payment_option=data.paymentOption,
        brand=brand.slug,
    )

    # Pay-first checkout defers contact details until AFTER payment — read the
    # payer's phone/email back from the Razorpay payment so we can reach them
    # immediately and dedupe the customer correctly. Falls back to whatever the
    # form supplied (CarbonCraft's full-form flow still sends everything).
    # Only the pay-first flow omits the phone; CarbonCraft sends a full form and
    # is left completely unchanged (no extra Razorpay round-trip).
    rz_contact: dict = {}
    if not data.whatsappNumber and data.razorpayPaymentId:
        rz_contact = _fetch_razorpay_contact(data.razorpayPaymentId)
    resolved_name = data.customerName or "Customer"
    resolved_phone = data.whatsappNumber or rz_contact.get("contact")
    resolved_email = data.email or rz_contact.get("email")

    # Build the order (pricing + card type + shipping) via the shared builder — the
    # same one the Razorpay webhook uses for its stash-based capture, so both paths
    # produce an identical order.
    order_service = OrderService(db)
    try:
        order_data = _build_website_order_create(
            data, brand, resolved_name, resolved_phone, resolved_email
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    service_type = order_data.service_type
    payment_option = order_data.payment_option

    try:
        order = await order_service.create_order(order_data)
        await journey_checkout.link_order(db, intent, order)

        # Custom orders: attach the customer's pre-uploaded design files (best-effort).
        try:
            await _link_custom_uploads(db, order, data.customImageRefs)
        except Exception as e:
            logger.warning("Custom upload linking failed", order_number=order.order_number, error=str(e))

        # Catalog orders: attach the selected design's image (best-effort, never raises).
        await _attach_product_image(db, order, data.productImage)

        verified_payment = None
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
                verified_payment = await payment_service.record_website_payment(
                    order_id=order.id,
                    amount=reference_amount,
                    payment_type=payment_type,
                    razorpay_payment_id=data.razorpayPaymentId,
                    razorpay_order_id=data.razorpayOrderId,
                    razorpay_signature=data.razorpaySignature,
                    require_captured=strict_payment,
                )
                logger.info(
                    "Payment recorded for website order (Razorpay-verified)",
                    order_id=str(order.id),
                    order_number=order.order_number,
                )
            except ValueError as e:
                if strict_payment:
                    # Provisional order remains for signed webhook reconciliation.
                    # Release any row lock and never publish a paid confirmation.
                    await db.rollback()
                    logger.warning("Website payment verification pending", error=str(e))
                    return JSONResponse(status_code=202, content={
                        "success": False, "payment_verified": False,
                        "payment_status": "processing",
                        "message": "We are verifying your payment. Please do not pay again. Your order will be confirmed after payment verification.",
                    })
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
                if strict_payment:
                    await db.rollback()
                    logger.warning("Website payment verification unavailable", error=str(e))
                    return JSONResponse(status_code=202, content={
                        "success": False, "payment_verified": False,
                        "payment_status": "processing",
                        "message": "We are verifying your payment. Please do not pay again. Your order will be confirmed after payment verification.",
                    })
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
        # Immediate WhatsApp confirmation (we have the phone from Razorpay). The
        # branded EMAIL is sent later from /complete-details once we reliably have
        # email + address — unless the form already supplied an email here
        # (CarbonCraft's full-form flow), in which case send it now too.
        asyncio.create_task(
            _send_order_confirmation_notification(
                phone=resolved_phone or "",
                customer_name=resolved_name,
                order_number=order.order_number,
                product_name=data.product.name,
                amount=verified_payment.amount if verified_payment else Decimal(str(data.paymentDetails.payNow)),
                payment_type=payment_option,
                estimated_delivery=delivery_date.strftime("%d %B %Y") if data.market == "IN" else None,
                brand_id=brand.id,
                brand_name=brand.name,
                brand_color=brand.color,
                brand_slug=brand.slug,
                email=resolved_email,
                send_whatsapp=bool(resolved_phone),
                send_email=bool(data.email),
                razorpay_order_id=data.razorpayOrderId,
                currency=order.currency or "INR",
            )
        )

        # Checkout and Razorpay recovery use the same deferred reminder; the worker
        # rechecks payment, completion and fulfilment state immediately before send.
        await schedule_card_details_request(order, brand_slug=brand.slug)

        return WebsiteOrderResponse(
            success=True,
            order_id=order_id_numeric,
            order_number=order.order_number,
            message="Order created successfully",
            delivery_date=delivery_date.strftime("%Y-%m-%d") if data.market == "IN" else "",
            payment_verified=verified_payment is not None,
            verified_amount=float(verified_payment.amount) if verified_payment else None,
            verified_currency=(order.currency or "INR") if verified_payment else None,
            details_pending=data.market == "AE" and not (data.shippingAddress and data.shippingCity and data.shippingState and data.nameOnCard),
            first_paid_event_id=f"cc-first-paid-{order.id}" if verified_payment else None,
            order_token=_make_order_token(order.id),
            card_link_token=_make_card_link_token(order.id),
            customer_email=resolved_email,
            customer_phone=normalize_phone_for_db(resolved_phone) if resolved_phone else None,
        )

    except Exception as e:
        logger.error("Website order creation failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": str(e)},
        )


@router.post("/complete-details")
async def complete_order_details(
    data: OrderCompleteDetails,
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    POST /api/v1/orders/complete-details

    Pay-first flow: save the shipping + engraving details the customer provides
    AFTER payment. Authorised by the stateless HMAC order token returned at order
    creation — so only the buyer (who holds the token) can fill in their order.
    Updates ONLY deferred fields; never touches amount/status/payment.
    """
    order_service = OrderService(db)
    order = await order_service.get_order_by_number(data.orderNumber.strip().upper())

    if not order or order.brand_id != brand.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"success": False, "message": "Order not found"},
        )

    # Verify the order token (constant-time compare).
    if not hmac.compare_digest(_make_order_token(order.id), data.orderToken or ""):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"success": False, "message": "Invalid or expired order link"},
        )

    # Once an order is in fulfilment, details are locked (agent handles changes).
    if order.status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "success": False,
                "message": "Your order is already being prepared — contact support to change details.",
            },
        )

    if (data.market is not None and data.market != (order.market or "IN")) or (data.shippingCountry is not None and data.shippingCountry != (order.shipping_country or "IN")):
        raise HTTPException(status_code=400, detail="Destination cannot change after checkout")
    if (getattr(order, "market", None) or "IN") == "AE":
        try:
            validate_uae_address({"shippingCountry": "AE", "shippingState": data.shippingState or order.shipping_state, "shippingAddress": data.shippingAddress or order.shipping_address, "shippingCity": data.shippingCity or order.shipping_city})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    address = " ".join(p for p in [data.shippingAddress, data.shippingAddress2] if p).strip()
    await _guard_confirmed_collection_address(db, order, {
        "shipping_name": data.customerName, "shipping_phone": data.whatsappNumber,
        "shipping_address": address, "shipping_city": data.shippingCity,
        "shipping_state": data.shippingState, "shipping_pincode": data.shippingPincode})

    if data.whatsappNumber:
        try:
            normalized_phone = normalize_phone_for_db(data.whatsappNumber)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        # Delivery contact may be corrected with this order's token. Do not rewrite
        # the CRM customer's identity or merge WhatsApp histories implicitly.
        order.shipping_phone = normalized_phone

    if data.customerName:
        order.shipping_name = data.customerName
        if order.customer and (not order.customer.name or order.customer.name == "Customer"):
            order.customer.name = data.customerName
    if address:
        order.shipping_address = address
    if data.shippingCity:
        order.shipping_city = data.shippingCity
    if data.shippingState:
        order.shipping_state = data.shippingState
    if data.shippingPincode:
        order.shipping_pincode = data.shippingPincode
    if data.nameOnCard:
        order.name_on_card = data.nameOnCard
    if data.namePosition:
        order.name_position = data.namePosition
    if data.requirements:
        order.customization_notes = data.requirements
    if data.email and order.customer:
        order.customer.email = data.email

    order.updated_at = datetime.utcnow()
    from app.services.order_pickup_workflow import sync_order
    await sync_order(db, order)
    await db.commit()

    logger.info(
        "Website order details completed",
        order_number=order.order_number,
        brand=brand.slug,
    )

    # Now that we reliably have email + address, send the branded email confirmation.
    email_to = data.email or (order.customer.email if order.customer else None)
    if email_to:
        estimated = None if (order.market or "IN") == "AE" else (
            order.estimated_delivery.strftime("%d %B %Y") if order.estimated_delivery else "soon"
        )
        asyncio.create_task(
            _send_order_confirmation_notification(
                phone="",
                customer_name=data.customerName
                or (order.customer.name if order.customer else "Customer"),
                order_number=order.order_number,
                product_name=order.card_design or "Metal Card",
                amount=order.advance_paid + order.balance_paid,
                currency=order.currency or "INR",
                payment_type=(order.payment_status.value if order.payment_status else "advance"),
                estimated_delivery=estimated,
                brand_id=brand.id,
                brand_name=brand.name,
                brand_color=brand.color,
                brand_slug=brand.slug,
                email=email_to,
                send_whatsapp=False,
                send_email=True,
            )
        )

    return {
        "success": True,
        "order_number": order.order_number,
        "message": "Details saved",
        "pickup_token": await _forward_pickup_token(db, order),
    }


@router.get("/card-link/{token}")
async def card_link_info(
    token: str,
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    Bootstrap for the self-serve card-details page. Returns ONLY safe order context
    (never stored card data), gated by the self-contained card-link token.
    """
    order = await _order_from_card_token(db, token, brand)
    locked = order.status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED)

    # Hide placeholder shipping values (set when an order is created before the
    # customer fills in their address) so the form starts blank, not pre-filled junk.
    def _clean(v: Optional[str]) -> str:
        s = (v or "").strip()
        return "" if s in ("", "To be collected", "000000") else s

    return {
        "success": True,
        "order_number": order.order_number,
        "service_type": order.service_type.value if order.service_type else None,
        "card": order.card_design or "Metal Card",
        "card_type": order.card_type.value if order.card_type else None,
        "name_on_card": order.name_on_card or "",
        "member_since": order.card_member_since or "",
        # QR/UPI orders ask the customer to attach their payment screenshot.
        "collect_payment_proof": bool(order.awaiting_payment_verification),
        # Read-only price summary for the page.
        "currency": order.currency or "INR", "market": order.market or "IN", "shipping_country": order.shipping_country or "IN",
        "amount": float(order.amount) if order.amount is not None else None,
        "advance_amount": float(order.advance_amount) if order.advance_amount is not None else None,
        "advance_paid": float(order.advance_paid) if order.advance_paid is not None else None,
        "balance_due": float(order.balance_due) if order.balance_due is not None else None,
        # Shipping prefill (blank for fresh QR orders).
        "shipping_name": _clean(order.shipping_name),
        "shipping_address": _clean(order.shipping_address),
        "shipping_city": _clean(order.shipping_city),
        "shipping_state": _clean(order.shipping_state),
        "shipping_pincode": _clean(order.shipping_pincode),
        "shipping_phone": _clean(order.shipping_phone),
        "already_submitted": order.card_details_submitted_at is not None,
        "locked": locked,
        "pickup_token": await _forward_pickup_token(db, order),
    }


@router.post("/card-details")
async def submit_card_details(
    data: CardDetailsSubmit,
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    Store the customer's card-engraving details. Sensitive fields are encrypted at
    rest (app/core/crypto.py) and never logged. Gated by the card-link token;
    locked once the order is in fulfilment. The engraved name reuses name_on_card.
    """
    order = await _order_from_card_token(db, data.token, brand)
    if order.status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "success": False,
                "message": "Your order is already being prepared — contact support to change details.",
            },
        )

    if (getattr(order, "market", None) or "IN") == "AE":
        try:
            validate_uae_address({
                "shippingCountry": getattr(order, "shipping_country", None),
                "shippingState": data.shippingState or order.shipping_state,
                "shippingAddress": data.shippingAddress or order.shipping_address,
                "shippingCity": data.shippingCity or order.shipping_city,
            })
            if data.shippingPhone:
                data.shippingPhone = normalize_phone_for_db(data.shippingPhone)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    await _guard_confirmed_collection_address(db, order, {
        "shipping_name": data.shippingName, "shipping_phone": data.shippingPhone,
        "shipping_address": data.shippingAddress, "shipping_city": data.shippingCity,
        "shipping_state": data.shippingState, "shipping_pincode": data.shippingPincode})

    if data.nameOnCard and data.nameOnCard.strip():
        order.name_on_card = data.nameOnCard.strip()
    order.card_number_enc = encrypt_field((data.cardNumber or "").strip() or None)
    order.card_expiry_enc = encrypt_field((data.expiry or "").strip() or None)
    order.card_cvv_enc = encrypt_field((data.cvv or "").strip() or None)
    order.card_front_code_enc = encrypt_field((data.frontCode or "").strip() or None)
    order.card_member_since = (data.memberSince or "").strip() or None
    order.card_engraving_note = (data.note or "").strip() or None

    # Shipping (collected on the same page). Only overwrite with non-empty values.
    if data.shippingName and data.shippingName.strip():
        order.shipping_name = data.shippingName.strip()
        if order.customer and (not order.customer.name or order.customer.name == "Customer"):
            order.customer.name = data.shippingName.strip()
    if data.shippingAddress and data.shippingAddress.strip():
        order.shipping_address = data.shippingAddress.strip()
    if data.shippingCity and data.shippingCity.strip():
        order.shipping_city = data.shippingCity.strip()
    if data.shippingState and data.shippingState.strip():
        order.shipping_state = data.shippingState.strip()
    if data.shippingPincode and data.shippingPincode.strip():
        order.shipping_pincode = data.shippingPincode.strip()
    if data.shippingPhone and data.shippingPhone.strip():
        order.shipping_phone = data.shippingPhone.strip()

    order.card_details_submitted_at = datetime.utcnow()
    # Confirm the order ONLY if the advance is already verified/paid. Agent QR orders
    # stay PENDING here (awaiting supervisor verification of the payment screenshot).
    if order.status in {OrderStatus.PENDING, OrderStatus.ADVANCE_RECEIVED} and (
        order.payment_status in (PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID)
        or (order.payment_status == PaymentStatus.COD and (order.advance_paid or Decimal('0')) > 0)
    ) and not order.awaiting_payment_verification and order.total_paid >= (order.advance_amount or 0):
        order.status = OrderStatus.CONFIRMED
        if not order.confirmed_at:
            order.confirmed_at = datetime.utcnow()
    order.updated_at = datetime.utcnow()
    from app.services.order_pickup_workflow import sync_order
    await sync_order(db, order)
    await db.commit()

    logger.info(
        "Card details + shipping saved",
        order_number=order.order_number,
        brand=brand.slug,
    )
    return {"success": True, "order_number": order.order_number, "message": "Order details saved",
            "pickup_token": await _forward_pickup_token(db, order)}


@router.post("/payment-screenshot")
async def upload_payment_screenshot(
    token: str = Form(...),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    Store the customer's payment screenshot for an order (UPI/QR advance proof),
    gated by the card-link token. Saved as an OrderAttachment flagged is_payment_proof
    so a supervisor can review it on the dashboard before verifying the payment.
    """
    order = await _order_from_card_token(db, token, brand)
    if order.status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": "This order is already being prepared."},
        )

    from app.services.file_service import FileService

    service = FileService(db)
    try:
        attachment = await service.upload_file(
            file=file,
            order_id=order.id,
            description="Payment screenshot (customer-submitted)",
            is_payment_proof=True,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": str(e)},
        )

    logger.info("Payment screenshot uploaded", order_number=order.order_number, brand=brand.slug)
    return {
        "success": True,
        "attachment_id": str(attachment.id),
        "url": service.get_file_url(attachment),
    }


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

    # Compare complete identities; suffix matching can equate different countries.
    try:
        matches = normalize_phone_for_db(order.shipping_phone or "") == normalize_phone_for_db(data.phone)
    except ValueError:
        matches = False
    if not matches:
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
            "currency": order.currency or "INR", "market": order.market or "IN", "shipping_country": order.shipping_country or "IN",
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
    # Raw cart (UNVALIDATED — never reject checkout on a cart-shape mismatch; the webhook
    # validates it on read). Stashed so the webhook can build a complete order on a miss.
    order: Optional[dict] = Body(default=None, embed=True),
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
    pickup_fee = get_pickup_fee(brand.slug)

    logger.info("Creating Razorpay order for website", amount=amount, brand=brand.slug)

    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"success": False, "message": "Payment gateway not configured"},
        )

    requested = Decimal(str(amount))
    market = (order or {}).get("market", "IN")
    currency = (order or {}).get("currency", "INR")
    # --- Balance payment mint (new site's /track "pay balance") -----------------
    # The cart body carries {kind: "balance", orderNumber}: validate the amount
    # against THAT order's outstanding balance (server-side truth, not the catalog)
    # and tag the Razorpay order so the webhook reconciles it as a balance payment
    # instead of auto-creating a new order.
    if isinstance(order, dict) and order.get("kind") == "balance":
        order_number = str(order.get("orderNumber") or "").strip().upper()
        existing = await OrderService(db).get_order_by_number(order_number) if order_number else None
        if existing is None or existing.brand_id != brand.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"success": False, "message": "Order not found"},
            )
        already_paid = (existing.advance_paid or Decimal("0")) + (existing.balance_paid or Decimal("0"))
        balance_due = existing.amount - already_paid
        if balance_due <= 0 or not (Decimal("1") <= requested <= balance_due):
            logger.warning(
                "Balance mint rejected: amount does not match balance due",
                order_number=order_number, requested=str(requested), balance_due=str(balance_due),
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"success": False, "message": "Amount does not match the order's balance."},
            )
        client = razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))
        try:
            razorpay_order = client.order.create(
                {
                    "amount": int(requested * 100),
                    "currency": existing.currency or "INR",
                    "receipt": f"bal_{order_number}"[:40],
                    "notes": {
                        "brand": brand.slug,
                        "kind": "website_balance",
                        "order_number": order_number,
                    },
                }
            )
        except Exception as e:
            logger.error("Razorpay balance order creation failed", error=str(e))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"success": False, "message": f"Payment gateway error: {str(e)}"},
            )
        logger.info(
            "Razorpay BALANCE order created", razorpay_order_id=razorpay_order["id"],
            order_number=order_number, amount=str(requested),
        )
        return RazorpayOrderResponse(
            success=True,
            razorpay_order_id=razorpay_order["id"],
            razorpay_key_id=settings.razorpay_key_id,
            amount=int(requested * 100),
            currency=existing.currency or "INR",
        )

    if market == "AE":
        if brand.slug != "carboncraft" or not settings.uae_checkout_enabled:
            raise HTTPException(status_code=403, detail="UAE checkout is not enabled.")
        try:
            validate_market_cart(order, settings.uae_checkout_price_aed)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if requested != Decimal("49"):
            raise HTTPException(status_code=400, detail="Amount does not match the UAE offer.")
    elif market != "IN" or currency != "INR":
        raise HTTPException(status_code=400, detail="Unsupported market or currency.")

    # --- Standard checkout mint: validate amount against the brand catalog ------
    # Accepted: any full-payment amount inside a product's min..base(+pickup) range,
    # or a reserve deposit (brand tiers: CC ₹1,000/₹2,000) + optionally a pickup fee
    # (current or legacy — the old site's ₹350 carts live up to 48h in the stash).
    deposits = get_advance_deposits(brand.slug)
    accepted_pickup_fees = get_accepted_pickup_fees(brand.slug)
    valid_advance_amounts = {
        d + p for d in deposits for p in (Decimal("0"), *accepted_pickup_fees)
    }

    quote_deposit = None
    if isinstance(order, dict) and order.get("advance_offer") is not None:
        try:
            quote_deposit = resolve_deposit(order, brand.slug, settings.website_api_key)
            quote_amount = quote_deposit + (pickup_fee if order.get("needsPickup") else Decimal("0"))
            if requested != quote_amount:
                raise ValueError("The payment amount does not match the booking quote.")
            order = {**order, "advance_offer": {**verify_offer(order["advance_offer"], settings.website_api_key), "token": order["advance_offer"]["token"]}}
        except (ValueError, ArithmeticError) as exc:
            raise HTTPException(status_code=400, detail={"success": False, "message": str(exc)}) from exc
    amount_valid = market == "AE" or requested in valid_advance_amounts or quote_deposit is not None
    if not amount_valid:
        for product_key, prices in PRODUCT_PRICE_CATALOG.items():
            base = prices["base"]
            min_price = prices["min"]
            # Full payment range (with/without pickup)
            if min_price <= requested <= base + pickup_fee:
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

    amount_paise = int(requested * 100)

    # Persist transaction recovery before a provider order can exist. Redis is
    # still populated for legacy readers, but is no longer the recovery authority.
    from app.services import journey_checkout
    intent = None
    if brand.slug == "carboncraft":
        if not isinstance(order, dict):
            raise HTTPException(status_code=400, detail="Checkout details are required")
        try:
            durable_cart = WebsiteOrderCreate.model_validate(order).model_dump(mode="json", exclude_none=True)
            intent, must_create = await journey_checkout.prepare(db, brand.id, durable_cart, amount_paise, currency)
        except journey_checkout.IntentConflict as exc:
            await db.rollback()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if not must_create:
            return RazorpayOrderResponse(success=True, razorpay_order_id=intent.provider_order_id,
                razorpay_key_id=settings.razorpay_key_id, amount=intent.amount_minor, currency=intent.currency)

    try:
        razorpay_order = client.order.create(
            {
                "amount": amount_paise,
                "currency": currency,
                "receipt": f"web_{int(datetime.now().timestamp())}",
                # Tag the order so the Razorpay webhook can (a) attribute the brand
                # and (b) tell a website checkout apart from an agent razorpay.me
                # link, and create the order server-side if the browser callback
                # never fires (the UPI silent-leakage fix).
                "notes": {"brand": brand.slug, "kind": "website_order", "market": market, "currency": currency,
                    **({"journey_intent_id": str(intent.id)} if intent else {})},
            }
        )

        if intent:
            await journey_checkout.bind_provider(db, intent.id, brand.id, razorpay_order)

        logger.info(
            "Razorpay order created (price-validated)",
            razorpay_order_id=razorpay_order["id"],
            amount=amount,
        )

        # Phase 2: stash the full cart so the webhook can build a COMPLETE order if the
        # browser success-callback never fires (UPI silent-leak). Best-effort.
        if order is not None:
            try:
                await _stash_pending_order(razorpay_order["id"], order, brand)
            except Exception as e:
                logger.warning("Razorpay order: cart stash failed", error=str(e))

        return RazorpayOrderResponse(
            success=True,
            razorpay_order_id=razorpay_order["id"],
            razorpay_key_id=settings.razorpay_key_id,
            amount=amount_paise,
            currency=currency,
        )

    except Exception as e:
        logger.error("Razorpay order creation failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"success": False, "message": f"Payment gateway error: {str(e)}"},
        )


@router.post("/stash-cart")
async def stash_website_cart(
    payload: StashCartRequest,
    brand: Brand = Depends(get_website_brand),
):
    """
    Stash a checkout cart for a Razorpay order minted CLIENT-SIDE (CarbonCraft mints its
    own Razorpay order), so the webhook can build a COMPLETE order on a browser-callback
    miss. MetalExpress mints via create-razorpay-order and stashes there instead.
    Best-effort — failures never block checkout.
    """
    try:
        await _stash_pending_order(payload.razorpay_order_id, payload.order, brand)
    except Exception as e:
        logger.warning("stash-cart failed", razorpay_order_id=payload.razorpay_order_id, error=str(e))
        return {"success": False}
    return {"success": True}


@router.post("/custom-upload")
async def upload_custom_design_files(
    files: List[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    POST /api/v1/orders/custom-upload — persist a custom-design brief's reference
    files BEFORE checkout (the "Design Your Own" flow). Files are stored unlinked
    (order_id=None); /orders/create links them via customImageRefs once the order
    exists (browser path and webhook stash path both do this).

    Contract (matches the new site's /api/custom/upload proxy):
    multipart files[] (≤5 files, ≤12MB each, images/PDF) →
    {"success": true, "files": [{"ref": <attachment id>, "url": ..., "name": ...}]}
    """
    from app.services.file_service import FileService

    MAX_FILES = 5
    MAX_BYTES = 12 * 1024 * 1024

    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": "No files provided"},
        )
    if len(files) > MAX_FILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": f"Maximum {MAX_FILES} files allowed"},
        )

    file_service = FileService(db)
    uploaded = []
    for f in files:
        # Enforce the tighter custom-brief cap (12MB) ahead of FileService's 20MB.
        content = await f.read()
        if len(content) > MAX_BYTES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"success": False, "message": f"{f.filename or 'File'} is over 12MB"},
            )
        await f.seek(0)
        try:
            attachment = await file_service.upload_file(
                file=f,
                order_id=None,
                description=f"Custom design reference ({brand.slug} website upload)",
            )
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"success": False, "message": str(e)},
            )
        uploaded.append(
            {
                "ref": str(attachment.id),
                "url": f"{settings.public_base_url}{file_service.get_file_url(attachment)}",
                "name": attachment.file_name,
            }
        )

    logger.info("Custom design files uploaded", brand=brand.slug, count=len(uploaded))
    return {"success": True, "files": uploaded}


@router.post("/balance")
async def record_website_balance_payment(
    data: BalancePaymentSubmit,
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    POST /api/v1/orders/balance — browser-side finalize for an on-site balance
    payment (/track page). The Razorpay order was minted by create-razorpay-order's
    balance branch (validated against the order's balance due). Signature verified
    fail-closed here; the recorded amount comes from Razorpay's API, and
    record_payment_link_paid is idempotent by payment id (the webhook may win the race).
    """
    order = await OrderService(db).get_order_by_number(data.orderNumber.strip().upper())
    if order is None or order.brand_id != brand.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"success": False, "message": "Order not found"},
        )

    expected = hmac.new(
        settings.razorpay_key_secret.encode(),
        f"{data.razorpayOrderId}|{data.razorpayPaymentId}".encode(),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, data.razorpaySignature):
        logger.warning(
            "Balance payment signature invalid",
            order_number=order.order_number, razorpay_payment_id=data.razorpayPaymentId,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": "Payment verification failed"},
        )

    try:
        payment = await PaymentService(db).record_payment_link_paid(
            payment_link_id=None,
            razorpay_payment_id=data.razorpayPaymentId,
            order_number=order.order_number,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": str(e)},
        )
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": "Could not record balance payment"},
        )

    # The shared browser helper also handles this legacy balance route. Report its
    # own verified cash, but never return an acquisition event for a balance.
    if brand.slug == "carboncraft":
        try:
            if (payment.order_id != order.id or payment.brand_id != brand.id
                    or payment.status != TransactionStatus.SUCCESS
                    or payment.payment_type != PaymentType.BALANCE
                    or not payment.verified_at or payment.amount <= 0):
                raise ValueError("Balance payment verification is incomplete")
            PaymentService._validate_captured_checkout(
                order, PaymentType.BALANCE, data.razorpayOrderId,
                payment.amount, payment.gateway_response or {},
            )
        except ValueError:
            return JSONResponse(status_code=202, content={
                "success": False, "payment_verified": False, "payment_status": "processing",
                "message": "We are verifying your balance payment. Please do not pay again.",
            })

    await db.refresh(order)
    return {
        "success": True,
        "order_number": order.order_number,
        "payment_status": order.payment_status.value,
        "payment_verified": True,
        "verified_amount": float(payment.amount),
        "verified_currency": order.currency or "INR",
    }


@router.post("/refund-request")
async def request_order_refund(
    data: RefundRequestSubmit,
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    POST /api/v1/orders/refund-request — customer-initiated refund request
    ("refundable until engraving starts"). No money moves here: the order is
    flagged for review so it surfaces on the dashboard; an admin processes the
    actual refund via the existing admin refund endpoint.
    """
    order = await OrderService(db).get_order_by_number(data.orderNumber.strip().upper())
    if order is None or order.brand_id != brand.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"success": False, "message": "Order not found"},
        )

    if order.status not in REFUND_REQUESTABLE_STATUSES:
        return {
            "success": False,
            "message": "Crafting has already started on this order — message us on WhatsApp and we'll sort it out.",
        }

    reason = (data.reason or "no reason given").strip()[:500]
    order.flagged_for_review = True
    order.flag_reason = f"REFUND REQUESTED by customer via website: {reason}"
    await db.commit()

    logger.info(
        "Refund requested via website",
        order_number=order.order_number, brand=brand.slug, reason=reason[:100],
    )
    return {
        "success": True,
        "message": "Refund request received — our team will process it shortly.",
    }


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
        "currency": order.currency or "INR",
        "market": order.market or "IN",
        "shipping_country": order.shipping_country or "IN",
        "total": float(order.amount),
        "advance_paid": float(order.advance_paid or 0),
        "balance_due": float(order.balance_due),
        "tracking_number": order.tracking_number,
        "courier": order.courier,
    }
