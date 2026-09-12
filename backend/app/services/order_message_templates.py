"""Versioned CarbonCraft templates prepared independently of live sends."""

ORDER_CONFIRM_DETAILS_TEMPLATE_NAME = "order_confirm_details_v2"
ORDER_CONFIRM_DETAILS_TEMPLATE_LANGUAGE = "en"
ORDER_CONFIRM_DETAILS_TEMPLATE_BODY = (
    "🎉 *Order Confirmed!*\n\n"
    "Hi {{1}}! ✨\n"
    "Thank you for choosing *CarbonCraft*. We’re excited to craft your premium metal card!\n\n"
    "📦 *Order:* {{2}}\n"
    "💳 *Design:* {{3}}\n"
    "💰 *Amount paid:* {{4}}\n\n"
    "✨ *Let’s make it yours!*\n"
    "To prepare your order, please add your delivery address and the details you’d like engraved:\n\n"
    "💳 Cardholder Name\n"
    "🔢 Card Number\n"
    "📅 Expiry Date\n"
    "🔒 CVV (optional)\n"
    "🗓️ Member Since Year\n\n"
    "🔐 *Note: Sharing your real card details is not mandatory.*\n"
    "If you’re not comfortable, you can provide *random details instead*—we’ll still make your card look amazing! 🎨\n\n"
    "👇 *Tap below to submit your details securely.* 🔐"
)

CARD_DETAILS_TEMPLATE_NAME = "card_details_request_v3"
CARD_DETAILS_TEMPLATE_LANGUAGE = "en"
CARD_DETAILS_TEMPLATE_BODY = (
    "Hi {{1}}, your CarbonCraft order {{2}} is confirmed.\n\n"
    "Please add your card engraving details and delivery address so we can prepare your order.\n\n"
    "If you have already submitted your details, no further action is needed."
)
CARD_DETAILS_BUTTON_TEXT = "Add card details"
CARD_DETAILS_BUTTON_URL = "https://carboncraft.in/card-details/{{1}}"


def combined_order_registration_payload() -> dict:
    """One utility message: payment confirmation plus the order's details link."""
    return {
        "name": ORDER_CONFIRM_DETAILS_TEMPLATE_NAME,
        "language": ORDER_CONFIRM_DETAILS_TEMPLATE_LANGUAGE,
        "category": "UTILITY",
        "components": [
            {
                "type": "BODY", "text": ORDER_CONFIRM_DETAILS_TEMPLATE_BODY,
                "example": {"body_text": [["Harshal", "CC-2609-0001", "Matte Black", "₹1,000"]]},
            },
            {"type": "FOOTER", "text": "CarbonCraft"},
            {"type": "BUTTONS", "buttons": [{
                "type": "URL", "text": CARD_DETAILS_BUTTON_TEXT,
                "url": CARD_DETAILS_BUTTON_URL,
                "example": ["https://carboncraft.in/card-details/example-order.example-signature"],
            }]},
        ],
    }


def combined_order_summary(name: str, order_number: str, design: str, amount_paid: str) -> str:
    """Readable CRM copy without exposing the signed customer access link."""
    import re

    values = [name, order_number, design, amount_paid]
    body = re.sub(r"\{\{([1-4])\}\}", lambda match: values[int(match[1]) - 1],
                  ORDER_CONFIRM_DETAILS_TEMPLATE_BODY)
    return f"{body}\n\n[{CARD_DETAILS_BUTTON_TEXT}]\n[Template: {ORDER_CONFIRM_DETAILS_TEMPLATE_NAME}]"


def card_details_registration_payload() -> dict:
    """Create a NEW template; never change a template used by running production."""
    return {
        "name": CARD_DETAILS_TEMPLATE_NAME,
        "language": CARD_DETAILS_TEMPLATE_LANGUAGE,
        "category": "UTILITY",
        "components": [
            {"type": "HEADER", "format": "TEXT", "text": "Complete your order details"},
            {
                "type": "BODY",
                "text": CARD_DETAILS_TEMPLATE_BODY,
                "example": {"body_text": [["Harshal", "CC-2609-0001"]]},
            },
            {"type": "FOOTER", "text": "CarbonCraft"},
            {"type": "BUTTONS", "buttons": [{
                "type": "URL",
                "text": CARD_DETAILS_BUTTON_TEXT,
                "url": CARD_DETAILS_BUTTON_URL,
                # Synthetic example: contains no real order access credential.
                "example": ["https://carboncraft.in/card-details/example-order.example-signature"],
            }]},
        ],
    }


def card_details_summary(name: str, order_number: str) -> str:
    body = CARD_DETAILS_TEMPLATE_BODY.replace("{{1}}", name).replace("{{2}}", order_number)
    return f"Complete your order details\n\n{body}\n\n[{CARD_DETAILS_BUTTON_TEXT}]\n[Template: {CARD_DETAILS_TEMPLATE_NAME}]"
