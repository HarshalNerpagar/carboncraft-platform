"""
CarbonCraft AI System - PII Redaction Utilities

Provides utilities for redacting Personally Identifiable Information (PII)
from log data to ensure GDPR/data protection compliance.

IMPORTANT: This module follows the NO PATCH FIX rule:
- All PII fields are handled explicitly
- No silent pass-through of sensitive data
- Clear redaction markers for audit trail
"""

import re
from typing import Any, Dict, List, Optional, Union

# ===========================================
# PII Pattern Definitions
# ===========================================

# Indian phone number patterns (10-12 digits)
PHONE_PATTERN = re.compile(r'\b(?:\+?91)?[6-9]\d{9}\b')

# Generic phone pattern (fallback for international)
GENERIC_PHONE_PATTERN = re.compile(r'\b\d{10,15}\b')

# Email pattern
EMAIL_PATTERN = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', re.IGNORECASE)

# ===========================================
# Field Classifications
# ===========================================

# Fields containing names (case-insensitive matching)
NAME_FIELDS = frozenset({
    'name',
    'customer_name',
    'contact_name',
    'profile_name',
    'sender_name',
    'recipient_name',
    'user_name',
    'username',
    'first_name',
    'last_name',
    'full_name',
})

# Fields containing message content (should be summarized, not logged)
CONTENT_FIELDS = frozenset({
    'content',
    'text',
    'body',
    'message',
    'caption',
    'description',
})

# Fields containing phone numbers
PHONE_FIELDS = frozenset({
    'phone',
    'from',
    'from_',
    'to',
    'wa_id',
    'phone_number',
    'mobile',
    'contact',
    'recipient',
    'sender',
})

# Fields containing addresses or location data
ADDRESS_FIELDS = frozenset({
    'address',
    'street',
    'city',
    'state',
    'pincode',
    'zip',
    'postal_code',
    'location',
    'shipping_address',
    'billing_address',
})

# Fields containing financial data (should never be logged)
FINANCIAL_FIELDS = frozenset({
    'card_number',
    'cvv',
    'pin',
    'otp',
    'account_number',
    'ifsc',
    'upi_id',
    'bank_account',
})


def redact_phone(phone: str) -> str:
    """
    Redact phone number, keeping only last 4 digits for debugging.

    Args:
        phone: Phone number string (any format)

    Returns:
        Redacted phone like "***4558"
    """
    if not phone:
        return "[EMPTY]"

    # Extract only digits
    digits = ''.join(c for c in str(phone) if c.isdigit())

    if len(digits) >= 4:
        return f"***{digits[-4:]}"
    elif digits:
        return "***"
    else:
        return "[INVALID]"


def redact_name(name: str) -> str:
    """
    Redact name, keeping only first initial for debugging.

    Args:
        name: Person's name

    Returns:
        Redacted name like "R***"
    """
    if not name:
        return "[EMPTY]"

    name_str = str(name).strip()
    if name_str:
        return f"{name_str[0]}***"
    return "[EMPTY]"


def redact_content(content: str, max_type_hint: int = 50) -> str:
    """
    Redact message content, showing only length and type hint.

    Args:
        content: Message content
        max_type_hint: Max characters to analyze for type hint

    Returns:
        Redacted content like "[TEXT:156 chars]"
    """
    if not content:
        return "[EMPTY]"

    content_str = str(content)
    length = len(content_str)

    # Simple type detection
    preview = content_str[:max_type_hint].lower()

    if 'http' in preview or 'www.' in preview:
        content_type = "URL"
    elif '@' in preview:
        content_type = "EMAIL"
    elif any(c.isdigit() for c in preview):
        content_type = "MIXED"
    else:
        content_type = "TEXT"

    return f"[{content_type}:{length} chars]"


def redact_pii(
    data: Any,
    depth: int = 0,
    max_depth: int = 10,
    parent_key: str = ""
) -> Any:
    """
    Recursively redact PII from data structures.

    Handles dicts, lists, and strings. Preserves structure for debugging
    while removing sensitive content.

    Args:
        data: Dict, list, or string to redact
        depth: Current recursion depth
        max_depth: Maximum recursion depth (prevents infinite loops)
        parent_key: Key from parent level (for context)

    Returns:
        Redacted copy of data (original is not modified)
    """
    if depth > max_depth:
        return "[MAX_DEPTH_EXCEEDED]"

    if data is None:
        return None

    if isinstance(data, dict):
        return _redact_dict(data, depth, max_depth)

    if isinstance(data, (list, tuple)):
        return [redact_pii(item, depth + 1, max_depth) for item in data]

    if isinstance(data, str):
        return _redact_string(data, parent_key)

    if isinstance(data, (int, float, bool)):
        return data

    # For other types, convert to string and redact
    return _redact_string(str(data), parent_key)


def _redact_dict(data: Dict[str, Any], depth: int, max_depth: int) -> Dict[str, Any]:
    """
    Redact PII from a dictionary based on field names.
    """
    redacted = {}

    for key, value in data.items():
        key_lower = key.lower()

        # Financial fields - never log
        if key_lower in FINANCIAL_FIELDS:
            redacted[key] = "[REDACTED_FINANCIAL]"
            continue

        # Name fields
        if key_lower in NAME_FIELDS:
            redacted[key] = redact_name(value) if value else None
            continue

        # Content fields
        if key_lower in CONTENT_FIELDS:
            redacted[key] = redact_content(value) if value else None
            continue

        # Phone fields
        if key_lower in PHONE_FIELDS:
            redacted[key] = redact_phone(value) if value else None
            continue

        # Address fields
        if key_lower in ADDRESS_FIELDS:
            redacted[key] = "[REDACTED_ADDRESS]"
            continue

        # Recursively process nested structures
        redacted[key] = redact_pii(value, depth + 1, max_depth, parent_key=key)

    return redacted


def _redact_string(data: str, parent_key: str = "") -> str:
    """
    Redact PII patterns from a string.

    Scans for phone numbers and emails in free-form text.
    """
    if not data:
        return data

    result = data

    # Redact phone numbers in text
    result = PHONE_PATTERN.sub('[PHONE]', result)
    result = GENERIC_PHONE_PATTERN.sub('[PHONE]', result)

    # Redact email addresses
    result = EMAIL_PATTERN.sub('[EMAIL]', result)

    return result


def create_safe_log_context(**kwargs) -> Dict[str, Any]:
    """
    Create a logging context dict with PII automatically redacted.

    Usage:
        logger.info("Processing message", **create_safe_log_context(
            phone=phone,
            customer_name=name,
            content=message_content,
        ))

    Args:
        **kwargs: Key-value pairs to include in log context

    Returns:
        Dict with PII redacted
    """
    return redact_pii(kwargs)


def redact_webhook_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Specialized redaction for WhatsApp webhook payloads.

    Handles the specific structure of Meta webhook payloads:
    - entry[].changes[].value.messages[]
    - entry[].changes[].value.contacts[]
    - entry[].changes[].value.statuses[]

    Args:
        payload: Raw webhook payload dict

    Returns:
        Redacted payload safe for logging
    """
    return redact_pii(payload)
