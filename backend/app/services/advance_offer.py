"""Signed website experiment quotes. Never changes legacy/agent/COD prices."""
import base64
import hashlib
import hmac
import json
import time
from decimal import Decimal
from uuid import UUID

EXPERIMENT = "CC-ADVANCE-20261008"
MAX_AGE = 60 * 24 * 60 * 60

def verify_offer(value, secret, check_age=True, now=None):
    if value is None:
        return None
    token = value.get("token") if isinstance(value, dict) else None
    try:
        if not secret or not isinstance(token, str) or len(token) > 600:
            raise ValueError("invalid quote")
        payload, signature = token.split(".")
        expected = hmac.new(secret.encode(), ("carboncraft-advance-offer-v1:" + payload).encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("invalid signature")
        claim = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        UUID(claim["visitor_id"])
        if claim["experiment"] != EXPERIMENT or claim["variant"] not in {"control_1000", "treatment_500"}:
            raise ValueError("invalid assignment")
        stamp = claim["issued_at"]
        clock = time.time() if now is None else now
        if isinstance(stamp, bool) or not isinstance(stamp, int) or (check_age and (stamp > clock + 300 or clock - stamp > MAX_AGE)):
            raise ValueError("invalid quote time")
        # Returned labels are derived from the signature, never the supplied metadata.
        return {"experiment": EXPERIMENT, "visitor_id": claim["visitor_id"], "variant": claim["variant"]}
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("The booking quote could not be verified. Please refresh before paying.") from exc

def resolve_deposit(cart, brand_slug, secret, check_age=True):
    default = Decimal("2000") if cart.get("tier") == "tapnpay" else Decimal("1000")
    raw = cart.get("advance_offer")
    if raw is None:
        return default
    if brand_slug != "carboncraft" or cart.get("market", "IN") != "IN" or cart.get("currency", "INR") != "INR":
        raise ValueError("This booking quote is for CarbonCraft India only.")
    claim = verify_offer(raw, secret, check_age)
    if cart.get("tier") != "classic" or cart.get("kind") != "catalog" or cart.get("paymentOption") != "advance":
        return default
    if cart.get("service") not in {"diy", "full-service"} or cart.get("method") != ("self" if cart["service"] == "diy" else "full"):
        raise ValueError("The booking quote does not match this service.")
    price = Decimal("2999") if cart["service"] == "diy" else Decimal("3499")
    details = cart.get("paymentDetails") or {}
    product = cart.get("product") or {}
    pickup = Decimal("400") if cart.get("needsPickup") else Decimal("0")
    if pickup and cart["service"] != "full-service":
        raise ValueError("Pickup is available with full service only.")
    if product.get("id") in {None, "custom"} or Decimal(str(product.get("price", 0))) != price or Decimal(str(details.get("price", 0))) != price or Decimal(str(details.get("total", 0))) != price + pickup or Decimal(str(details.get("discount", 0))) != 0:
        raise ValueError("The booking quote does not match the catalogue price.")
    deposit = Decimal("500") if claim["variant"] == "treatment_500" else Decimal("1000")
    if Decimal(str(details.get("payNow", 0))) != deposit + pickup:
        raise ValueError("The payment amount does not match the booking quote.")
    return deposit
