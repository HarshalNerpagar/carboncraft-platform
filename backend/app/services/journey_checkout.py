"""Durable checkout intent lifecycle. Never creates/verifies payments or sends messages.

Cart is transaction-private recovery data; readers export only context + opaque IDs.
An uncertain provider create is not retried automatically: its signed receipt can
recover the mapping from server-generated provider notes without another charge.
"""
import hashlib
import json
from uuid import UUID, uuid4
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from app.models.journey_checkout import JourneyCheckoutIntent as Intent
from app.schemas.journey import clean_journey

class IntentConflict(ValueError):
    pass

async def prepare(db, brand_id, cart, amount_minor, currency):
    if not isinstance(cart, dict):
        raise ValueError("durable checkout requires a cart")
    if amount_minor <= 0 or currency not in {"INR", "AED"}:
        raise ValueError("invalid checkout amount/currency")
    payload = dict(cart)
    supplied_context = payload.pop("journey_context", None)
    context = clean_journey(supplied_context)
    context_status = "valid" if context else ("invalid" if supplied_context is not None else "absent")
    if context:
        payload["journey_context"] = context
    # Bound the private cart as well; source ingress already validates commercial fields.
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    if len(encoded.encode()) > 100_000:
        raise ValueError("checkout cart too large")
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    key = (context or {}).get("checkout_key") or str(uuid4())
    await db.execute(insert(Intent).values(id=uuid4(), brand_id=brand_id,
        request_key=key, cart_hash=digest, cart=payload, context=context, context_status=context_status,
        session_id=(context or {}).get("session_id"), amount_minor=amount_minor,
        currency=currency, provider="razorpay", state="prepared")
        .on_conflict_do_nothing(index_elements=["brand_id", "request_key"]))
    row = await db.scalar(select(Intent).where(Intent.brand_id == brand_id,
        Intent.request_key == key).with_for_update())
    if row.cart_hash != digest or row.amount_minor != amount_minor or row.currency != currency:
        raise IntentConflict("Checkout attempt changed; start a new attempt")
    if row.provider_order_id:
        await db.commit()
        return row, False
    if row.state != "prepared":
        raise IntentConflict("Checkout creation is pending reconciliation; do not retry payment")
    row.state = "creating"
    await db.commit()  # durable cart precedes the external gateway call
    return row, True

async def bind_provider(db, intent_id, brand_id, provider_order):
    row = await db.scalar(select(Intent).where(Intent.id == intent_id).with_for_update())
    if not row or row.brand_id != brand_id:
        raise IntentConflict("Checkout brand mismatch")
    provider_id = provider_order.get("id")
    notes = provider_order.get("notes") or {}
    if (not isinstance(provider_id, str) or not provider_id.startswith("order_")
        or provider_order.get("amount") != row.amount_minor
        or provider_order.get("currency") != row.currency
        or notes.get("journey_intent_id") != str(row.id)):
        raise IntentConflict("Provider checkout binding mismatch")
    if row.provider_order_id and row.provider_order_id != provider_id:
        raise IntentConflict("Checkout already bound to another provider order")
    row.provider_order_id = provider_id
    row.state = "provider_created" if not row.order_id else "order_linked"
    await db.commit()
    return row

async def recover(db, brand_id, provider_order):
    """Only provider-fetched order objects, never browser supplied notes."""
    provider_id = provider_order.get("id")
    row = await db.scalar(select(Intent).where(Intent.provider_order_id == provider_id)) if provider_id else None
    if row:
        return await bind_provider(db, row.id, brand_id, provider_order)
    raw_id = (provider_order.get("notes") or {}).get("journey_intent_id")
    if not raw_id:
        return None  # legacy checkout continues through its existing recovery path
    try:
        identifier = UUID(raw_id)
    except (ValueError, TypeError):
        raise IntentConflict("Invalid provider checkout reference")
    return await bind_provider(db, identifier, brand_id, provider_order)

async def by_provider(db, provider_order_id, brand_id):
    row = await db.scalar(select(Intent).where(Intent.provider_order_id == provider_order_id))
    if row and row.brand_id != brand_id:
        raise IntentConflict("Checkout brand mismatch")
    return row

async def link_order(db, row, order):
    if row is None:
        return
    # Concurrent browser/webhook finalizers converge on the same source order.
    row = await db.scalar(select(Intent).where(Intent.id == row.id).with_for_update())
    if (row.brand_id != order.brand_id or row.provider_order_id != order.razorpay_order_id
        or row.currency != (order.currency or "INR") or (row.order_id and row.order_id != order.id)):
        raise IntentConflict("Order does not belong to durable checkout")
    row.order_id = order.id
    row.state = "order_linked"
    await db.commit()

def restore_callback_cart(intent, submitted):
    """Freeze the paid commercial selection and source, allow contact completion.

    Callback identifiers still undergo the original signature/provider checks.
    This function does not authorize an order or payment.
    """
    frozen = dict(intent.cart)
    allowed = {"customerName", "whatsappNumber", "email", "shippingAddress",
        "shippingCity", "shippingState", "shippingPincode", "razorpayPaymentId",
        "razorpayOrderId", "razorpaySignature"}
    for key in allowed:
        if submitted.get(key) is not None:
            frozen[key] = submitted[key]
    return frozen
