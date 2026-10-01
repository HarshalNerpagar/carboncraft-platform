"""Pure, founder-pilot India payment request construction.

Meta's current gateway contract uses physical-goods/beneficiaries and
payment_settings. All commercial values come from the validated quote; recipient,
product compliance and payment configuration must come from trusted gateway state.
This module performs no HTTP, database, configuration or clock reads.

Source (checked 2026-09-29):
https://developers.facebook.com/documentation/business-messaging/whatsapp/payments/payments-in/pg
"""

from datetime import datetime
import re
from typing import Literal, TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, field_validator

if TYPE_CHECKING:
    from .customer_pilot_policy import QuoteBreakdown


class _StrictAddress(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    @field_validator("*", mode="after")
    @classmethod
    def clean_text(cls, value):
        if isinstance(value, str):
            if value != value.strip() or not value or any(ord(c) < 32 for c in value):
                raise ValueError("Address values must be nonblank, trimmed single-line text")
            if re.search(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]", value):
                raise ValueError("Invisible formatting controls are not permitted")
        return value


class ShippingAddress(_StrictAddress):
    """Confirmed delivery beneficiary; do not infer from a billing/payment name."""

    # Meta accepts 200, but the existing Order.shipping_name column permits 100.
    name: str = Field(min_length=1, max_length=100)
    address_line1: str = Field(min_length=1, max_length=100)
    address_line2: str | None = Field(min_length=1, max_length=100)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    country: Literal["India"] = Field(json_schema_extra={"type": "string"})
    postal_code: str = Field(pattern=r"^[1-9][0-9]{5}$")


class ImporterAddress(_StrictAddress):
    """Verified merchant/importer address, distinct from the customer address."""

    address_line1: str = Field(min_length=1, max_length=100)
    address_line2: str | None = Field(default=None, min_length=1, max_length=100)
    city: str = Field(min_length=1, max_length=100)
    zone_code: str = Field(pattern=r"^[A-Z]{2}$")
    postal_code: str = Field(pattern=r"^[1-9][0-9]{5}$")
    country_code: Literal["IN"] = "IN"


class ProductCompliance(_StrictAddress):
    """Operator-verified metadata. Never ask the model to invent these fields."""

    country_of_origin: str = Field(min_length=2, max_length=100)
    importer_name: str = Field(min_length=1, max_length=200)
    importer_address: ImporterAddress


def _money(paise: int) -> dict:
    return {"value": paise, "offset": 100}


def _inr(paise: int) -> str:
    whole, fraction = divmod(paise, 100)
    return f"₹{whole:,}" + (f".{fraction:02d}" if fraction else "")


def build_payment_payload(
    *, quote: "QuoteBreakdown", customer_phone: str, address: ShippingAddress | None,
    payment_configuration: str, reference_id: str, order_number: str,
    expires_at: datetime, now: datetime,
    product_compliance: ProductCompliance | dict | None = None,
    catalog_id: str | None = None, retailer_id: str | None = None,
    fulfilment_hold: bool = True,
    allow_deferred_address: bool = False,
) -> dict:
    """Build one real native payment request for the accepted single-card quote.

    Caller enforces founder/brand/channel scope, address/quote acceptance, window,
    unique reference reservation and durable outbox. This pure builder cannot prove
    uniqueness or permission to send. `total_amount` is the amount payable *now*,
    not the whole order price; the body explicitly carries both plus the balance.
    Expires within 24 hours; pass an aware clock snapshot to avoid hidden time reads.
    Supply either verified non-catalog compliance or a verified catalog/item pair.
    """
    # Delayed import permits the proposal contract to reuse ShippingAddress.
    from .customer_pilot_policy import compute_quote

    if quote != compute_quote(quote.spec):
        raise ValueError("Quote does not match the pricing policy")
    if address is None:
        if not allow_deferred_address or quote.spec.payment_plan not in {'advance', 'cod'}:
            raise ValueError('Confirmed beneficiary required unless explicitly testing or enabling advance-only deferred details')
    else:
        address = ShippingAddress.model_validate(address.model_dump())
    if not isinstance(customer_phone, str) or not re.fullmatch(r"91[6-9][0-9]{9}", customer_phone):
        raise ValueError("A normalized India WhatsApp mobile recipient is required")
    if not isinstance(reference_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,35}", reference_id):
        raise ValueError("Invalid payment reference")
    if not isinstance(order_number, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", order_number):
        raise ValueError("Invalid order number")
    if not isinstance(payment_configuration, str) or not payment_configuration.strip() or len(payment_configuration) > 60:
        raise ValueError("A configured payment gateway name is required")
    if payment_configuration != payment_configuration.strip() or any(ord(c) < 32 for c in payment_configuration):
        raise ValueError("Invalid payment gateway name")
    if now.tzinfo is None or now.utcoffset() is None or expires_at.tzinfo is None or expires_at.utcoffset() is None:
        raise ValueError("Payment expiry must use timezone-aware timestamps")
    remaining = int(expires_at.timestamp()) - int(now.timestamp())
    if not 300 <= remaining <= 86400:
        raise ValueError("Payment expiry must be between five minutes and 24 hours")

    item_metadata = {}
    if catalog_id is not None or retailer_id is not None:
        if product_compliance is not None:
            raise ValueError("Choose either catalog linkage or non-catalog product metadata")
        if not isinstance(catalog_id, str) or not re.fullmatch(r"[0-9]{1,32}", catalog_id):
            raise ValueError("A verified catalog identifier is required")
        if not isinstance(retailer_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", retailer_id):
            raise ValueError("A verified retailer identifier is required")
        item_metadata["retailer_id"] = retailer_id
    else:
        if product_compliance is None:
            raise ValueError("Verified product origin and importer metadata are required")
        raw = product_compliance.model_dump() if isinstance(product_compliance, ProductCompliance) else product_compliance
        item_metadata = ProductCompliance.model_validate(raw).model_dump(exclude_none=True)

    full = quote.spec.payment_plan == "full"
    from app.services.customer_pilot_policy import product_name
    product = product_name(quote.spec)
    # Pickup is collected once as the shipping component. The discounted card
    # contribution is the only item; a deposit is explicitly named as an advance.
    card_now = quote.pay_now_paise - quote.pickup_fee_paise
    item_name = f"{product}: {'full payment' if full else 'advance'}"
    lines = [f"*{'Full payment' if full else 'Advance to confirm your order'}: {_inr(quote.pay_now_paise)}*"]
    if quote.pickup_fee_paise:
        lines.append(f"Includes {_inr(quote.pickup_fee_paise)} doorstep pickup.")
    if quote.balance_paise:
        when = "on delivery" if quote.spec.payment_plan == "cod" else "once your card is ready, before dispatch"
        lines.append(f"Remaining {_inr(quote.balance_paise)} {when}.")
    if quote.cod_surcharge_paise:
        lines.append(f"COD surcharge in remaining balance: {_inr(quote.cod_surcharge_paise)}")
    lines += [f"Total: {_inr(quote.total_paise)}", f"Order: {order_number}"]
    if fulfilment_hold:
        lines.append("Founder test. Fulfilment is on hold.")
    # The expiry need not still have a complete 24 hours at a later outbox send.
    body = "\n".join(lines)
    if len(body) > 1024:
        raise ValueError("Payment body exceeds WhatsApp limit")
    order = {
        "status": "pending",
        "expiration": {"timestamp": str(int(expires_at.timestamp())), "description": "Payment request expires; contact us for a new request."},
        "items": [{"name": item_name, "quantity": 1, "amount": _money(card_now), **item_metadata}],
        "subtotal": _money(card_now), "tax": _money(0),
        "shipping": {**_money(quote.pickup_fee_paise), "description": "Original-card pickup; finished-card return is free" if quote.pickup_fee_paise else "Finished-card return shipping is free"},
    }
    if catalog_id:
        order["catalog_id"] = catalog_id
    return {
        "messaging_product": "whatsapp", "recipient_type": "individual",
        "to": customer_phone, "type": "interactive",
        "interactive": {
            "type": "order_details", "body": {"text": body},
            "footer": {"text": "Founder test · Fulfilment on hold" if fulfilment_hold else "CarbonCraft"},
            "action": {"name": "review_and_pay", "parameters": {
                "reference_id": reference_id, "type": "physical-goods",
                **({"beneficiaries": [address.model_dump(exclude_none=True)]} if address is not None else {}),
                "payment_settings": [{"type": "payment_gateway", "payment_gateway": {
                    "type": "razorpay", "configuration_name": payment_configuration,
                    "razorpay": {"receipt": reference_id},
                }}],
                "currency": "INR", "total_amount": _money(quote.pay_now_paise), "order": order,
            }},
        },
    }


def build_receipt_probe_payload(**trusted_fields) -> dict:
    """Operator-only, fixed ₹1 native test. Cannot override commercial pricing."""
    from .customer_pilot_policy import QuoteSpec, compute_quote
    quote = compute_quote(QuoteSpec(tier='classic', service='self', custom=False,
        pickup=False, discount=0, payment_plan='advance'))
    payload = build_payment_payload(quote=quote, fulfilment_hold=True, **trusted_fields)
    interactive = payload['interactive']
    interactive['body']['text'] = ('🧪 *₹1 WhatsApp payment test*\n\nPay ₹1 using Review and Pay below.'
        '\nThis only tests payment confirmation. Your card orders and existing advance are unchanged.')
    interactive['footer']['text'] = 'Test payment only · No card fulfilment'
    parameters = interactive['action']['parameters']
    parameters['total_amount'] = _money(100)
    parameters['order']['subtotal'] = _money(100)
    parameters['order']['shipping'] = {**_money(0), 'description': 'No shipment for this payment test'}
    parameters['order']['items'][0]['name'] = '₹1 payment verification test'
    parameters['order']['items'][0]['amount'] = _money(100)
    return payload
