"""Phone identities have one storage format: '+' followed by international digits.

Only a human-input boundary may apply the shop's default country (India).
WhatsApp's `from` / wa_id is ALREADY international, regardless of its length.
Never infer a country when sending, displaying, or matching stored identities.
"""

import re
from typing import Optional

_INTERNATIONAL = re.compile(r"[1-9][0-9]{6,14}\Z")
_HUMAN_FORMAT = re.compile(r"\+?[0-9 ()\-.]+\Z")


def normalize_whatsapp_id(wa_id: str) -> str:
    """Preserve provider international digits; add the explicit storage marker."""
    digits = wa_id[1:] if wa_id.startswith("+") else wa_id
    if not _INTERNATIONAL.fullmatch(digits):
        raise ValueError("WhatsApp identity must contain full international digits")
    return "+" + digits


def normalize_phone_for_db(phone: str) -> str:
    """Normalize HUMAN input, defaulting unprefixed Indian national input to +91.

    International users must include '+' or '00'. Unprefixed international
    numbers longer than ten digits remain accepted for existing API clients.
    Do not call this on raw WhatsApp wa_id; use normalize_whatsapp_id instead.
    Canonical stored values are idempotent, including ten-digit international IDs.
    """
    if not isinstance(phone, str) or not _HUMAN_FORMAT.fullmatch(phone.strip()):
        raise ValueError("Enter a phone number with its country code")
    value = re.sub(r"[ ()\-.]", "", phone.strip())
    if value.startswith("+"):
        return normalize_whatsapp_id(value)
    if value.startswith("00"):
        return normalize_whatsapp_id(value[2:])
    if len(value) == 11 and value.startswith("0"):
        value = value[1:]
    if len(value) == 10 and value[0] in "6789":
        return normalize_whatsapp_id("91" + value)
    if len(value) > 10:
        return normalize_whatsapp_id(value)
    raise ValueError("International numbers must include '+' and their country code")


def to_wa_send_number(stored_phone: str) -> str:
    """Convert canonical storage to the API format; refuse ambiguous legacy data."""
    if not stored_phone or not stored_phone.startswith("+"):
        raise ValueError("Cannot send: customer phone is not in international format")
    return normalize_whatsapp_id(stored_phone)[1:]


def format_phone_display(stored_phone: Optional[str]) -> Optional[str]:
    """Display the stored identity without guessing or modifying its country."""
    if not stored_phone:
        return None
    # Stored values must already carry the international marker.
    canonical = "+" + to_wa_send_number(stored_phone)
    if canonical.startswith("+91") and len(canonical) == 13:
        return f"+91 {canonical[3:]}"
    return canonical
