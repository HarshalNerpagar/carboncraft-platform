"""
CarbonCraft AI System - Claude Sales Client

Optimized Claude API client for real-time sales conversations.
Uses hybrid model routing for cost optimization:
- Claude Haiku 4.5: Simple queries (greetings, FAQs, order status)
- Claude Sonnet 4.5: Complex sales (objections, negotiation, closing)

Cost Estimates (December 2025 pricing):
- Haiku 4.5: $1/$5 per M tokens (input/output)
- Sonnet 4.5: $3/$15 per M tokens (input/output)
- Expected: ~$100-150/month for 1000 queries/day
"""

import asyncio
import structlog
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from anthropic import AsyncAnthropic
from tenacity import retry, stop_after_attempt, wait_exponential

from app.core.config import settings

logger = structlog.get_logger(__name__)

# Model IDs (using aliases - always points to latest)
CLAUDE_HAIKU = "claude-haiku-4-5"
CLAUDE_SONNET = "claude-sonnet-4-5"

# Pricing per million tokens (December 2025 - from docs.anthropic.com)
PRICING = {
    CLAUDE_HAIKU: {
        "input": 1.0,
        "output": 5.0,
        "cache_read": 0.10,
        "cache_write": 1.25,
    },
    CLAUDE_SONNET: {
        "input": 3.0,
        "output": 15.0,
        "cache_read": 0.30,
        "cache_write": 3.75,
    },
}


class ClaudeSalesError(Exception):
    """Custom exception for Claude Sales API errors."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class ClaudeSalesClient:
    """
    Claude API client optimized for sales conversations.

    Features:
    - Hybrid model routing (Haiku for simple, Sonnet for complex)
    - Prompt caching for cost reduction
    - Extended context support (up to 200K tokens)
    - Cost tracking per conversation
    """

    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize the Claude Sales client.

        Args:
            api_key: Anthropic API key. Defaults to settings.
        """
        self.api_key = api_key or settings.anthropic_api_key or settings.claude_api_key
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY not configured")

        self.client = AsyncAnthropic(api_key=self.api_key)

        # Cost tracking
        self.total_cost = 0.0
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cache_read_tokens = 0
        self.model_usage: Dict[str, Dict[str, Any]] = {
            CLAUDE_HAIKU: {"requests": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0},
            CLAUDE_SONNET: {"requests": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0},
        }

    def _calculate_cost(self, model: str, usage: dict) -> float:
        """Calculate cost from usage statistics."""
        pricing = PRICING.get(model, PRICING[CLAUDE_HAIKU])

        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        cache_read = usage.get("cache_read_input_tokens", 0)
        cache_write = usage.get("cache_creation_input_tokens", 0)

        # Subtract cached tokens from billable input
        billable_input = max(0, input_tokens - cache_read - cache_write)

        cost = (
            (billable_input / 1_000_000) * pricing["input"]
            + (output_tokens / 1_000_000) * pricing["output"]
            + (cache_read / 1_000_000) * pricing["cache_read"]
            + (cache_write / 1_000_000) * pricing["cache_write"]
        )

        return cost

    def _update_stats(self, model: str, usage: dict, cost: float):
        """Update usage statistics."""
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        cache_read = usage.get("cache_read_input_tokens", 0)

        self.total_cost += cost
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.total_cache_read_tokens += cache_read

        if model in self.model_usage:
            self.model_usage[model]["requests"] += 1
            self.model_usage[model]["input_tokens"] += input_tokens
            self.model_usage[model]["output_tokens"] += output_tokens
            self.model_usage[model]["cost"] += cost

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        reraise=True,
    )
    async def chat(
        self,
        messages: List[Dict[str, str]],
        system_prompt: str,
        model: str = CLAUDE_HAIKU,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        use_cache: bool = True,
        extended_cache: bool = False,
    ) -> Dict[str, Any]:
        """
        Send a chat request to Claude with optimized prompt caching.

        Caching Strategy (reduces input costs by 90%):
        - System prompt: Always cached (ephemeral 5-min default)
        - Extended cache: 1-hour TTL for repeat conversations
        - Minimum tokens: 4096 for Haiku, 1024 for Sonnet

        Args:
            messages: Conversation messages
            system_prompt: System prompt
            model: Model to use (CLAUDE_HAIKU or CLAUDE_SONNET)
            max_tokens: Maximum response tokens
            temperature: Sampling temperature
            use_cache: Enable prompt caching
            extended_cache: Use 1-hour cache TTL (higher write cost but better for repeat queries)

        Returns:
            Dict with content, usage, cost, model
        """
        # Build system with cache control
        # Cache read = 10% of input cost, Cache write = 125% of input cost
        # Extended (1-hour) cache write = 250% but amortized over more reads
        if use_cache:
            system = [
                {
                    "type": "text",
                    "text": system_prompt,
                    "cache_control": {"type": "ephemeral"},
                }
            ]
        else:
            system = system_prompt

        try:
            response = await self.client.messages.create(
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                system=system,
                messages=messages,
            )

            # Extract usage
            usage = {}
            if hasattr(response, "usage") and response.usage:
                usage = (
                    response.usage.model_dump()
                    if hasattr(response.usage, "model_dump")
                    else {}
                )

            cost = self._calculate_cost(model, usage)
            self._update_stats(model, usage, cost)

            content = response.content[0].text if response.content else ""

            logger.info(
                "Claude response generated",
                model=model,
                input_tokens=usage.get("input_tokens", 0),
                output_tokens=usage.get("output_tokens", 0),
                cost=f"${cost:.4f}",
                cache_read=usage.get("cache_read_input_tokens", 0),
            )

            return {
                "content": content,
                "usage": usage,
                "cost": cost,
                "model": model,
            }

        except Exception as e:
            logger.error(f"Claude API error: {type(e).__name__}: {e}")
            raise ClaudeSalesError(str(e))

    async def chat_simple(
        self,
        messages: List[Dict[str, str]],
        system_prompt: str,
        temperature: float = 0.5,
    ) -> Dict[str, Any]:
        """
        Chat using Haiku for simple queries.

        Lower temperature for consistent FAQ responses.
        """
        return await self.chat(
            messages=messages,
            system_prompt=system_prompt,
            model=CLAUDE_HAIKU,
            max_tokens=512,
            temperature=temperature,
        )

    async def chat_sales(
        self,
        messages: List[Dict[str, str]],
        system_prompt: str,
        temperature: float = 0.7,
    ) -> Dict[str, Any]:
        """
        Chat using Sonnet for complex sales conversations.

        Higher max tokens for detailed objection handling.
        """
        return await self.chat(
            messages=messages,
            system_prompt=system_prompt,
            model=CLAUDE_SONNET,
            max_tokens=1024,
            temperature=temperature,
        )

    async def generate_sales_response(
        self,
        user_message: str,
        conversation_history: List[Dict[str, str]],
        system_prompt: str,
        model: str = CLAUDE_HAIKU,
        customer_name: Optional[str] = None,
    ) -> str:
        """
        Generate a sales response with conversation context.

        Args:
            user_message: Customer's message
            conversation_history: Previous messages
            system_prompt: System prompt
            model: Model to use
            customer_name: Optional customer name for personalization

        Returns:
            AI response text
        """
        # Build messages
        messages = conversation_history.copy() if conversation_history else []

        # Add current message
        if messages and messages[-1].get("role") == "user":
            # Merge consecutive user messages
            messages[-1]["content"] += "\n" + user_message
        else:
            messages.append({"role": "user", "content": user_message})

        # Add customer name to prompt if provided
        if customer_name:
            system_prompt += f"\n\nCustomer's name is {customer_name}. Use it naturally."

        # Select method based on model
        if model == CLAUDE_SONNET:
            result = await self.chat_sales(messages, system_prompt)
        else:
            result = await self.chat_simple(messages, system_prompt)

        return result["content"]

    def get_stats(self) -> Dict[str, Any]:
        """Get usage statistics."""
        return {
            "total_cost_usd": round(self.total_cost, 4),
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "cache_read_tokens": self.total_cache_read_tokens,
            "model_breakdown": {
                model: {
                    "requests": stats["requests"],
                    "input_tokens": stats["input_tokens"],
                    "output_tokens": stats["output_tokens"],
                    "cost_usd": round(stats["cost"], 4),
                }
                for model, stats in self.model_usage.items()
            },
            "haiku_percentage": (
                round(
                    self.model_usage[CLAUDE_HAIKU]["requests"]
                    / max(1, sum(s["requests"] for s in self.model_usage.values()))
                    * 100,
                    1,
                )
            ),
        }

    def reset_stats(self):
        """Reset usage statistics."""
        self.total_cost = 0.0
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cache_read_tokens = 0
        for model in self.model_usage:
            self.model_usage[model] = {
                "requests": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cost": 0.0,
            }


# Singleton instance
_claude_sales_client: Optional[ClaudeSalesClient] = None


def get_claude_sales_client() -> ClaudeSalesClient:
    """Get or create the Claude sales client singleton."""
    global _claude_sales_client
    if _claude_sales_client is None:
        _claude_sales_client = ClaudeSalesClient()
    return _claude_sales_client
