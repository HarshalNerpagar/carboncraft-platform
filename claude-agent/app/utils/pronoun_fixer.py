"""
Pronoun Auto-Fixer for CarbonCraft AI Agent.

Auto-fix minor pronoun violations before sending to customer.
This is a LAST RESORT defense - the guardrails should catch these first.

Defense-in-Depth Layer 5: Catches violations that slip through other layers.

CLAUDE.md Rule:
  "ALWAYS use 'Aap' form: 'Aap dekh sakte ho', 'Aapka order', 'Aapke liye'"

This module provides:
1. auto_fix_pronouns() - Replace forbidden pronouns with respectful alternatives
2. has_forbidden_pronouns() - Check if text contains forbidden pronouns
"""

import re
from typing import Tuple, List

import structlog

logger = structlog.get_logger(__name__)


# Pronoun replacements: (pattern, replacement)
# Order matters - more specific patterns first to avoid partial replacements
PRONOUN_REPLACEMENTS: List[Tuple[str, str]] = [
    # Possessive forms (most common violations)
    (r'\btumhara\b', 'aapka'),
    (r'\btumhare\b', 'aapke'),
    (r'\btumhari\b', 'aapki'),
    (r'\btera\b', 'aapka'),
    (r'\btere\b', 'aapke'),
    (r'\bteri\b', 'aapki'),

    # Object forms
    (r'\btujhe\b', 'aapko'),
    (r'\btujhse\b', 'aapse'),
    (r'\btumse\b', 'aapse'),
    (r'\btumko\b', 'aapko'),

    # Subject forms (tricky - context dependent)
    # Note: tu/tum are harder to auto-fix as they might need verb changes
    # Example: "tu kar" -> "aap karo" (verb also changes)
    # For now, we just replace the pronoun
    # (r'\btu\b', 'aap'),  # Disabled - verb conjugation issues
    # (r'\btum\b', 'aap'),  # Disabled - verb conjugation issues
]


def has_forbidden_pronouns(text: str) -> bool:
    """
    Check if text contains forbidden pronouns.

    Args:
        text: Text to check

    Returns:
        True if forbidden pronouns found, False otherwise
    """
    text_lower = text.lower()

    forbidden_patterns = [
        r'\btumhara\b', r'\btumhare\b', r'\btumhari\b',
        r'\btera\b', r'\btere\b', r'\bteri\b',
        r'\btujhe\b', r'\btujhse\b', r'\btumse\b', r'\btumko\b',
        r'\btu\b', r'\btum\b',
    ]

    for pattern in forbidden_patterns:
        if re.search(pattern, text_lower, re.IGNORECASE):
            return True

    return False


def auto_fix_pronouns(text: str) -> str:
    """
    Auto-replace forbidden pronouns with respectful alternatives.

    This is a LAST RESORT defense - the guardrails should catch these first.
    Used when a response slips through with minor pronoun violations.

    Args:
        text: Text to fix

    Returns:
        Text with forbidden pronouns replaced with respectful forms

    Example:
        >>> auto_fix_pronouns("tumhara card ready hai")
        "aapka card ready hai"
    """
    result = text
    fixed = False
    fixed_patterns = []

    for pattern, replacement in PRONOUN_REPLACEMENTS:
        if re.search(pattern, result, re.IGNORECASE):
            # Preserve case of original text
            def replace_preserve_case(match):
                original = match.group()
                if original.isupper():
                    return replacement.upper()
                elif original[0].isupper():
                    return replacement.capitalize()
                return replacement

            result = re.sub(pattern, replace_preserve_case, result, flags=re.IGNORECASE)
            fixed = True
            fixed_patterns.append(pattern)

    if fixed:
        logger.warning(
            "Auto-fixed pronouns in response",
            patterns_fixed=fixed_patterns,
            original_preview=text[:100],
            fixed_preview=result[:100],
        )

    return result


# Convenience function for checking and fixing in one call
def check_and_fix_pronouns(text: str) -> Tuple[str, bool]:
    """
    Check for forbidden pronouns and fix if found.

    Args:
        text: Text to check and fix

    Returns:
        Tuple of (fixed_text, was_fixed)
    """
    if has_forbidden_pronouns(text):
        fixed = auto_fix_pronouns(text)
        return fixed, fixed != text
    return text, False
