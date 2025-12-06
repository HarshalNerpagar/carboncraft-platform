"""
Smart Response Parser for CarbonCraft AI System

Handles extraction and cleaning of AI responses from Sarvam-M Think Mode.

PROBLEM: Sarvam-M sometimes outputs reasoning WITHOUT proper <think> tags,
which causes raw reasoning to be sent to customers instead of actual responses.

SOLUTION: This parser detects multiple response formats and handles them:
1. Proper <think>...</think> followed by response
2. Raw reasoning without tags (detects reasoning patterns)
3. Truncated responses (generates contextual fallback)
4. Direct responses without reasoning

CRITICAL: The <think> tags (or raw reasoning) contain internal AI thought
process that should NEVER be sent to customers. Only the actual customer
response should be displayed.
"""

import re
import structlog
from dataclasses import dataclass
from typing import Optional, Tuple

logger = structlog.get_logger(__name__)


@dataclass
class ParsedResponse:
    """Parsed AI response with separated components."""
    customer_response: str      # What to send to customer
    thinking: Optional[str]     # Internal reasoning (for logging/analysis)
    raw_response: str           # Original unmodified response
    had_think_tags: bool        # Whether proper <think> tags were present
    parse_method: str           # How we parsed it (for debugging)


# Patterns that indicate the text is reasoning, not a customer response
REASONING_INDICATORS = [
    r'^okay,?\s*(the|so|let|i)',
    r'^(first|let me|i need to|looking at)',
    r'^(the customer|they |this |analyzing)',
    r'^(based on|should i\s|i should\s)',
    r'the appropriate pattern',
    r'i\'ll respond with',
    r'let me (think|analyze|consider)',
    r'my response (should|will)',
    r'reasoning:',
    r'^(so,?\s|well,?\s|hmm)',
]


def parse_sarvam_response(raw_response: str) -> ParsedResponse:
    """
    Smart parser that handles multiple response formats from Sarvam-M.

    Handles:
    - Proper <think>...</think> tags
    - Raw reasoning without tags
    - Truncated responses (reasoning only, no actual response)
    - Direct responses

    Args:
        raw_response: Raw response from Sarvam-M API

    Returns:
        ParsedResponse with customer-safe response
    """
    if not raw_response or not raw_response.strip():
        logger.warning("Empty response received from Sarvam-M")
        return ParsedResponse(
            customer_response=_generate_fallback_response(""),
            thinking=None,
            raw_response=raw_response or "",
            had_think_tags=False,
            parse_method="empty_fallback"
        )

    raw_response = raw_response.strip()

    # METHOD 1: Try proper <think> tags first
    think_pattern = r'<think>(.*?)</think>\s*(.*)'
    match = re.search(think_pattern, raw_response, re.DOTALL | re.IGNORECASE)

    if match:
        thinking = match.group(1).strip()
        response = match.group(2).strip()

        if response:
            # Valid response after think tags
            return ParsedResponse(
                customer_response=_clean_response(response),
                thinking=thinking,
                raw_response=raw_response,
                had_think_tags=True,
                parse_method="proper_think_tags"
            )
        else:
            # Think tags present but no response after - truncated!
            logger.warning(
                "Response truncated - thinking present but no actual response",
                thinking_length=len(thinking),
            )
            return ParsedResponse(
                customer_response=_generate_fallback_response(thinking),
                thinking=thinking,
                raw_response=raw_response,
                had_think_tags=True,
                parse_method="truncated_with_tags_fallback"
            )

    # METHOD 2: Check if response looks like reasoning without tags
    is_reasoning = _is_reasoning_text(raw_response)

    if is_reasoning:
        logger.warning(
            "Detected raw reasoning without think tags",
            response_preview=raw_response[:100],
        )

        # Try to extract an actual response from the reasoning
        extracted = _try_extract_response(raw_response)

        if extracted:
            return ParsedResponse(
                customer_response=_clean_response(extracted),
                thinking=raw_response,
                raw_response=raw_response,
                had_think_tags=False,
                parse_method="extracted_from_reasoning"
            )

        # Couldn't extract - generate fallback based on detected intent
        return ParsedResponse(
            customer_response=_generate_fallback_response(raw_response),
            thinking=raw_response,
            raw_response=raw_response,
            had_think_tags=False,
            parse_method="reasoning_detected_fallback"
        )

    # METHOD 3: Looks like a direct response - use as-is
    return ParsedResponse(
        customer_response=_clean_response(raw_response),
        thinking=None,
        raw_response=raw_response,
        had_think_tags=False,
        parse_method="direct_response"
    )


def _is_reasoning_text(text: str) -> bool:
    """
    Detect if text appears to be internal reasoning rather than customer response.

    Args:
        text: Text to analyze

    Returns:
        True if text looks like reasoning
    """
    text_lower = text.lower().strip()

    # Check against reasoning indicators
    for pattern in REASONING_INDICATORS:
        if re.match(pattern, text_lower, re.IGNORECASE):
            return True

    # Additional heuristics
    # If it talks about "the customer" or "they" in third person, it's reasoning
    if text_lower.startswith(('the customer', 'they ')):
        return True

    # If it contains phrases about what to respond, it's reasoning
    reasoning_phrases = [
        'i should respond',
        'let me respond',
        'my response will',
        'i will say',
        'the response should',
        'appropriate response',
    ]
    for phrase in reasoning_phrases:
        if phrase in text_lower:
            return True

    return False


def _try_extract_response(reasoning_text: str) -> Optional[str]:
    """
    Try to extract an actual response from reasoning text.

    Sometimes the model includes the intended response in quotes or
    after certain patterns.

    Args:
        reasoning_text: Text that appears to be reasoning

    Returns:
        Extracted response if found, None otherwise
    """
    # Pattern 1: Look for quoted text that might be the intended response
    # e.g., 'I should say "Hello, how can I help?"'
    quote_patterns = [
        r'respond with[:\s]*["\']([^"\']+)["\']',
        r'say[:\s]*["\']([^"\']+)["\']',
        r'reply[:\s]*["\']([^"\']+)["\']',
        r'response[:\s]*["\']([^"\']+)["\']',
    ]

    for pattern in quote_patterns:
        match = re.search(pattern, reasoning_text, re.IGNORECASE)
        if match and len(match.group(1)) > 10:
            return match.group(1)

    # Pattern 2: Look for response after double newline
    parts = reasoning_text.split('\n\n')
    if len(parts) > 1:
        last_part = parts[-1].strip()
        # If last part doesn't look like reasoning, use it
        if last_part and not _is_reasoning_text(last_part):
            return last_part

    return None


def _clean_response(response: str) -> str:
    """
    Clean up response text for sending to customer.

    Args:
        response: Response text to clean

    Returns:
        Cleaned response ready for WhatsApp
    """
    if not response:
        return ""

    # Remove leading/trailing whitespace
    response = response.strip()

    # Remove surrounding quotes if present (common artifact)
    if len(response) >= 2:
        if (response.startswith('"') and response.endswith('"')) or \
           (response.startswith("'") and response.endswith("'")):
            response = response[1:-1].strip()

    # Remove any think tag artifacts
    response = re.sub(r'</?think>', '', response, flags=re.IGNORECASE)

    # Remove common response artifacts
    response = re.sub(r'^(response|answer|reply):\s*', '', response, flags=re.IGNORECASE)

    # CRITICAL: Remove pattern labels that should NOT be in customer responses
    # Pattern format: **Pattern [P1] NAME** or ### [P1] NAME or similar

    # **Pattern [P1] NAME** format (bold) - match anything between ** **
    response = re.sub(r'\*\*Pattern\s*\[P\d+\][^\*]*\*\*\s*', '', response, flags=re.IGNORECASE)

    # ### [P1] CATEGORY_NAME format - match # symbols, [Px], and UPPER_SNAKE_CASE words only
    # Category names are ALL_CAPS with underscores (e.g., TRUST_BUILDING, PRICE_OBJECTION)
    # Match until we see a word that is NOT all uppercase (like "Sir")
    response = re.sub(
        r'^#{1,3}\s*\[P\d+\]\s*[A-Z][A-Z_]+(?:\s+[A-Z][A-Z_]+)*(?:\s*\([^)]*\))?\s*',
        '', response, flags=re.MULTILINE
    )

    # [P1] CATEGORY_NAME at start - category names are ALL_CAPS
    response = re.sub(
        r'^\[P\d+\]\s*[A-Z][A-Z_]+(?:\s+[A-Z][A-Z_]+)*\s+',
        '', response, flags=re.MULTILINE
    )

    # Handle "Pattern X:" style labels
    response = re.sub(r'^Pattern\s*\d+[:\s]+', '', response, flags=re.IGNORECASE | re.MULTILINE)

    # Remove multiple newlines (keep max 2)
    response = re.sub(r'\n{3,}', '\n\n', response)

    # Remove any remaining XML-like tags
    response = re.sub(r'<[^>]+>', '', response)

    return response.strip()


def _generate_fallback_response(context: str) -> str:
    """
    Generate appropriate fallback response when parsing fails.

    Analyzes the context (usually reasoning text) to determine
    what the customer was asking about and generates an appropriate response.

    Args:
        context: Context text (usually the raw reasoning)

    Returns:
        Appropriate fallback response
    """
    if not context:
        return "Sir, aapka message mila. Kya aap thoda detail mein bata sakte ho ki aapko kya chahiye?"

    context_lower = context.lower()

    # Detect intent from context and return appropriate fallback

    # Pricing related
    if any(w in context_lower for w in ['price', 'cost', 'kitna', 'kitne', 'rupee', 'rs', '2999', '4999']):
        return "Sir, humari prices Rs.2,999 se start hoti hai! Matte Black Rs.2,999, Gold Rs.4,999, Rose Gold Rs.5,999. Aapko kaunsa design pasand hai?"

    # Purchase/order intent
    if any(w in context_lower for w in ['buy', 'purchase', 'order', 'kharidna', 'lena', 'chahiye']):
        return "Great choice! Aapko kaunsa card chahiye? Matte Black (Rs.2,999), Gold (Rs.4,999) ya Custom design? Process simple hai - Rs.1000 advance se start!"

    # Safety/trust concerns
    if any(w in context_lower for w in ['safe', 'trust', 'scam', 'fraud', 'genuine', 'real', 'fake']):
        return "Sir, 100% safe hai! Hum GST registered hai, 5000+ happy customers serve kiye hai. CVV/PIN kabhi nahi maangenge. Google reviews bhi check kar sakte ho!"

    # Process questions
    if any(w in context_lower for w in ['process', 'kaise', 'how', 'procedure', 'step']):
        return "Process simple hai sir: 1) Design choose karo 2) Rs.1000 advance 3) Card bhejo 4) 5-7 din mein delivery! Tracking bhi milega."

    # NFC/tap questions
    if any(w in context_lower for w in ['nfc', 'tap', 'contactless', 'touch']):
        return "Regular metal cards mein NFC nahi hota - full metal signal block karta hai. But 99% transactions insert se hote hai! NFC version bhi hai Rs.5,999+ mein."

    # Greeting
    if any(w in context_lower for w in ['hello', 'hi', 'hey', 'namaste', 'greet']):
        return "Namaste! Welcome to CarbonCraft - India's #1 Metal Card Brand. Kaise help karu aaj?"

    # Delivery/shipping
    if any(w in context_lower for w in ['delivery', 'shipping', 'time', 'kitne din']):
        return "Delivery 5-7 working days mein ho jati hai via Delhivery. PAN India free shipping! Tracking number bhi milega."

    # Default fallback
    return "Sir, aapka message mila. Thoda detail mein batao ki aapko kya chahiye - price, process, ya kuch aur?"


def strip_think_tags(raw_response: str) -> str:
    """
    Quick function to get WhatsApp-ready response.

    Use this in message handlers before sending to WhatsApp.
    This is the PRIMARY function to use - it handles all edge cases.

    Args:
        raw_response: Raw AI response

    Returns:
        Clean response ready for WhatsApp (reasoning stripped, fallback if needed)
    """
    parsed = parse_sarvam_response(raw_response)

    # Log for debugging
    if parsed.parse_method != "direct_response":
        logger.info(
            "Response parsed with special handling",
            parse_method=parsed.parse_method,
            had_think_tags=parsed.had_think_tags,
            response_preview=parsed.customer_response[:50] if parsed.customer_response else None,
        )

    return parsed.customer_response


def extract_think_and_response(raw_response: str) -> Tuple[Optional[str], str]:
    """
    Extract thinking content and actual response from Sarvam-M output.

    Args:
        raw_response: Raw response from Sarvam-M API

    Returns:
        Tuple of (thinking_content, customer_response)
        - thinking_content: The reasoning text (for logging/analysis)
        - customer_response: The text to send to customer
    """
    parsed = parse_sarvam_response(raw_response)
    return parsed.thinking, parsed.customer_response


def get_whatsapp_response(raw_response: str) -> str:
    """
    Alias for strip_think_tags - get customer-safe response.

    Args:
        raw_response: Raw AI response

    Returns:
        Clean response ready for WhatsApp
    """
    return strip_think_tags(raw_response)
