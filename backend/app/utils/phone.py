"""
Phone number utilities — the single source of truth for how phone numbers
are stored, sent, and displayed.

Storage convention (customers.phone, varchar(15)):
- Indian numbers:  10-digit national format, e.g. "8149804558".
- Everyone else:   full international digits WITHOUT "+", exactly as
  WhatsApp's wa_id gives them, e.g. "923318080180" (+92 331 8080180).

The "91" country code is stripped ONLY when what remains is a valid Indian
mobile number. A longer number must keep its country code — truncating it
produces a different person's number and replies silently go to the wrong
account (this was a real production bug; see scripts/fix_foreign_phone_numbers.py
for the historical repair).
"""

from typing import Optional

INDIAN_MOBILE_FIRST_DIGITS = "6789"


def is_indian_mobile(digits: str) -> bool:
    """True when the string is a 10-digit Indian mobile number (starts 6-9)."""
    return (
        len(digits) == 10
        and digits.isdigit()
        and digits[0] in INDIAN_MOBILE_FIRST_DIGITS
    )


def normalize_phone_for_db(phone: str) -> str:
    """
    Normalize a raw phone number / WhatsApp wa_id to the storage format.

    Examples:
        +918149804558  -> 8149804558    (Indian: national 10-digit)
        918149804558   -> 8149804558
        08149804558    -> 8149804558
        8149804558     -> 8149804558
        923318080180   -> 923318080180  (+92 Pakistan: kept in full)
        +39 329 497 1821 -> 393294971821 (+39 Italy: kept in full)
    """
    if not phone:
        return phone

    digits = "".join(c for c in phone if c.isdigit())

    if len(digits) == 12 and digits.startswith("91") and is_indian_mobile(digits[2:]):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0") and is_indian_mobile(digits[1:]):
        return digits[1:]
    return digits


def to_wa_send_number(stored_phone: str) -> str:
    """
    Convert a stored phone number to the WhatsApp Cloud API "to" format
    (full international digits, no "+").

    10-digit numbers are Indian by the storage convention and get the 91
    country code; longer numbers already carry their own country code and
    are passed through untouched. Never use string-prefix checks for this:
    `startswith("91")` misclassifies both foreign numbers (+92, +39 …) and
    Indian mobiles that happen to begin with 91xxxxxxxx.
    """
    if not stored_phone:
        return stored_phone
    digits = "".join(c for c in stored_phone if c.isdigit())
    if len(digits) == 10:
        return f"91{digits}"
    return digits


def format_phone_display(stored_phone: Optional[str]) -> Optional[str]:
    """
    Format a stored phone number for humans: "+91 8149804558" for Indian
    numbers, "+923318080180" for international ones.
    """
    if not stored_phone:
        return None
    if stored_phone.startswith("+"):
        return stored_phone
    if len(stored_phone) == 10:
        return f"+91 {stored_phone}"
    return f"+{stored_phone}"
