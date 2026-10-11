"""
CarbonCraft AI System - Payment Service with Razorpay Integration

Handles payment creation, verification, and tracking.

SECURITY: All payment amounts are verified server-side against Razorpay.
The backend NEVER trusts client-provided amounts for Razorpay payments.
"""

import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import razorpay
import structlog
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.services.lead_scoring_service import score_order_event

logger = structlog.get_logger(__name__)

# Product price catalog — single source of truth for server-side validation.
# CarbonCraft catalog (unchanged — do not break the working fraud validation).
PRODUCT_PRICE_CATALOG = {
    "matte_black_metal": {"base": Decimal("2999"), "min": Decimal("2499")},
    "glossy_metal": {"base": Decimal("2999"), "min": Decimal("2499")},
    "gold_metal": {"base": Decimal("4999"), "min": Decimal("4499")},
    "rose_gold_metal": {"base": Decimal("4999"), "min": Decimal("4499")},
    "custom_design": {"base": Decimal("3499"), "min": Decimal("3499")},
    "nfc_card": {"base": Decimal("6999"), "min": Decimal("6499")},
}

# MetalExpress catalog (AmEx metal conversions). "min" reflects the DIY self-transfer
# −₹500 option. Forest design is ₹3,999 (₹3,499 self), hence the amex_3999 tier.
METALEXPRESS_PRICE_CATALOG = {
    "amex_2999": {"base": Decimal("2999"), "min": Decimal("2499")},
    "amex_3499": {"base": Decimal("3499"), "min": Decimal("2999")},
    "amex_3999": {"base": Decimal("3999"), "min": Decimal("3499")},
}

# Brand slug -> price catalog. Defaults to CarbonCraft.
_BRAND_PRICE_CATALOGS = {
    "carboncraft": PRODUCT_PRICE_CATALOG,
    "metalexpress": METALEXPRESS_PRICE_CATALOG,
}


def get_price_catalog(brand_slug: str) -> dict:
    """Return the server-side price catalog for a brand (used for amount validation)."""
    return _BRAND_PRICE_CATALOGS.get(brand_slug, PRODUCT_PRICE_CATALOG)


# Doorstep card-pickup add-on fee per brand (₹). The customer can opt in at
# checkout to have us collect their card instead of couriering it themselves.
# CarbonCraft = ₹400 (new site, 2026-07); MetalExpress = ₹400. Server-side truth —
# the client never sets the fee (it only sends a needsPickup flag).
DEFAULT_PICKUP_FEE = Decimal("400")
_BRAND_PICKUP_FEE = {
    "carboncraft": Decimal("400"),
    "metalexpress": Decimal("400"),
}

# Fees still accepted in payment validation beyond the current one. CarbonCraft's
# OLD site charged ₹350 and its stashed carts live up to 48h — drop the 350 entry
# once the old website is fully retired.
_BRAND_LEGACY_PICKUP_FEES = {
    "carboncraft": (Decimal("350"),),
}

# Reserve-deposit tiers per brand (₹) accepted as an online "advance" charge.
# CarbonCraft's new site reserves Classic with ₹1,000 and TapNpay with ₹2,000;
# MetalExpress keeps the single ₹1,000 advance.
_BRAND_ADVANCE_DEPOSITS = {
    "carboncraft": (Decimal("1000"), Decimal("2000")),
    "metalexpress": (Decimal("1000"),),
}


def get_pickup_fee(brand_slug: str) -> Decimal:
    """Return the doorstep-pickup add-on fee for a brand."""
    return _BRAND_PICKUP_FEE.get(brand_slug, DEFAULT_PICKUP_FEE)


def get_accepted_pickup_fees(brand_slug: str) -> tuple:
    """All pickup fees payment validation accepts for a brand (current + legacy)."""
    return (get_pickup_fee(brand_slug),) + _BRAND_LEGACY_PICKUP_FEES.get(brand_slug, ())


def get_advance_deposits(brand_slug: str) -> tuple:
    """Valid online reserve-deposit amounts for a brand."""
    return _BRAND_ADVANCE_DEPOSITS.get(brand_slug, (Decimal("1000"),))


class PaymentService:
    """Service for managing payments with Razorpay integration."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self._razorpay_client = None

    @property
    def razorpay_client(self) -> razorpay.Client:
        """Lazy initialization of Razorpay client."""
        if self._razorpay_client is None:
            if not settings.razorpay_key_id or not settings.razorpay_key_secret:
                raise ValueError("Razorpay credentials not configured")
            self._razorpay_client = razorpay.Client(
                auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
            )
        return self._razorpay_client

    # =========================================================================
    # SECURITY: Server-side verification helpers
    # =========================================================================

    # Maximum pickup fee that can be added on top of order amount. This is a
    # verification *buffer* (the largest add-on across all brands — see
    # get_pickup_fee); order.amount already includes the brand's actual fee.
    PICKUP_FEE = Decimal("400")

    def _verify_razorpay_amount(
        self,
        razorpay_payment_id: str,
        order: Order,
    ) -> Tuple[Decimal, PaymentMethod, dict]:
        """
        Fetch actual payment from Razorpay API and validate against order context.

        Returns (verified_amount, payment_method, raw_razorpay_response).
        Raises ValueError if payment is invalid or amount is fraudulent.

        SECURITY: The recorded amount ALWAYS comes from Razorpay, never from
        the client. Validation is against the ORDER (server-side truth), not
        against what the frontend claims was paid.

        Valid amounts for any order:
        - Full payment: order.amount to order.amount + ₹350 (pickup fee)
        - Advance: ₹1,000 or ₹1,350 (with pickup)
        - Any amount between ₹100 and order.amount + ₹350
        """
        try:
            rz_payment = self.razorpay_client.payment.fetch(razorpay_payment_id)
        except Exception as e:
            logger.error(
                "PAYMENT_VERIFY_FAILED: Cannot fetch payment from Razorpay",
                razorpay_payment_id=razorpay_payment_id,
                error=str(e),
            )
            raise ValueError(f"Cannot verify payment with Razorpay: {e}")

        # Check payment status — must be captured or authorized
        rz_status = rz_payment.get("status", "")
        if rz_status not in ("captured", "authorized"):
            logger.error(
                "PAYMENT_VERIFY_FAILED: Razorpay payment not captured",
                razorpay_payment_id=razorpay_payment_id,
                razorpay_status=rz_status,
            )
            raise ValueError(
                f"Payment {razorpay_payment_id} status is '{rz_status}', not captured"
            )

        if rz_payment.get("currency") != (getattr(order, "currency", None) or "INR"):
            raise ValueError("Payment currency does not match order")

        # Extract actual amount from Razorpay (in minor units)
        rz_amount_paise = rz_payment.get("amount", 0)
        actual_amount = Decimal(str(rz_amount_paise)) / 100

        # FRAUD CHECK: Validate amount is reasonable for this order
        # Maximum valid = order amount + pickup fee
        max_valid = order.amount + self.PICKUP_FEE
        min_valid = Decimal("100")  # Absolute minimum for any real payment

        if actual_amount < min_valid and order.amount > Decimal("1000"):
            logger.critical(
                "FRAUD_DETECTED: Razorpay amount suspiciously small",
                razorpay_payment_id=razorpay_payment_id,
                actual_amount=float(actual_amount),
                order_amount=float(order.amount),
                order_number=order.order_number,
            )
            raise ValueError(
                f"Fraudulent payment: ₹{actual_amount} on ₹{order.amount} order"
            )

        if actual_amount > max_valid:
            logger.warning(
                "PAYMENT_EXCEEDS_ORDER: Amount higher than order + pickup",
                razorpay_payment_id=razorpay_payment_id,
                actual_amount=float(actual_amount),
                max_valid=float(max_valid),
                order_number=order.order_number,
            )
            # Don't reject — customer may have overpaid; flag for review
            order.flagged_for_review = True
            order.flag_reason = (
                f"Payment ₹{actual_amount} exceeds order ₹{order.amount} + pickup ₹{self.PICKUP_FEE}"
            )

        # Extract payment method
        method_str = rz_payment.get("method", "upi")
        method_map = {
            "upi": PaymentMethod.UPI,
            "card": PaymentMethod.CARD,
            "netbanking": PaymentMethod.NETBANKING,
            "wallet": PaymentMethod.WALLET,
        }
        payment_method = method_map.get(method_str, PaymentMethod.UPI)

        logger.info(
            "PAYMENT_VERIFIED: Amount confirmed with Razorpay",
            razorpay_payment_id=razorpay_payment_id,
            verified_amount=float(actual_amount),
            order_amount=float(order.amount),
            order_number=order.order_number,
            method=method_str,
        )

        return actual_amount, payment_method, rz_payment

    async def _check_duplicate_payment(
        self,
        razorpay_payment_id: str,
    ) -> Optional[Payment]:
        """
        Check if a payment with this Razorpay payment ID already exists.
        Returns existing payment if found (idempotency guard).
        """
        if not razorpay_payment_id:
            return None

        result = await self.db.execute(
            select(Payment).where(
                and_(
                    Payment.razorpay_payment_id == razorpay_payment_id,
                    Payment.status == TransactionStatus.SUCCESS,
                )
            )
        )
        return result.scalar_one_or_none()

    def _validate_amount_against_order(
        self,
        amount: Decimal,
        order: Order,
        payment_type: PaymentType,
        context: str = "payment",
    ) -> None:
        """
        Validate that a payment amount is reasonable for the order.
        Raises ValueError with details if suspicious.

        Accounts for ₹350 pickup fee that may be added to any payment.
        """
        if amount <= 0:
            raise ValueError(f"Payment amount must be positive, got ₹{amount}")

        # Maximum valid includes pickup fee buffer
        max_with_pickup = order.amount + self.PICKUP_FEE

        total_already_paid = (order.advance_paid or Decimal("0")) + (
            order.balance_paid or Decimal("0")
        )
        balance_due = order.amount - total_already_paid

        if payment_type == PaymentType.FULL:
            if amount > max_with_pickup:
                raise ValueError(
                    f"Payment ₹{amount} exceeds order amount ₹{order.amount} + pickup"
                )
        elif payment_type == PaymentType.BALANCE:
            if amount > balance_due + self.PICKUP_FEE:
                raise ValueError(
                    f"Balance payment ₹{amount} exceeds balance due ₹{balance_due} + pickup"
                )
        # For ADVANCE, any positive amount up to order total + pickup is valid

        if amount > max_with_pickup:
            raise ValueError(
                f"Payment ₹{amount} exceeds order total ₹{order.amount} + pickup ₹{self.PICKUP_FEE}"
            )

        # Flag suspiciously small payments on large orders
        if amount < Decimal("50") and order.amount > Decimal("1000"):
            logger.warning(
                "SUSPICIOUS_PAYMENT: Very small amount on large order",
                amount=float(amount),
                order_amount=float(order.amount),
                order_number=order.order_number,
                context=context,
            )

    # =========================================================================
    # Razorpay Order Creation
    # =========================================================================

    async def create_razorpay_order(
        self,
        amount: Decimal,
        order_id: uuid.UUID,
        notes: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """
        Create a Razorpay order for payment.

        SECURITY: Validates the requested amount against the order's expected
        amount to prevent creating Razorpay orders for manipulated amounts.
        """
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # SECURITY: Validate amount against order
        self._validate_amount_against_order(amount, order, PaymentType.ADVANCE, "create_razorpay_order")

        # Amount in paise (Razorpay uses smallest currency unit)
        amount_paise = int(amount * 100)

        # Create Razorpay order
        razorpay_order = self.razorpay_client.order.create(
            {
                "amount": amount_paise,
                "currency": getattr(order, "currency", None) or "INR",
                "receipt": order.order_number,
                "notes": notes
                or {
                    "order_id": str(order_id),
                    "order_number": order.order_number,
                    "customer_name": order.shipping_name or "",
                    "customer_phone": order.shipping_phone or "",
                },
            }
        )

        logger.info(
            "Created Razorpay order",
            razorpay_order_id=razorpay_order["id"],
            order_id=str(order_id),
            amount=float(amount),
        )

        # Update order with Razorpay order ID
        order.razorpay_order_id = razorpay_order["id"]
        await self.db.commit()

        return {
            "razorpay_order_id": razorpay_order["id"],
            "razorpay_key_id": settings.razorpay_key_id,
            "amount": amount_paise,
            "currency": getattr(order, "currency", None) or "INR",
            "order_number": order.order_number,
            "prefill": {"name": order.shipping_name, "contact": order.shipping_phone},
        }

    def verify_payment_signature(
        self,
        razorpay_order_id: str,
        razorpay_payment_id: str,
        razorpay_signature: str,
    ) -> bool:
        """
        Verify Razorpay payment signature.
        Returns True if signature is valid.
        """
        try:
            self.razorpay_client.utility.verify_payment_signature(
                {
                    "razorpay_order_id": razorpay_order_id,
                    "razorpay_payment_id": razorpay_payment_id,
                    "razorpay_signature": razorpay_signature,
                }
            )
            return True
        except razorpay.errors.SignatureVerificationError:
            logger.warning(
                "Invalid payment signature",
                razorpay_order_id=razorpay_order_id,
                razorpay_payment_id=razorpay_payment_id,
            )
            return False

    async def record_payment(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        payment_type: PaymentType,
        razorpay_payment_id: str,
        razorpay_order_id: str,
        razorpay_signature: str,
        method: str = "upi",
    ) -> Payment:
        """
        Record a successful Razorpay payment after verification.

        SECURITY: Amount is verified against Razorpay API, NOT trusted from client.
        The `amount` parameter is treated as the EXPECTED amount for comparison only.
        """
        # 1. Check for duplicate payment (idempotency)
        existing = await self._check_duplicate_payment(razorpay_payment_id)
        if existing:
            logger.info(
                "Duplicate payment detected, returning existing",
                razorpay_payment_id=razorpay_payment_id,
                existing_payment_id=str(existing.id),
            )
            return existing

        # 2. Verify Razorpay signature
        if not self.verify_payment_signature(
            razorpay_order_id, razorpay_payment_id, razorpay_signature
        ):
            raise ValueError("Invalid payment signature")

        # 3. Get order
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # 4. SECURITY: Verify amount with Razorpay API (uses order context, not client amount)
        verified_amount, payment_method, rz_response = self._verify_razorpay_amount(
            razorpay_payment_id, order
        )

        # 6. Create payment record with VERIFIED amount
        payment = Payment(
            order_id=order_id,
            amount=verified_amount,
            currency=getattr(order, "currency", None) or "INR",
            payment_type=payment_type,
            razorpay_payment_id=razorpay_payment_id,
            razorpay_order_id=razorpay_order_id,
            razorpay_signature=razorpay_signature,
            status=TransactionStatus.SUCCESS,
            method=payment_method,
            verified_at=datetime.utcnow(),
            gateway_response=rz_response,
        )

        self.db.add(payment)

        # 7. Update order payment status
        order.razorpay_payment_id = razorpay_payment_id

        if payment_type == PaymentType.FULL:
            order.payment_status = PaymentStatus.FULLY_PAID
            order.advance_paid = verified_amount
        elif payment_type == PaymentType.ADVANCE:
            order.advance_paid = verified_amount
            # COD keeps its status (the remaining balance is collected as cash on
            # delivery, not before dispatch); a normal advance moves to ADVANCE_PAID.
            if order.payment_status != PaymentStatus.COD:
                order.payment_status = PaymentStatus.ADVANCE_PAID
        elif payment_type == PaymentType.BALANCE:
            total_paid = await self._get_total_paid(order_id) + verified_amount
            if total_paid >= order.amount:
                order.payment_status = PaymentStatus.FULLY_PAID
            order.balance_paid += verified_amount

        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "Payment recorded (Razorpay-verified)",
            payment_id=str(payment.id),
            order_id=str(order_id),
            verified_amount=float(verified_amount),
            payment_type=payment_type.value,
        )

        # Update lead score
        try:
            await score_order_event(
                db=self.db,
                customer_id=order.customer_id,
                event_type="payment_received",
                order_value=verified_amount,
            )
        except Exception as e:
            logger.warning("Lead scoring failed for payment", error=str(e))

        return payment

    async def record_website_payment(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        payment_type: PaymentType,
        razorpay_payment_id: str,
        razorpay_order_id: str,
        razorpay_signature: Optional[str] = None,
        method: str = "upi",
        require_captured: bool = False,
    ) -> Payment:
        """
        Record a payment from website checkout.

        SECURITY FIX (2026-04-13): No longer trusts client-provided amount.
        Verifies both signature and amount directly with Razorpay API.
        The `amount` parameter is the EXPECTED amount for comparison only.
        """
        if require_captured and razorpay_signature and not self.verify_payment_signature(
            razorpay_order_id, razorpay_payment_id, razorpay_signature
        ):
            raise ValueError("Invalid payment signature")
        # Serialize browser/webhook finalization for the same website order. Both
        # paths hold this row lock through the payment commit before checking again.
        order = None
        if require_captured:
            locked = await self.db.execute(
                select(Order).where(Order.id == order_id).with_for_update()
                .execution_options(populate_existing=True)
            )
            order = locked.scalar_one_or_none()
            if not order:
                raise ValueError("Order not found")
            if order.razorpay_order_id != razorpay_order_id:
                raise ValueError("Payment does not belong to this checkout")

        # 1. Check for duplicate payment (idempotency)
        existing = await self._check_duplicate_payment(razorpay_payment_id)
        if existing:
            if existing.order_id != order_id or existing.razorpay_order_id != razorpay_order_id:
                raise ValueError("Payment already belongs to another order")
            if require_captured and (existing.brand_id != order.brand_id or not existing.verified_at):
                raise ValueError("Payment verification does not match this order")
            if require_captured:
                if existing.status != TransactionStatus.SUCCESS or existing.amount <= 0:
                    raise ValueError("Payment is not successfully verified")
                if existing.payment_type not in (PaymentType.ADVANCE, PaymentType.FULL):
                    raise ValueError("This payment is not an initial checkout payment")
                provider = existing.gateway_response or {}
                if provider.get("status") != "captured":
                    # Older successful rows may have represented authorization only.
                    # Recheck capture rather than declaring their cash received.
                    amount, _, provider = self._verify_razorpay_amount(razorpay_payment_id, order)
                    self._validate_captured_checkout(order, existing.payment_type, razorpay_order_id, amount, provider)
                    existing.gateway_response = provider
                    await self.db.commit()
                else:
                    self._validate_captured_checkout(
                        order, existing.payment_type, razorpay_order_id, existing.amount, provider
                    )
                # Release the read/update lock even for an idempotent replay.
                await self.db.commit()
            logger.info(
                "Duplicate website payment detected, returning existing",
                razorpay_payment_id=razorpay_payment_id,
            )
            return existing

        # 2. Verify signature server-side (no longer trusting frontend verification)
        if razorpay_signature:
            if not self.verify_payment_signature(
                razorpay_order_id, razorpay_payment_id, razorpay_signature
            ):
                logger.error(
                    "WEBSITE_PAYMENT_SIGNATURE_INVALID",
                    razorpay_payment_id=razorpay_payment_id,
                    razorpay_order_id=razorpay_order_id,
                )
                raise ValueError("Invalid payment signature")

        # 3. Get order
        order = order or await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # 4. SECURITY: Verify with Razorpay API using ORDER context
        # The amount parameter (from frontend payNow) is NOT used for comparison.
        # Razorpay tells us what was ACTUALLY paid. We validate it's reasonable
        # for this order (not ₹1 on a ₹2999 order, not more than order + pickup).
        verified_amount, payment_method, rz_response = self._verify_razorpay_amount(
            razorpay_payment_id, order
        )
        if require_captured:
            self._validate_captured_checkout(
                order, payment_type, razorpay_order_id, verified_amount, rz_response
            )

        # 5. Create payment record with VERIFIED amount (from Razorpay, not frontend)
        payment = Payment(
            order_id=order_id,
            brand_id=order.brand_id,
            amount=verified_amount,
            currency=getattr(order, "currency", None) or "INR",
            payment_type=payment_type,
            razorpay_payment_id=razorpay_payment_id,
            razorpay_order_id=razorpay_order_id,
            razorpay_signature=razorpay_signature,
            status=TransactionStatus.SUCCESS,
            method=payment_method,
            verified_at=datetime.utcnow(),
            gateway_response=rz_response,
            notes="Website checkout payment (Razorpay-verified)",
        )

        self.db.add(payment)

        # 6. Update order payment status
        order.razorpay_payment_id = razorpay_payment_id
        order.razorpay_order_id = razorpay_order_id
        if require_captured and payment_type in (PaymentType.ADVANCE, PaymentType.FULL):
            if order.status == OrderStatus.PENDING:
                order.status = OrderStatus.CONFIRMED
            order.confirmed_at = order.confirmed_at or datetime.utcnow()

        if payment_type == PaymentType.FULL:
            order.payment_status = PaymentStatus.FULLY_PAID
            order.advance_paid = verified_amount
        elif payment_type == PaymentType.ADVANCE:
            order.advance_paid = verified_amount
            # COD keeps its status (the remaining balance is collected as cash on
            # delivery, not before dispatch); a normal advance moves to ADVANCE_PAID.
            if order.payment_status != PaymentStatus.COD:
                order.payment_status = PaymentStatus.ADVANCE_PAID
        elif payment_type == PaymentType.BALANCE:
            total_paid = await self._get_total_paid(order_id) + verified_amount
            if total_paid >= order.amount:
                order.payment_status = PaymentStatus.FULLY_PAID
            order.balance_paid += verified_amount

        from app.services.order_pickup_workflow import sync_order
        await sync_order(self.db, order)
        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "Website payment recorded (Razorpay-verified)",
            payment_id=str(payment.id),
            order_id=str(order_id),
            verified_amount=float(verified_amount),
            payment_type=payment_type.value,
            razorpay_payment_id=razorpay_payment_id,
        )

        # Update lead score
        try:
            await score_order_event(
                db=self.db,
                customer_id=order.customer_id,
                event_type="payment_received",
                order_value=verified_amount,
            )
        except Exception as e:
            logger.warning("Lead scoring failed for payment", error=str(e))

        return payment

    @staticmethod
    def _validate_captured_checkout(
        order: Order, payment_type: PaymentType, razorpay_order_id: str,
        amount: Decimal, provider: dict,
    ) -> None:
        """Validate the first-paid website signal against the captured provider row."""
        if provider.get("status") != "captured":
            raise ValueError("Payment capture is still pending")
        if provider.get("order_id") != razorpay_order_id or provider.get("currency") != (getattr(order, "currency", None) or "INR"):
            raise ValueError("Captured payment does not match this checkout")
        if Decimal(str(provider.get("amount", 0))) != amount * 100:
            raise ValueError("Captured payment amount is inconsistent")
        expected = order.amount if payment_type == PaymentType.FULL else order.advance_amount
        if payment_type in (PaymentType.ADVANCE, PaymentType.FULL) and amount != expected:
            raise ValueError("Captured amount does not match the checkout amount")

    async def generate_payment_link(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        description: str = "CarbonCraft Metal Card Payment",
        expire_minutes: int = 60,
    ) -> Dict[str, Any]:
        """
        Generate a Razorpay payment link for sharing via WhatsApp.

        SECURITY: Validates amount against order to prevent wrong-amount links.
        """
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # SECURITY: Validate amount against order
        self._validate_amount_against_order(amount, order, PaymentType.ADVANCE, "generate_payment_link")

        amount_paise = int(amount * 100)
        expire_by = int(
            (datetime.utcnow() + timedelta(minutes=expire_minutes)).timestamp()
        )

        payment_link = self.razorpay_client.payment_link.create(
            {
                "amount": amount_paise,
                "currency": getattr(order, "currency", None) or "INR",
                "accept_partial": False,
                "description": description,
                "customer": {
                    "name": order.shipping_name or "Customer",
                    "contact": order.shipping_phone or "",
                },
                "notify": {"sms": True, "email": False},
                "reminder_enable": True,
                "notes": {"order_id": str(order_id), "order_number": order.order_number},
                "expire_by": expire_by,
                "reference_id": order.order_number,
            }
        )

        logger.info(
            "Payment link generated",
            payment_link_id=payment_link["id"],
            order_id=str(order_id),
            amount=float(amount),
        )

        return {
            "payment_link": payment_link["short_url"],
            "payment_link_id": payment_link["id"],
            "amount": amount,
            "expires_at": datetime.fromtimestamp(expire_by),
            "order_number": order.order_number,
            "whatsapp_message": self._format_whatsapp_payment_message(
                payment_link["short_url"], amount, order.order_number
            ),
        }

    def _format_whatsapp_payment_message(
        self, payment_link: str, amount: Decimal, order_number: str
    ) -> str:
        """Format a WhatsApp-friendly payment message."""
        return f"""🎴 *CarbonCraft Payment Link*

Order: *{order_number}*
Amount: *₹{amount:,.0f}*

Pay securely here:
{payment_link}

✅ UPI, Cards, Net Banking accepted
⏰ Link expires in 1 hour

Thank you for choosing CarbonCraft! 🙏"""

    async def record_payment_link_paid(
        self,
        *,
        payment_link_id: Optional[str],
        razorpay_payment_id: str,
        order_number: Optional[str] = None,
    ) -> Optional[Payment]:
        """
        Reconcile a Razorpay payment-link payment (balance) into our records.

        Called by the Razorpay webhook on payment_link.paid / payment.captured.
        Idempotent: a repeated webhook for the same razorpay_payment_id is a no-op
        (returns the already-recorded Payment). Returns None if it can't be matched
        to one of our orders (e.g. an unrelated payment).

        SECURITY: the recorded amount comes from Razorpay (via _verify_razorpay_amount),
        never from the webhook body.
        """
        # Idempotency — already recorded this exact Razorpay payment?
        existing = await self._check_duplicate_payment(razorpay_payment_id)
        if existing:
            logger.info(
                "payment_link payment already recorded (idempotent no-op)",
                razorpay_payment_id=razorpay_payment_id,
            )
            return existing

        # Match the pending BALANCE row by link id, else fall back to order number.
        payment: Optional[Payment] = None
        if payment_link_id:
            payment = (
                await self.db.execute(
                    select(Payment)
                    .where(Payment.payment_link_id == payment_link_id)
                    .order_by(Payment.created_at.desc())
                )
            ).scalars().first()

        order = None
        if payment:
            order = await self._get_order(payment.order_id)
        elif order_number:
            order = (
                await self.db.execute(
                    select(Order).where(Order.order_number == order_number)
                )
            ).scalar_one_or_none()

        if not order:
            logger.warning(
                "payment_link.paid: could not match an order",
                payment_link_id=payment_link_id,
                order_number=order_number,
                razorpay_payment_id=razorpay_payment_id,
            )
            return None

        if (payment and (payment.gateway_response or {}).get("pilot")) or str(order.order_number).startswith("CCP-"):
            raise ValueError("Founder pilot payments require dedicated receipt reconciliation")

        # Verify the real captured amount with Razorpay (server-side truth).
        verified_amount, payment_method, rz_response = self._verify_razorpay_amount(
            razorpay_payment_id, order
        )

        if rz_response.get("status") != "captured":
            raise ValueError("Balance payment capture is pending")
        if (getattr(order, "currency", None) or "INR") == "AED":
            provider_order = self.razorpay_client.order.fetch(rz_response.get("order_id"))
            notes = provider_order.get("notes") or {}
            if notes.get("order_number") != order.order_number or provider_order.get("currency") != "AED":
                raise ValueError("Balance payment does not belong to this order")
            balance_due = order.amount - (order.advance_paid or Decimal("0")) - (order.balance_paid or Decimal("0"))
            if not Decimal("0") < verified_amount <= balance_due:
                raise ValueError("Balance amount exceeds outstanding balance")

        if payment is None:
            # Link created outside the normal flow — create the row now.
            payment = Payment(
                order_id=order.id,
                brand_id=order.brand_id,
                payment_type=PaymentType.BALANCE,
                payment_link_id=payment_link_id,
                amount=verified_amount,
            )
            self.db.add(payment)

        payment.currency = getattr(order, "currency", None) or "INR"
        payment.amount = verified_amount
        payment.verified_amount = verified_amount
        payment.razorpay_payment_id = razorpay_payment_id
        payment.status = TransactionStatus.SUCCESS
        payment.method = payment_method
        payment.verified_at = datetime.utcnow()
        payment.gateway_response = rz_response

        # Update order balance + status (unlocks dispatch when fully paid).
        order.balance_paid = (order.balance_paid or Decimal("0")) + verified_amount
        total_paid = (order.advance_paid or Decimal("0")) + (order.balance_paid or Decimal("0"))
        if total_paid >= order.amount:
            order.payment_status = PaymentStatus.FULLY_PAID
        order.razorpay_payment_id = razorpay_payment_id

        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "Balance payment reconciled via payment link",
            order_number=order.order_number,
            amount=float(verified_amount),
            payment_status=order.payment_status.value,
            razorpay_payment_id=razorpay_payment_id,
        )

        try:
            await score_order_event(
                db=self.db,
                customer_id=order.customer_id,
                event_type="payment_received",
                order_value=verified_amount,
            )
        except Exception as e:
            logger.warning("Lead scoring failed for link payment", error=str(e))

        return payment

    async def list_all_payments(
        self,
        search: Optional[str] = None,
        status: Optional[str] = None,
        page: int = 1,
        per_page: int = 50,
    ) -> List[Payment]:
        """List all payments with filters."""
        from sqlalchemy.orm import selectinload

        query = select(Payment).options(selectinload(Payment.order))

        filters = []

        if status:
            status_map = {
                "completed": TransactionStatus.SUCCESS,
                "success": TransactionStatus.SUCCESS,
                "pending": TransactionStatus.PENDING,
                "failed": TransactionStatus.FAILED,
                "refunded": TransactionStatus.REFUNDED,
            }
            if status.lower() in status_map:
                filters.append(Payment.status == status_map[status.lower()])

        if search:
            # Join with Order to search by order number
            query = query.join(Order)
            filters.append(Order.order_number.ilike(f"%{search}%"))

        if filters:
            query = query.where(and_(*filters))

        query = query.order_by(Payment.created_at.desc())
        query = query.offset((page - 1) * per_page).limit(per_page)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_order_payments(self, order_id: uuid.UUID) -> List[Payment]:
        """Get all payments for an order."""
        result = await self.db.execute(
            select(Payment)
            .where(Payment.order_id == order_id)
            .order_by(Payment.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_payment(self, payment_id: uuid.UUID) -> Optional[Payment]:
        """Get payment by ID."""
        result = await self.db.execute(
            select(Payment).where(Payment.id == payment_id)
        )
        return result.scalar_one_or_none()

    async def record_cod_payment(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        notes: Optional[str] = None,
    ) -> Payment:
        """
        Record a COD (Cash on Delivery) payment.

        SECURITY: Validates amount against order total.
        """
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # SECURITY: Validate amount matches order
        self._validate_amount_against_order(amount, order, PaymentType.FULL, "cod_payment")

        # Flag if amount doesn't match order total
        if amount != order.amount:
            logger.warning(
                "COD_AMOUNT_MISMATCH: COD amount differs from order total",
                cod_amount=float(amount),
                order_amount=float(order.amount),
                order_number=order.order_number,
            )
            order.flagged_for_review = True
            order.flag_reason = (
                f"COD amount ₹{amount} differs from order total ₹{order.amount}"
            )

        payment = Payment(
            order_id=order_id,
            amount=amount,
            payment_type=PaymentType.FULL,
            status=TransactionStatus.SUCCESS,
            method=PaymentMethod.COD,
            notes=notes or "Cash on Delivery",
            verified_at=datetime.utcnow(),
        )

        self.db.add(payment)

        order.payment_status = PaymentStatus.FULLY_PAID
        order.advance_paid = amount
        order.balance_paid = Decimal("0")

        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "COD payment recorded",
            payment_id=str(payment.id),
            order_id=str(order_id),
            amount=float(amount),
        )

        return payment

    async def record_bank_transfer(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        payment_type: PaymentType,
        bank_reference: str,
        upi_id: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> Payment:
        """
        Record a manual bank transfer payment.

        SECURITY: Validates amount against order. Flags mismatches for review.
        Bank references cannot be verified automatically, so flagging is used.
        """
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # SECURITY: Validate amount against order
        self._validate_amount_against_order(amount, order, payment_type, "bank_transfer")

        # Check for duplicate bank reference
        if bank_reference:
            existing = await self.db.execute(
                select(Payment).where(
                    and_(
                        Payment.bank_reference == bank_reference,
                        Payment.status == TransactionStatus.SUCCESS,
                    )
                )
            )
            if existing.scalar_one_or_none():
                raise ValueError(
                    f"Bank reference '{bank_reference}' already recorded"
                )

        payment = Payment(
            order_id=order_id,
            brand_id=order.brand_id,
            amount=amount,
            payment_type=payment_type,
            status=TransactionStatus.SUCCESS,
            method=PaymentMethod.BANK_TRANSFER,
            bank_reference=bank_reference,
            upi_id=upi_id,
            notes=notes or f"Bank transfer: {bank_reference}",
            verified_at=datetime.utcnow(),
        )

        self.db.add(payment)

        # Update order payment status
        if payment_type == PaymentType.FULL:
            order.payment_status = PaymentStatus.FULLY_PAID
            order.advance_paid = amount
        elif payment_type == PaymentType.ADVANCE:
            order.payment_status = PaymentStatus.ADVANCE_PAID
            order.advance_paid = amount
        elif payment_type == PaymentType.BALANCE:
            total_paid = await self._get_total_paid(order_id) + amount
            if total_paid >= order.amount:
                order.payment_status = PaymentStatus.FULLY_PAID
            order.balance_paid += amount

        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "Bank transfer recorded",
            payment_id=str(payment.id),
            order_id=str(order_id),
            amount=float(amount),
            bank_reference=bank_reference,
        )

        return payment

    async def record_pending_advance(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        method: PaymentMethod = PaymentMethod.UPI,
        upi_id: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> Payment:
        """
        Record a manual UPI/QR advance the customer paid OUTSIDE Razorpay, held
        UNVERIFIED until a supervisor reviews the payment proof.

        Creates a PENDING advance Payment ledger row WITHOUT marking the order as
        paid (advance_paid/payment_status untouched) — so unverified money never
        counts as revenue and the order stays in the verification queue until an
        admin calls verify_payment(). The amount is the agent-entered advance
        (default ₹1,000); a wildly-too-large amount is flagged, not rejected,
        since the negotiated total is the agent's to set.
        """
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        if amount <= 0:
            raise ValueError(f"Advance amount must be positive, got ₹{amount}")
        if amount > order.amount + self.PICKUP_FEE:
            order.flagged_for_review = True
            order.flag_reason = (
                f"Advance ₹{amount} exceeds order total ₹{order.amount}"
            )

        payment = Payment(
            order_id=order_id,
            brand_id=order.brand_id,
            amount=amount,
            payment_type=PaymentType.ADVANCE,
            status=TransactionStatus.PENDING,  # awaiting supervisor verification
            method=method,
            upi_id=upi_id,
            notes=notes or "QR/UPI advance — awaiting verification",
        )
        self.db.add(payment)
        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "Pending advance recorded (unverified)",
            payment_id=str(payment.id),
            order_id=str(order_id),
            amount=float(amount),
        )
        return payment

    async def verify_payment(
        self,
        payment_id: uuid.UUID,
        admin_id: uuid.UUID,
        proof_attachment_id: Optional[uuid.UUID] = None,
    ) -> Payment:
        """
        Supervisor verifies a PENDING manual payment after checking the proof
        screenshot. Flips the Payment to SUCCESS, marks the order paid, records
        who verified, and moves the order out of the PENDING verification queue
        into the live pipeline. Idempotent (re-verifying is a no-op).
        """
        initial = await self.get_payment(payment_id)
        if not initial:
            raise ValueError(f"Payment {payment_id} not found")
        # Serialize verification and refunds; duplicate approvals cannot credit twice.
        order = await self.db.scalar(select(Order).where(Order.id == initial.order_id)
            .with_for_update().execution_options(populate_existing=True))
        payment = await self.db.scalar(select(Payment).where(Payment.id == payment_id)
            .with_for_update().execution_options(populate_existing=True))
        if not order:
            raise ValueError(f"Order {payment.order_id} not found")

        # Already verified — no-op (idempotent under double-clicks/retries).
        if payment.status == TransactionStatus.SUCCESS and payment.verified_at is not None:
            return payment

        if payment.status != TransactionStatus.PENDING or payment.payment_type == PaymentType.REFUND:
            raise ValueError("Only a pending received payment can be verified")
        payment.status = TransactionStatus.SUCCESS
        payment.verified_at = datetime.utcnow()
        payment.verified_amount = payment.amount
        payment.gateway_response = {**(payment.gateway_response or {}),
            'verification_source': 'supervisor_bank_receipt', 'verified_by': str(admin_id)}

        if payment.payment_type == PaymentType.FULL:
            order.payment_status = PaymentStatus.FULLY_PAID
            order.advance_paid = payment.amount
        elif payment.payment_type == PaymentType.BALANCE:
            order.balance_paid = (order.balance_paid or Decimal("0")) + payment.amount
            total_paid = (order.advance_paid or Decimal("0")) + (
                order.balance_paid or Decimal("0")
            )
            if total_paid >= order.amount:
                order.payment_status = PaymentStatus.FULLY_PAID
        else:  # ADVANCE
            order.advance_paid = payment.amount
            if order.payment_status != PaymentStatus.COD:
                order.payment_status = PaymentStatus.ADVANCE_PAID

        order.verified_by_agent_id = admin_id
        order.awaiting_payment_verification = False

        # Promote the shell out of the verification queue. CONFIRMED if the
        # customer already submitted their details, else ADVANCE_RECEIVED.
        if order.status == OrderStatus.PENDING:
            if order.card_details_submitted_at is not None:
                order.status = OrderStatus.CONFIRMED
                if not order.confirmed_at:
                    order.confirmed_at = datetime.utcnow()
            else:
                order.status = OrderStatus.ADVANCE_RECEIVED

        from app.services.order_payment_continuation import schedule
        await schedule(self.db, order, payment, admin_id, proof_attachment_id=proof_attachment_id)
        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "Manual payment verified by supervisor",
            payment_id=str(payment.id),
            order_id=str(order.id),
            verified_by=str(admin_id),
            payment_status=order.payment_status.value,
        )
        return payment

    async def process_refund(
        self,
        payment_id: uuid.UUID,
        amount: Optional[Decimal] = None,
        reason: str = "Customer request",
    ) -> Payment:
        """Process a refund for a payment."""
        payment = await self.get_payment(payment_id)
        if not payment:
            raise ValueError(f"Payment {payment_id} not found")

        if not payment.razorpay_payment_id:
            raise ValueError("Cannot refund non-Razorpay payment via API")

        refund_amount = amount or payment.amount
        refund_amount_paise = int(refund_amount * 100)

        # Create refund on Razorpay
        refund = self.razorpay_client.payment.refund(
            payment.razorpay_payment_id, {"amount": refund_amount_paise, "notes": {"reason": reason}}
        )

        # Create refund record
        refund_payment = Payment(
            order_id=payment.order_id,
            currency=payment.currency,
            amount=-refund_amount,  # Negative amount for refund
            payment_type=PaymentType.REFUND,
            razorpay_payment_id=refund["id"],
            status=TransactionStatus.SUCCESS,
            method=payment.method,
            notes=reason,
            verified_at=datetime.utcnow(),
            refunded_at=datetime.utcnow(),
        )

        self.db.add(refund_payment)

        # Update original payment
        payment.refunded_at = datetime.utcnow()

        # Update order status
        order = await self._get_order(payment.order_id)
        if order:
            order.payment_status = PaymentStatus.REFUNDED

        await self.db.commit()
        await self.db.refresh(refund_payment)

        logger.info(
            "Refund processed",
            refund_payment_id=str(refund_payment.id),
            original_payment_id=str(payment_id),
            amount=float(refund_amount),
            reason=reason,
        )

        return refund_payment

    async def _get_order(self, order_id: uuid.UUID) -> Optional[Order]:
        """Get order by ID."""
        result = await self.db.execute(select(Order).where(Order.id == order_id))
        return result.scalar_one_or_none()

    async def _get_total_paid(self, order_id: uuid.UUID) -> Decimal:
        """Get total amount paid for an order."""
        result = await self.db.execute(
            select(Payment).where(
                and_(
                    Payment.order_id == order_id,
                    Payment.status == TransactionStatus.SUCCESS,
                    Payment.payment_type != PaymentType.REFUND,
                )
            )
        )
        payments = result.scalars().all()
        return sum((p.amount for p in payments), Decimal("0"))

    async def get_payment_stats(self) -> Dict[str, Any]:
        """Get payment statistics for dashboard."""
        from sqlalchemy import func as sql_func
        from datetime import date

        today = date.today()
        today_start = datetime.combine(today, datetime.min.time())
        today_end = datetime.combine(today, datetime.max.time())

        # Total revenue from successful payments (excluding refunds)
        total_result = await self.db.execute(
            select(sql_func.coalesce(sql_func.sum(Payment.amount), Decimal("0"))).where(
                and_(
                    Payment.status == TransactionStatus.SUCCESS,
                    Payment.payment_type != PaymentType.REFUND,
                )
            )
        )
        total_revenue = total_result.scalar() or Decimal("0")

        # Today's revenue from successful payments
        today_result = await self.db.execute(
            select(sql_func.coalesce(sql_func.sum(Payment.amount), Decimal("0"))).where(
                and_(
                    Payment.status == TransactionStatus.SUCCESS,
                    Payment.payment_type != PaymentType.REFUND,
                    Payment.created_at >= today_start,
                    Payment.created_at <= today_end,
                )
            )
        )
        today_revenue = today_result.scalar() or Decimal("0")

        # Pending balance - sum of (order.amount - total paid) for orders not fully paid
        # This requires joining with orders
        pending_result = await self.db.execute(
            select(
                sql_func.coalesce(
                    sql_func.sum(Order.amount - Order.advance_paid - Order.balance_paid),
                    Decimal("0"),
                )
            ).where(
                and_(
                    Order.payment_status.in_(
                        [PaymentStatus.PENDING, PaymentStatus.ADVANCE_PAID, PaymentStatus.COD]
                    ),
                    Order.status != OrderStatus.CANCELLED,
                )
            )
        )
        pending_amount = pending_result.scalar() or Decimal("0")

        # Total refunds
        refund_result = await self.db.execute(
            select(sql_func.coalesce(sql_func.sum(sql_func.abs(Payment.amount)), Decimal("0"))).where(
                Payment.payment_type == PaymentType.REFUND
            )
        )
        total_refunded = refund_result.scalar() or Decimal("0")

        # Success rate - successful payments / total payment attempts
        total_payments_result = await self.db.execute(
            select(sql_func.count(Payment.id)).where(
                Payment.payment_type != PaymentType.REFUND
            )
        )
        total_payments = total_payments_result.scalar() or 0

        success_payments_result = await self.db.execute(
            select(sql_func.count(Payment.id)).where(
                and_(
                    Payment.status == TransactionStatus.SUCCESS,
                    Payment.payment_type != PaymentType.REFUND,
                )
            )
        )
        success_payments = success_payments_result.scalar() or 0

        success_rate = (
            (success_payments / total_payments * 100) if total_payments > 0 else 100.0
        )

        return {
            "total_revenue": float(total_revenue),
            "today_revenue": float(today_revenue),
            "pending_amount": float(pending_amount),
            "total_refunded": float(total_refunded),
            "success_rate": round(success_rate, 1),
            "total_payments": total_payments,
            "success_payments": success_payments,
        }
