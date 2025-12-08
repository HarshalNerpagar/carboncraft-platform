"""
Phone number utilities for consistent normalization.

All phone numbers should be stored in 10-digit Indian format.
"""


def normalize_phone_for_db(phone: str) -> str:
    """
    Normalize phone number to consistent 10-digit format for database storage.

    This ensures consistency across all services to prevent duplicate customers.

    Examples:
        918149804558 -> 8149804558
        +918149804558 -> 8149804558
        8149804558 -> 8149804558
        08149804558 -> 8149804558
    """
    if not phone:
        return phone

    digits = "".join(c for c in phone if c.isdigit())

    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    elif len(digits) == 10:
        return digits
    elif len(digits) > 10:
        return digits[-10:]
    return digits
