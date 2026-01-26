"""
Message Sanitizer - removes internal analysis tags AND meta-commentary before customer delivery.

This module provides defense-in-depth protection against leaking Claude's
internal reasoning (scratchpad content) to WhatsApp customers.

CRITICAL BUGS ADDRESSED:
1. Claude sometimes generates opening `<internal_analysis>` but closes with
   `</analysis>` instead of `</internal_analysis>`. This causes mismatched
   tag parsing to fail, leaking internal reasoning to customers.

2. Claude sometimes outputs UNTAGGED meta-commentary like:
   "I see the customer reacted. Per my guidelines, I should..."
   This bypasses tag-based sanitization entirely.

This sanitizer handles:
1. Mismatched closing tags (primary bug)
2. Matched tag pairs
3. Orphan/standalone tags
4. Case-insensitive matching
5. UNTAGGED meta-commentary detection (NEW - Layer 2 defense)
"""

import re
import structlog

logger = structlog.get_logger(__name__)

# =============================================================================
# INTERNAL TAG PATTERNS
# =============================================================================
# Patterns are ordered: mismatched tags first (the actual bug), then matched pairs
# All patterns use DOTALL | IGNORECASE for robust matching

INTERNAL_TAG_PATTERNS = [
    # CRITICAL: Mismatched closing tags (PRIMARY BUG)
    # Claude opens with <internal_analysis> but closes with </analysis>
    r'<internal_analysis>.*?</analysis>',
    r'<internal_analysis>.*?</thinking>',
    r'<internal_analysis>.*?</internal>',
    r'<internal_analysis>.*?</thought>',
    r'<internal_analysis>.*?</reasoning>',

    # Matched pairs (standard cases)
    r'<internal_analysis>.*?</internal_analysis>',
    r'<thought>.*?</thought>',
    r'<observation>.*?</observation>',
    r'<reflection>.*?</reflection>',
    r'<plan>.*?</plan>',
    r'<thinking>.*?</thinking>',
    r'<reasoning>.*?</reasoning>',
    r'<analysis>.*?</analysis>',
    r'<internal>.*?</internal>',

    # Other potential mismatches (defensive)
    r'<thinking>.*?</thought>',
    r'<thinking>.*?</analysis>',
    r'<thought>.*?</thinking>',
    r'<thought>.*?</analysis>',
]

# Pattern for standalone/orphan tags (cleanup pass)
STANDALONE_TAG_PATTERN = r'</?(?:internal_analysis|thought|observation|reflection|plan|thinking|reasoning|analysis|internal)>'

# =============================================================================
# META-COMMENTARY DETECTION (Layer 2 - catches UNTAGGED reasoning)
# =============================================================================
# These patterns detect when Claude outputs reasoning/analysis WITHOUT tags.
# Example: "I see the customer reacted. Per my guidelines, I should..."

META_COMMENTARY_PATTERNS = [
    # Analysis/observation starters (high confidence indicators)
    r'^I see (the|that|this|a)\s',
    r'^(It seems|This seems|That seems)\s',
    r'^(Looking at|Analyzing|Based on)\s',
    r'^The customer (seems|appears|is|has|said|wants|reacted)',
    r'^Per my guidelines',
    r'^This is a (clear\s+)?(disengagement|buying|interest|rejection)',
    r'^No further action (is\s+)?needed',
    r'^(My|The) (last|previous) (message|response)',
    r'^I (should|need to|will|would)\s',
    r'^Since (they|the customer|he|she)\s',
    r'^Let me (think|analyze|consider)\s',

    # NEW: Catch "I'm" and "I'll" variations (thinking phrases)
    r"^I'm (thinking|analyzing|looking|reading|trying|going to)\s",
    r"^I'll (need to|have to|analyze|read|look|check)\s",

    # NEW: Catch image analysis thinking
    r'^(First|Let me|I need to)\s.*(read|see|analyze|look at).*(image|photo|picture)',

    # NEW: Catch concatenated thinking (no space before Hindi/English response)
    r'^I need to.*\.(Bilkul|Haan|Ji|Okay|Sure|Great|Hey|Hi)',

    # Numbered guidelines/steps (Claude listing what it "should" do)
    r'^\d+\.\s+(Not push|Respect|Leave|Stay|Be|Don\'t|Acknowledge)',

    # Meta-phrases that indicate reasoning about behavior
    r'(signal|indicator|pattern)\s+(detected|identified|found)',
    r'guidelines?\s+(say|suggest|indicate|recommend)',
    r'conversation\s+(context|history|analysis)',
    r'customer\s+(psychology|behavior|intent|sentiment)',
    r'appropriate\s+response\s+would\s+be',
]

# Compile patterns for efficiency
_COMPILED_META_PATTERNS = [re.compile(p, re.IGNORECASE) for p in META_COMMENTARY_PATTERNS]


def contains_meta_commentary(message: str, has_image: bool = False) -> bool:
    """
    Detect if message contains meta-commentary/reasoning instead of customer response.

    This catches UNTAGGED internal reasoning that bypasses tag-based sanitization.

    Example meta-commentary (should return True):
        "I see the customer reacted to my message. Since they said 'Ap rhn do',
        it seems they've decided not to proceed. Per my guidelines, I should:
        1. Not push further after they've indicated they're not interested
        2. Leave the door open for future contact"

    Example valid customer message (should return False):
        "Bilkul! ₹2,999 mein ho jayega. Premade design loge ya custom?"

    Args:
        message: The message to check
        has_image: Whether the context includes an image (more lenient threshold)

    Returns:
        True if message appears to be meta-commentary, False otherwise
    """
    if not message:
        return False

    lines = message.strip().split('\n')
    if not lines:
        return False

    meta_line_count = 0
    total_non_empty_lines = 0

    for line in lines:
        line = line.strip()
        if not line:
            continue

        total_non_empty_lines += 1

        for pattern in _COMPILED_META_PATTERNS:
            if pattern.search(line):
                meta_line_count += 1
                break

    # If no non-empty lines, not meta-commentary
    if total_non_empty_lines == 0:
        return False

    # Adjust threshold based on context:
    # - Image responses: 50% threshold (more lenient, allows "Let me look at the image...")
    # - Text-only: 30% threshold (strict, catches thinking leaks)
    # Reasoning: Legitimate image analysis may use phrases like "I see in the image"
    # which overlap with meta-commentary patterns, but in image context it's valid.
    threshold = 0.5 if has_image else 0.3
    meta_ratio = meta_line_count / total_non_empty_lines
    return meta_ratio > threshold


def sanitize_internal_tags(message: str, log_context: str = "unknown") -> str:
    """
    Remove all internal analysis/thinking tags from a message.

    This function provides comprehensive sanitization of Claude's internal
    reasoning blocks before the message is sent to a customer.

    Args:
        message: The message to sanitize
        log_context: Context string for logging (e.g., last 4 digits of phone)

    Returns:
        Sanitized message with all internal tags removed

    Example:
        >>> sanitize_internal_tags('''
        ... <internal_analysis>
        ... THOUGHT: Customer wants pricing
        ... </analysis>
        ... Here's our pricing: Rs. 2,999
        ... ''')
        "Here's our pricing: Rs. 2,999"
    """
    if not message:
        return message

    original_length = len(message)
    result = message

    # Pass 1: Remove all known internal block patterns (including mismatched)
    for pattern in INTERNAL_TAG_PATTERNS:
        result = re.sub(pattern, '', result, flags=re.DOTALL | re.IGNORECASE)

    # Pass 2: Remove any orphan/standalone tags (defensive cleanup)
    result = re.sub(STANDALONE_TAG_PATTERN, '', result, flags=re.IGNORECASE)

    # Pass 3: Clean up excessive whitespace from removed blocks
    result = re.sub(r'\n{3,}', '\n\n', result)
    result = result.strip()

    # Log if we removed anything (helps diagnose issues)
    removed_chars = original_length - len(result)
    if removed_chars > 0:
        logger.warning(
            "Sanitized internal tags from message",
            context=log_context,
            original_length=original_length,
            final_length=len(result),
            removed_chars=removed_chars,
        )

    return result


def contains_internal_tags(message: str) -> bool:
    """
    Check if a message contains internal analysis tags.

    Useful for validation and testing.

    Args:
        message: The message to check

    Returns:
        True if message contains internal tags, False otherwise
    """
    if not message:
        return False

    # Check for any internal tag patterns
    for pattern in INTERNAL_TAG_PATTERNS:
        if re.search(pattern, message, flags=re.DOTALL | re.IGNORECASE):
            return True

    # Check for standalone tags
    if re.search(STANDALONE_TAG_PATTERN, message, flags=re.IGNORECASE):
        return True

    return False


def sanitize_message(message: str, log_context: str = "unknown", has_image: bool = False) -> str:
    """
    Full message sanitization: tags + meta-commentary detection.

    This is the COMPLETE sanitization function that should be used
    before sending any message to a customer. It provides defense-in-depth:

    1. First removes any tagged internal content (matched and mismatched)
    2. Then checks for untagged meta-commentary
    3. Returns empty string if meta-commentary detected (blocks the message)

    Args:
        message: The message to sanitize
        log_context: Context string for logging (e.g., phone number suffix)
        has_image: Whether the context includes an image (passed to meta-commentary detector)

    Returns:
        Sanitized message, or empty string if meta-commentary detected

    Example:
        >>> sanitize_message("Bilkul! ₹2,999 mein ho jayega.")
        "Bilkul! ₹2,999 mein ho jayega."

        >>> sanitize_message("I see the customer reacted. Per my guidelines...")
        ""  # Returns empty to block the message
    """
    if not message:
        return message

    # Step 1: Remove any tagged internal content
    result = sanitize_internal_tags(message, log_context)

    # Step 2: Check for untagged meta-commentary (context-aware with image flag)
    if contains_meta_commentary(result, has_image=has_image):
        logger.error(
            "CRITICAL: Meta-commentary detected in response - BLOCKING MESSAGE",
            context=log_context,
            preview=result[:200] if result else "",
            message_length=len(result),
            has_image=has_image,
        )
        # Return empty string to block the message from being sent
        return ""

    return result
