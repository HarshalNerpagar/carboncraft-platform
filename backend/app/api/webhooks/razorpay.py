"""
CarbonCraft AI System - Razorpay Webhook

Auto-reconciles Razorpay **payment-link** payments (used to collect an order's
remaining balance before dispatch) into our records. On `payment_link.paid` /
`payment.captured`, we verify the payment server-side and mark the order paid,
which unlocks dispatch. Signature is verified fail-closed.

Configure in Razorpay Dashboard → Webhooks:
  URL    : https://<api domain>/api/v1/webhooks/razorpay
  Secret : RAZORPAY_WEBHOOK_SECRET (must match settings.razorpay_webhook_secret)
  Events : payment_link.paid, payment.captured
"""

import hashlib
import hmac
import json

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.services.payment_service import PaymentService
from app.utils.phone import normalize_phone_for_db

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/razorpay", tags=["Razorpay Webhook"])

# Events we act on (anything else is acknowledged and ignored).
HANDLED_EVENTS = ("payment_link.paid", "payment.captured")


def _verify_signature(raw_body: bytes, signature: str) -> bool:
    """Verify the Razorpay webhook signature (HMAC-SHA256 of the raw body)."""
    secret = settings.razorpay_webhook_secret
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


async def _capture_website_order(
    db: AsyncSession, razorpay_payment_id: str, razorpay_order_id: str
) -> bool:
    """
    Server-side capture for a website checkout whose browser success-callback never
    fired (e.g. UPI: the customer paid in their UPI app and didn't return to the
    tab). Creates the order from the Razorpay payment so it's never silently lost.

    Returns True if this was a website order (created here OR already present), so
    the caller skips payment-link reconciliation. Returns False for non-website
    payments (agent razorpay.me links / legacy orders) — those are left untouched.

    Idempotent through existing unique source-order/payment IDs and locks.
    New checkouts recover their frozen cart from the durable intent; only legacy
    checkouts use the Redis stash/lock. Missing legacy carts become flagged
    placeholders rather than fabricated commercial selections.
    """
    if not razorpay_order_id:
        return False

    import razorpay as razorpay_sdk
    import redis.asyncio as aioredis
    from decimal import Decimal
    from datetime import date, timedelta
    from sqlalchemy import select

    from app.models.order import Order, CardType, ServiceType
    from app.models.brand import Brand
    from app.models.payment import PaymentType
    from app.schemas.order import OrderCreate
    from app.services.order_service import OrderService
    from app.services.payment_service import PaymentService
    from app.api.website.orders import (
        WebsiteOrderCreate,
        schedule_card_details_request,
        _attach_product_image,
        _build_website_order_create,
        _link_custom_uploads,
        _send_order_confirmation_notification,
    )

    # 1. Idempotency (pre-lock): did the browser path already create this order?
    #    .first() (not scalar_one_or_none) so any pre-cleanup legacy duplicate can't
    #    raise MultipleResultsFound here.
    existing = (
        await db.execute(select(Order).where(Order.razorpay_order_id == razorpay_order_id).limit(1))
    ).scalars().first()
    if existing:
        from app.services import journey_checkout
        intent = await journey_checkout.by_provider(db, razorpay_order_id, existing.brand_id)
        await journey_checkout.link_order(db, intent, existing)
        return await _reconcile_existing_website_order(
            db, existing, razorpay_payment_id, razorpay_order_id
        )

    if not (settings.razorpay_key_id and settings.razorpay_key_secret):
        return False
    client = razorpay_sdk.Client(
        auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
    )

    # 2. Read our order notes (brand + kind) to attribute + gate to website orders.
    try:
        rzp_order = client.order.fetch(razorpay_order_id)
    except Exception as e:
        logger.warning(
            "Razorpay webhook: could not fetch order", razorpay_order_id=razorpay_order_id, error=str(e)
        )
        # An unavailable provider response cannot establish that this is a
        # non-website payment. Return 503 through ingress so the signed event retries.
        raise RuntimeError("Provider order lookup unavailable") from e
    notes = rzp_order.get("notes") or {}
    if notes.get("kind") != "website_order":
        return False  # agent link / non-website payment — not ours to auto-create
    brand = (
        await db.execute(select(Brand).where(Brand.slug == notes.get("brand")))
    ).scalar_one_or_none()
    if brand is None:
        logger.warning(
            "Razorpay webhook: website order with unknown brand",
            razorpay_order_id=razorpay_order_id, brand=notes.get("brand"),
        )
        return False

    from app.services import journey_checkout
    intent = await journey_checkout.recover(db, brand.id, rzp_order)

    # Durable intents use database order/payment uniqueness and row locks. Redis
    # remains only a legacy fallback; its outage must not lose new paid checkouts.
    r = aioredis.from_url(settings.redis_url)
    try:
        if intent is None and not await r.set(f"cc:rzp:capture:{razorpay_order_id}", "1", nx=True, ex=120):
            if brand.slug == "carboncraft":
                raise ValueError("Website payment reconciliation is already in progress")
            return True  # another worker/path is creating it right now
        # Re-check under the lock.
        existing = (
            await db.execute(select(Order).where(Order.razorpay_order_id == razorpay_order_id).limit(1))
        ).scalars().first()
        if existing:
            await journey_checkout.link_order(db, intent, existing)
            return await _reconcile_existing_website_order(
                db, existing, razorpay_payment_id, razorpay_order_id
            )

        # 4. Payer context from the payment (contact/email/amount).
        try:
            pay = client.payment.fetch(razorpay_payment_id)
        except Exception:
            pay = {}
        paise = pay.get("amount") or rzp_order.get("amount") or 0
        amount = Decimal(str(paise)) / Decimal("100")
        if brand.slug == "carboncraft" and (
            pay.get("status") != "captured" or pay.get("order_id") != razorpay_order_id
            or pay.get("currency") != (rzp_order.get("currency") or "INR")
            or pay.get("currency") not in ("INR", "AED")
        ):
            raise ValueError("Website capture is not yet verified")
        contact = pay.get("contact") or ""
        # Preserve an explicit international prefix from the payment provider.
        customer_phone = normalize_phone_for_db(contact) if contact else None
        email = pay.get("email") or None
        if email in ("", "void@razorpay.com"):
            email = None

        # 5. Read the cart we stashed at checkout (Phase 2). If present, build a COMPLETE
        #    order (real product/price/customer); otherwise fall back to a minimal,
        #    FLAGGED "details pending" placeholder (Phase 1 — old checkout or expired stash).
        svc = OrderService(db)
        stash = None
        try:
            raw = json.dumps({"brand": brand.slug, "order": intent.cart}) if intent else await r.get(f"cc:rzp:pending:{razorpay_order_id}")
            if raw:
                stash = json.loads(raw)
        except Exception as e:
            logger.warning("Razorpay webhook: stash read failed", razorpay_order_id=razorpay_order_id, error=str(e))

        if pay.get("currency") == "AED" and not (stash and isinstance(stash.get("order"), dict)):
            raise ValueError("AED checkout requires its original cart for reconciliation")
        order = None
        # Try the COMPLETE path from the stashed cart, via the SAME builder the browser
        # uses. Any parse/build error here must NOT lose the payment — fall through to the
        # minimal placeholder below. enrich_if_exists=True: if the website finalized in a
        # race, converge onto that real order.
        if stash and isinstance(stash.get("order"), dict):
            try:
                wdata = WebsiteOrderCreate(**stash["order"])
                wdata.razorpayOrderId = razorpay_order_id
                wdata.razorpayPaymentId = razorpay_payment_id
                wdata.razorpaySignature = None
                notify_name = wdata.customerName or "Customer"
                notify_phone = wdata.whatsappNumber or customer_phone
                notify_email = wdata.email or email
                notify_product = wdata.product.name
                order = await svc.create_order(
                    _build_website_order_create(wdata, brand, notify_name, notify_phone, notify_email),
                    enrich_if_exists=True,
                )
                # Custom orders: attach pre-uploaded design files (best-effort).
                try:
                    await _link_custom_uploads(db, order, wdata.customImageRefs)
                except Exception as le:
                    logger.warning(
                        "Razorpay webhook: custom upload linking failed",
                        razorpay_order_id=razorpay_order_id, error=str(le),
                    )
                # Catalog orders: attach the selected design's image (best-effort, never raises).
                await _attach_product_image(db, order, wdata.productImage)
            except Exception as e:
                logger.warning(
                    "Razorpay webhook: stash rebuild failed — using placeholder",
                    razorpay_order_id=razorpay_order_id, error=str(e),
                )
                order = None

        # Fall back to a minimal, FLAGGED placeholder (no usable stash). enrich_if_exists
        # =False so a race never downgrades a real order the website already finalized.
        if order is None and pay.get("currency") == "AED":
            raise ValueError("AED checkout cart could not be rebuilt; retry reconciliation")
        if order is None:
            notify_name, notify_phone, notify_email = "there", customer_phone, email
            notify_product = "your metal card"
            order = await svc.create_order(
                OrderCreate(
                    customer_phone=customer_phone, customer_email=email, brand_id=brand.id,
                    card_type=CardType.CUSTOM_DESIGN, card_design="Website order — details pending",
                    service_type=ServiceType.DIY, subtotal=amount,
                    payment_option="advance", advance_payment=amount, source="website",
                    razorpay_order_id=razorpay_order_id,
                ),
                enrich_if_exists=False,
            )
            if getattr(order, "_was_created", True):
                order.flagged_for_review = True
                order.flag_reason = (
                    "Auto-captured via Razorpay webhook (browser did not finalize) — "
                    "confirm product, full price, and advance vs full payment."
                )
                await db.commit()

        await journey_checkout.link_order(db, intent, order)
        if not getattr(order, "_was_created", True):
            # The website path already finalized this payment into a real order — it was
            # converged/enriched above; don't re-notify (it sends its own confirmation).
            logger.info(
                "Razorpay webhook: order already finalized by website — skipping",
                razorpay_order_id=razorpay_order_id, order_number=order.order_number,
            )
            return await _reconcile_existing_website_order(
                db, order, razorpay_payment_id, razorpay_order_id
            )
        oid, onum = order.id, order.order_number

        # 6. Record the payment (verified against Razorpay; sets advance_paid + status).
        try:
            verified_payment = await PaymentService(db).record_website_payment(
                order_id=oid, amount=amount, payment_type=PaymentType.ADVANCE,
                razorpay_payment_id=razorpay_payment_id, razorpay_order_id=razorpay_order_id,
                razorpay_signature=None,
                require_captured=brand.slug == "carboncraft",
            )
            amount = verified_payment.amount
        except Exception as e:
            logger.error("Razorpay webhook: payment record failed", order_number=onum, error=str(e))
            if brand.slug == "carboncraft":
                await db.rollback()
                raise

        logger.info(
            "Razorpay webhook: website order AUTO-CAPTURED",
            order_number=onum, brand=brand.slug, amount=str(amount),
            phone=(notify_phone or "")[-4:], complete=bool(stash),
        )

        # 7. Notify the customer (best-effort): order-confirmed + card-details.
        if notify_phone:
            deliv = (date.today() + timedelta(days=7)).strftime("%d %B %Y")
            try:
                await _send_order_confirmation_notification(
                    phone=notify_phone, customer_name=notify_name, order_number=onum,
                    product_name=notify_product, amount=amount, payment_type="advance",
                    estimated_delivery=deliv if (order.market or "IN") == "IN" else None, brand_id=brand.id, brand_name=brand.name,
                    brand_color=brand.color, brand_slug=brand.slug, email=notify_email,
                    send_whatsapp=True, send_email=bool(notify_email),
                    razorpay_order_id=razorpay_order_id,
                    currency=order.currency or "INR",
                )
            except Exception as e:
                logger.warning("Razorpay webhook: order_confirm send failed", order_number=onum, error=str(e))
        await schedule_card_details_request(order, brand_slug=brand.slug)
        return True
    finally:
        await r.aclose()


async def _reconcile_existing_website_order(db, order, payment_id: str, razorpay_order_id: str) -> bool:
    """Repair a provisional CarbonCraft order, rather than treating existence as paid."""
    from datetime import date, timedelta
    from sqlalchemy import select
    from app.models.brand import Brand
    from app.models.order import OrderSource
    from app.models.payment import PaymentType
    from app.services.payment_service import PaymentService
    from app.api.website.orders import (
        _send_order_confirmation_notification, schedule_card_details_request,
    )

    if order.source != OrderSource.WEBSITE:
        return False
    brand = (await db.execute(select(Brand).where(Brand.id == order.brand_id))).scalar_one_or_none()
    if not brand:
        raise ValueError("Website order brand is missing")
    if brand.slug != "carboncraft":
        return True  # Preserve the legacy other-brand callback contract.

    payment = await PaymentService(db).record_website_payment(
        order_id=order.id, amount=order.advance_amount, payment_type=PaymentType.ADVANCE,
        razorpay_payment_id=payment_id, razorpay_order_id=razorpay_order_id,
        razorpay_signature=None, require_captured=True,
    )
    # Confirmation already has a per-Razorpay-order Redis guard. It is reached only
    # after captured payment, including recovery when the browser request failed.
    if order.shipping_phone:
        await _send_order_confirmation_notification(
            phone=order.shipping_phone, customer_name=order.shipping_name or "Customer",
            order_number=order.order_number, product_name=order.card_design or "your metal card",
            amount=payment.amount, payment_type="advance",
            estimated_delivery=(date.today() + timedelta(days=7)).strftime("%d %B %Y") if (order.market or "IN") == "IN" else None,
            brand_id=brand.id, brand_name=brand.name, brand_color=brand.color,
            brand_slug=brand.slug, email=None, send_whatsapp=True, send_email=False,
            razorpay_order_id=razorpay_order_id,
            currency=order.currency or "INR",
        )
    await schedule_card_details_request(order, brand_slug=brand.slug)
    return True


@router.post("")
async def razorpay_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """Handle Razorpay webhook events (fail-closed on signature)."""
    raw_body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")

    if not _verify_signature(raw_body, signature):
        logger.warning("Razorpay webhook signature invalid or secret unset")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature"
        )

    try:
        payload = json.loads(raw_body)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON"
        )

    event = payload.get("event", "")
    entities = payload.get("payload") or {}
    payment_entity = (entities.get("payment") or {}).get("entity") or {}
    link_entity = (entities.get("payment_link") or {}).get("entity") or {}

    razorpay_payment_id = payment_entity.get("id")
    razorpay_order_id = payment_entity.get("order_id")
    payment_link_id = link_entity.get("id") or payment_entity.get("payment_link_id")
    # reference_id is the order number we set when generating the link.
    order_number = link_entity.get("reference_id") or (
        payment_entity.get("notes") or {}
    ).get("order_number")

    logger.info(
        "Razorpay webhook received",
        rzp_event=event,
        razorpay_payment_id=razorpay_payment_id,
        razorpay_order_id=razorpay_order_id,
        payment_link_id=payment_link_id,
        order_number=order_number,
    )

    if event in HANDLED_EVENTS and razorpay_payment_id:
        # Founder deposits have a dedicated ledger; never feed them into the
        # legacy balance reconciler, including mismatched or uncertain receipts.
        from app.services.customer_pilot_hosted_payment import reconcile_hosted_receipt
        pilot_notes = {**(payment_entity.get("notes") or {}), **(link_entity.get("notes") or {})}
        try:
            if await reconcile_hosted_receipt(db, razorpay_payment_id,
                    payment_link_id, link_entity.get("reference_id"), pilot_notes):
                return {"status": "ok"}
        except Exception as e:
            await db.rollback()
            logger.error("Founder payment reconciliation pending", error_type=type(e).__name__)
            raise HTTPException(status_code=503, detail="Payment reconciliation pending") from e
        handled = False
        # Website checkout whose browser success-callback never fired (the UPI
        # silent-leakage case): create the order server-side so a captured payment
        # is never lost. Returns True if this was a website order (handled here).
        if event == "payment.captured":
            try:
                handled = await _capture_website_order(
                    db, razorpay_payment_id, razorpay_order_id
                )
            except Exception as e:
                logger.error(
                    "Razorpay webhook website-capture failed",
                    razorpay_order_id=razorpay_order_id,
                    error=str(e),
                )
                await db.rollback()
                raise HTTPException(status_code=503, detail="Website payment reconciliation pending") from e
        # Otherwise (balance payment-link, etc.) reconcile against an existing order.
        if not handled:
            # Website balance payments (new site's /track "pay balance") tag the
            # Razorpay ORDER notes with kind=website_balance + order_number; the
            # payment entity itself may not carry them, so resolve from the order.
            if not order_number and razorpay_order_id:
                try:
                    import razorpay as razorpay_sdk

                    client = razorpay_sdk.Client(
                        auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
                    )
                    rzp_order_notes = (client.order.fetch(razorpay_order_id).get("notes") or {})
                    if rzp_order_notes.get("kind") == "website_balance":
                        order_number = rzp_order_notes.get("order_number")
                except Exception as e:
                    logger.warning(
                        "Razorpay webhook: order-notes lookup failed",
                        razorpay_order_id=razorpay_order_id, error=str(e),
                    )
            try:
                await PaymentService(db).record_payment_link_paid(
                    payment_link_id=payment_link_id,
                    razorpay_payment_id=razorpay_payment_id,
                    order_number=order_number,
                )
            except Exception as e:
                # Acknowledge (200) so Razorpay doesn't hammer retries; the failure is
                # logged and the balance can be reconciled manually from the dashboard.
                logger.error(
                    "Razorpay webhook reconciliation failed",
                    rzp_event=event,
                    razorpay_payment_id=razorpay_payment_id,
                    error=str(e),
                )

    # Always 200 so Razorpay marks delivery successful for handled + ignored events.
    return {"status": "ok"}
