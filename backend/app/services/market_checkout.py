"""Pure, server-owned market validation. Never derive a quote from client prices."""
from decimal import Decimal, InvalidOperation

EMIRATES = {"abu dhabi", "dubai", "sharjah", "ajman", "umm al quwain", "ras al khaimah", "fujairah"}

def validate_uae_address(cart):
    if cart.get("shippingCountry") != "AE":
        raise ValueError("UAE orders require a UAE delivery address")
    if str(cart.get("shippingState") or "").strip().lower() not in EMIRATES:
        raise ValueError("Choose a UAE emirate")
    if len(str(cart.get("shippingAddress") or "").strip()) < 4 or not str(cart.get("shippingCity") or "").strip():
        raise ValueError("Delivery address and city are required")

def validate_market_cart(cart, price):
    market = cart.get("market", "IN")
    if market == "IN":
        if cart.get("currency", "INR") != "INR" or cart.get("shippingCountry", "IN") != "IN":
            raise ValueError("Indian checkout requires INR and India delivery")
        return
    if market != "AE" or cart.get("currency") != "AED":
        raise ValueError("Unsupported market or currency")
    price = Decimal(str(price))
    if not price.is_finite() or price <= 0 or price != price.quantize(Decimal("0.01")):
        raise ValueError("UAE offer is not configured")
    if cart.get("tier") != "classic" or cart.get("service") != "diy" or cart.get("paymentOption") != "advance":
        raise ValueError("UAE checkout supports Classic self-transfer with an AED 49 advance only")
    if cart.get("method") not in (None,"self") or cart.get("needsPickup") or cart.get("kind") == "custom" or cart.get("customImageRefs"):
        raise ValueError("Pickup and custom artwork are unavailable in UAE checkout")
    details = cart.get("paymentDetails") or {}
    try:
        amounts = [Decimal(str(details.get(key))) for key in ("price", "total")]
        amounts.append(Decimal(str((cart.get("product") or {}).get("price"))))
        discount = Decimal(str(details.get("discount") or 0))
    except (InvalidOperation, TypeError):
        raise ValueError("Invalid UAE quote")
    if any(value != price for value in amounts) or discount != 0 or Decimal(str(details.get("payNow", 0))) != Decimal("49"):
        raise ValueError("Amount does not match the UAE offer")
    # Pay first, collect delivery and engraving details after verified capture.
    # Destination stays server-bound even while its street address is pending.
    if cart.get("shippingCountry") != "AE":
        raise ValueError("UAE checkout requires UAE delivery")
