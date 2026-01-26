"""
Dynamic Prompt Builder for Claude Agent.

Fetches dynamic few-shot examples from backend and enhances system prompts
for improved conversion rates through semantic similarity search.

Zero API costs - uses sentence-transformers locally and Claude CLI (Max subscription).

Defense-in-depth: Validates examples against CLAUDE.md rules before injection
to prevent bad patterns from being learned.
"""

import re
import httpx
import structlog
from typing import Optional, List

logger = structlog.get_logger(__name__)


# Pronoun patterns that violate CLAUDE.md rules
# Examples containing these should not be injected into prompts
FORBIDDEN_PRONOUN_PATTERNS = [
    r'\btumhara\b',
    r'\btumhare\b',
    r'\btumhari\b',
    r'\btera\b',
    r'\btere\b',
    r'\bteri\b',
    r'\btu\b',
    r'\btum\b',
    r'\btujhe\b',
    r'\btujhse\b',
    r'\btumse\b',
    r'\btumko\b',
]


class DynamicPromptBuilder:
    """
    Build enhanced system prompts with dynamic few-shot examples.

    Queries backend API for similar successful conversations and injects
    them into the system prompt passed to Claude CLI via --system-prompt.

    Includes validation layer to filter out examples that violate CLAUDE.md rules.
    """

    def __init__(self, backend_url: str, internal_api_key: str):
        """
        Initialize the prompt builder.

        Args:
            backend_url: URL of the backend API (e.g., http://backend:8000)
            internal_api_key: Internal API key for authentication
        """
        self.backend_url = backend_url
        self.internal_api_key = internal_api_key

    def _validate_example(self, example: str) -> bool:
        """
        Check if example complies with CLAUDE.md rules.

        Validates that the example does not contain forbidden pronouns
        (tu, tum, tumhara, etc.) which are disrespectful in Hindi customer service.

        Args:
            example: The example text to validate

        Returns:
            True if example is valid, False if it contains violations
        """
        example_lower = example.lower()

        # Check for forbidden pronouns
        for pattern in FORBIDDEN_PRONOUN_PATTERNS:
            if re.search(pattern, example_lower, re.IGNORECASE):
                logger.warning(
                    "Rejected example with forbidden pronoun",
                    pattern=pattern,
                    example_preview=example[:100],
                )
                return False

        return True

    def _filter_examples(self, examples_text: str) -> str:
        """
        Filter examples text to remove any that violate CLAUDE.md rules.

        Splits examples by delimiter, validates each, and rejoins valid ones.

        Args:
            examples_text: The raw examples text from backend

        Returns:
            Filtered examples text with violating examples removed
        """
        if not examples_text:
            return examples_text

        # Examples are typically separated by "---" or "###"
        # Try to split and validate each example
        delimiters = ["\n---\n", "\n###\n", "\n\n---\n\n"]

        for delimiter in delimiters:
            if delimiter in examples_text:
                examples = examples_text.split(delimiter)
                valid_examples = [
                    ex for ex in examples
                    if ex.strip() and self._validate_example(ex)
                ]

                if len(valid_examples) < len(examples):
                    rejected_count = len(examples) - len(valid_examples)
                    logger.info(
                        "Filtered out non-compliant examples",
                        rejected_count=rejected_count,
                        total_count=len(examples),
                    )

                return delimiter.join(valid_examples)

        # No delimiter found, validate the entire text as one example
        if self._validate_example(examples_text):
            return examples_text
        else:
            logger.warning(
                "Entire examples text rejected due to violations",
                examples_preview=examples_text[:200],
            )
            return ""

    async def get_dynamic_examples(
        self,
        customer_message: str,
        conversation_id: str,
        k: int = 3
    ) -> Optional[str]:
        """
        Fetch dynamic few-shot examples from backend API.

        Args:
            customer_message: The customer's latest message
            conversation_id: UUID of the current conversation
            k: Number of similar examples to retrieve (default: 3)

        Returns:
            Formatted examples text or None if fetch failed
        """
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.post(
                    f"{self.backend_url}/api/internal/get-examples",
                    json={
                        "customer_message": customer_message,
                        "conversation_id": conversation_id,
                        "k": k
                    },
                    headers={"X-API-Key": self.internal_api_key}
                )

                if response.status_code == 200:
                    data = response.json()
                    examples_text = data.get("examples_text")

                    if examples_text:
                        # DEFENSE-IN-DEPTH: Filter out examples that violate CLAUDE.md rules
                        # This prevents bad patterns (e.g., forbidden pronouns) from being learned
                        original_length = len(examples_text)
                        examples_text = self._filter_examples(examples_text)

                        if not examples_text:
                            logger.warning(
                                "All examples filtered out due to violations",
                                conversation_id=conversation_id[:8],
                            )
                            return None

                        logger.info(
                            "Retrieved and validated dynamic examples",
                            conversation_id=conversation_id[:8],
                            example_count=k,
                            original_length=original_length,
                            filtered_length=len(examples_text),
                        )
                        return examples_text
                    else:
                        logger.warning(
                            "No examples returned from backend",
                            conversation_id=conversation_id[:8]
                        )
                        return None
                else:
                    logger.warning(
                        "Backend API error",
                        status=response.status_code,
                        conversation_id=conversation_id[:8]
                    )
                    return None

        except httpx.TimeoutException:
            logger.warning(
                "Backend timeout fetching examples",
                conversation_id=conversation_id[:8]
            )
            return None
        except Exception as e:
            # Don't fail if examples unavailable - just use base prompt
            logger.warning(
                "Failed to get dynamic examples",
                error=str(e),
                conversation_id=conversation_id[:8]
            )
            return None

    async def build_enhanced_prompt(
        self,
        base_prompt: str,
        customer_message: str,
        conversation_id: str,
        customer_name: Optional[str] = None,
        phone: Optional[str] = None
    ) -> str:
        """
        Build enhanced prompt with dynamic few-shot examples.

        This method:
        1. Fetches similar successful conversations via semantic search
        2. Appends examples to the base prompt from CLAUDE.md
        3. Adds customer context
        4. Returns complete system prompt for Claude CLI --system-prompt flag

        Falls back gracefully to base prompt if examples unavailable.

        Args:
            base_prompt: Base system prompt from CLAUDE.md
            customer_message: The customer's latest message
            conversation_id: UUID of the current conversation
            customer_name: Optional customer name
            phone: Optional customer phone number

        Returns:
            Complete enhanced system prompt
        """
        # Start with base prompt
        enhanced_prompt = base_prompt

        # Get dynamic examples via semantic search
        examples_text = await self.get_dynamic_examples(
            customer_message=customer_message,
            conversation_id=conversation_id,
            k=3  # Top 3 most similar successful conversations
        )

        # Append examples if available
        if examples_text:
            enhanced_prompt += "\n\n## SUCCESSFUL SIMILAR CONVERSATIONS\n"
            enhanced_prompt += "Learn from these similar conversations that led to conversions:\n\n"
            enhanced_prompt += examples_text
            logger.info(
                "Enhanced prompt with dynamic examples",
                conversation_id=conversation_id[:8]
            )
        else:
            # No examples available - use base prompt only
            logger.info(
                "Using base prompt only (no dynamic examples)",
                conversation_id=conversation_id[:8]
            )

        # Add customer context
        if phone or customer_name:
            enhanced_prompt += "\n\n## Current Customer Context"
            if phone:
                enhanced_prompt += f"\nCustomer WhatsApp: {phone}"
            if customer_name:
                enhanced_prompt += f"\nCustomer Name: {customer_name}"
            enhanced_prompt += "\n\n**IMPORTANT**: When calling create_payment_order tool, use the Customer WhatsApp number above."

        return enhanced_prompt
