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
    payment_link_id = link_entity.get("id") or payment_entity.get("payment_link_id")
    # reference_id is the order number we set when generating the link.
    order_number = link_entity.get("reference_id") or (
        payment_entity.get("notes") or {}
    ).get("order_number")

    logger.info(
        "Razorpay webhook received",
        event=event,
        razorpay_payment_id=razorpay_payment_id,
        payment_link_id=payment_link_id,
        order_number=order_number,
    )

    if event in HANDLED_EVENTS and razorpay_payment_id:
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
                event=event,
                razorpay_payment_id=razorpay_payment_id,
                error=str(e),
            )

    # Always 200 so Razorpay marks delivery successful for handled + ignored events.
    return {"status": "ok"}
