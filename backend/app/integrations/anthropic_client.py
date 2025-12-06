"""
CarbonCraft AI System - Anthropic API Client

Optimized client for Claude API with:
- Batch processing for 50% discount on bulk operations
- Prompt caching for up to 90% savings on repeated context
- Cost tracking and reporting
- Error handling with retries

This client is used by the Teacher AI (Claude Opus 4.5) to analyze
conversations and generate optimized prompts for the Student AI.
"""

import asyncio
import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

import anthropic
from anthropic import AsyncAnthropic
from tenacity import retry, stop_after_attempt, wait_exponential

from app.core.config import settings

logger = logging.getLogger(__name__)

# Pricing per million tokens (as of November 2025)
# Using exact model IDs from Anthropic API
PRICING = {
    # Opus 4.5 - Most capable, for analysis & pattern finding
    "claude-opus-4-5-20251101": {
        "input": 15.0,
        "output": 75.0,
        "cache_read": 1.5,
        "cache_write": 18.75
    },
    # Sonnet 4.5 - Good balance of quality and cost
    "claude-sonnet-4-5-20250929": {
        "input": 3.0,
        "output": 15.0,
        "cache_read": 0.3,
        "cache_write": 3.75
    },
    # Haiku 4.5 - Fast and cheap for summarization
    "claude-haiku-4-5-20251001": {
        "input": 1.0,
        "output": 5.0,
        "cache_read": 0.1,
        "cache_write": 1.25
    },
}

# Default model for different use cases
# Cost optimization strategy:
# - Haiku: Summarization (cheapest - $1/M input, good for simple compression)
# - Sonnet: Analysis, Consolidation (balanced - $3/M input, good quality/cost ratio)
# - Opus: Prompt optimization only (best quality - $15/M for critical decisions)
DEFAULT_MODELS = {
    "summarization": "claude-haiku-4-5-20251001",  # Haiku 4.5 - fast & cheap for compression
    "analysis": "claude-sonnet-4-5-20250929",      # Sonnet 4.5 - balanced for pattern extraction
    "consolidation": "claude-sonnet-4-5-20250929", # Sonnet 4.5 - balanced for consolidating insights
    "optimization": "claude-opus-4-5-20251101",    # Opus 4.5 - best quality for prompt optimization
}


class AnthropicClientError(Exception):
    """Custom exception for Anthropic API errors"""

    def __init__(self, message: str, status_code: Optional[int] = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class AnthropicClient:
    """
    Optimized Anthropic API client with:
    - Batch processing for 50% discount
    - Prompt caching for up to 90% savings
    - Cost tracking
    """

    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize the Anthropic client.

        Args:
            api_key: Anthropic API key. Defaults to settings.anthropic_api_key.
        """
        self.api_key = api_key or settings.anthropic_api_key or settings.claude_api_key
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY not configured in settings or environment")

        self.client = AsyncAnthropic(api_key=self.api_key)
        self.sync_client = anthropic.Anthropic(api_key=self.api_key)

        # Cost tracking
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cache_read_tokens = 0
        self.total_cache_write_tokens = 0
        self.total_cost = 0.0
        self.models_token_usage: Dict[str, Dict[str, int]] = {}  # Per-model tracking

    def _calculate_cost(self, model: str, usage: dict) -> float:
        """
        Calculate cost from usage statistics.

        Args:
            model: Model ID used
            usage: Usage dict from API response

        Returns:
            Cost in USD
        """
        # Try to match model name to pricing
        pricing = PRICING.get(model)
        if not pricing:
            # Try to find a partial match
            for key in PRICING:
                if key in model or model in key:
                    pricing = PRICING[key]
                    break
            if not pricing:
                pricing = PRICING["claude-sonnet-4-5-20250929"]

        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        cache_read = usage.get("cache_read_input_tokens", 0)
        cache_write = usage.get("cache_creation_input_tokens", 0)

        # Subtract cached tokens from billable input
        billable_input = input_tokens - cache_read - cache_write

        cost = (
            (billable_input / 1_000_000) * pricing["input"] +
            (output_tokens / 1_000_000) * pricing["output"] +
            (cache_read / 1_000_000) * pricing["cache_read"] +
            (cache_write / 1_000_000) * pricing["cache_write"]
        )

        return cost

    def _update_usage_stats(self, model: str, usage: dict, cost: float):
        """Update running totals for usage statistics"""
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        cache_read = usage.get("cache_read_input_tokens", 0)
        cache_write = usage.get("cache_creation_input_tokens", 0)

        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.total_cache_read_tokens += cache_read
        self.total_cache_write_tokens += cache_write
        self.total_cost += cost

        # Track per-model usage
        if model not in self.models_token_usage:
            self.models_token_usage[model] = {
                "input_tokens": 0,
                "output_tokens": 0,
                "cost": 0.0
            }
        self.models_token_usage[model]["input_tokens"] += input_tokens
        self.models_token_usage[model]["output_tokens"] += output_tokens
        self.models_token_usage[model]["cost"] += cost

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        reraise=True
    )
    async def chat(
        self,
        messages: List[Dict],
        system_prompt: str,
        model: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        use_cache: bool = True
    ) -> Dict:
        """
        Send a chat request with optional prompt caching.

        Args:
            messages: List of message dicts with role and content
            system_prompt: System prompt for the conversation
            model: Model to use (defaults to Sonnet)
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature
            use_cache: Whether to use prompt caching

        Returns:
            Dict with content, usage, cost, and model
        """
        model = model or DEFAULT_MODELS["consolidation"]

        # Build system with cache control if enabled
        if use_cache:
            system = [{
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"}
            }]
        else:
            system = system_prompt

        try:
            response = await self.client.messages.create(
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                system=system,
                messages=messages
            )

            # Extract usage
            usage = {}
            if hasattr(response, 'usage') and response.usage:
                usage = response.usage.model_dump() if hasattr(response.usage, 'model_dump') else {}

            cost = self._calculate_cost(model, usage)
            self._update_usage_stats(model, usage, cost)

            return {
                "content": response.content[0].text if response.content else "",
                "usage": usage,
                "cost": cost,
                "model": model
            }

        except anthropic.APIError as e:
            logger.error(f"Anthropic API error (model={model}): {e}")
            raise AnthropicClientError(str(e), getattr(e, 'status_code', None))
        except Exception as e:
            logger.error(f"Unexpected error in chat (model={model}): {type(e).__name__}: {e}")
            raise AnthropicClientError(f"{type(e).__name__}: {e}")

    def create_batch(
        self,
        requests: List[Dict],
        model: Optional[str] = None,
        system_prompt: str = "",
        max_tokens: int = 4096,
        use_cache: bool = True
    ) -> str:
        """
        Create a batch request for 50% discount.

        Batch API runs requests in the background with 50% cost reduction.
        Results are available after processing (typically minutes to hours).

        Args:
            requests: List of {custom_id: str, content: str} dicts
            model: Model to use
            system_prompt: System prompt for all requests
            max_tokens: Maximum tokens per response
            use_cache: Whether to use prompt caching

        Returns:
            batch_id for polling
        """
        model = model or DEFAULT_MODELS["summarization"]

        # Build system with cache control
        if use_cache and system_prompt:
            system = [{
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"}
            }]
        else:
            system = system_prompt if system_prompt else None

        batch_requests = []
        for req in requests:
            batch_request = {
                "custom_id": req["custom_id"],
                "params": {
                    "model": model,
                    "max_tokens": max_tokens,
                    "messages": [{"role": "user", "content": req["content"]}]
                }
            }
            if system:
                batch_request["params"]["system"] = system

            batch_requests.append(batch_request)

        # Create the batch
        batch = self.sync_client.messages.batches.create(requests=batch_requests)

        logger.info(f"Created batch {batch.id} with {len(requests)} requests using {model}")
        return batch.id

    def get_batch_status(self, batch_id: str) -> Dict:
        """
        Get status of a batch request.

        Args:
            batch_id: The batch ID to check

        Returns:
            Dict with id, status, created_at, ended_at, request_counts
        """
        batch = self.sync_client.messages.batches.retrieve(batch_id)
        return {
            "id": batch.id,
            "status": batch.processing_status,
            "created_at": batch.created_at,
            "ended_at": batch.ended_at,
            "request_counts": batch.request_counts.model_dump() if batch.request_counts else {}
        }

    def get_batch_results(self, batch_id: str) -> List[Dict]:
        """
        Get results from a completed batch.

        Args:
            batch_id: The batch ID

        Returns:
            List of {custom_id, content, usage, cost, error} dicts
        """
        results = []
        total_cost = 0.0

        for result in self.sync_client.messages.batches.results(batch_id):
            result_dict = {
                "custom_id": result.custom_id,
                "content": None,
                "usage": None,
                "cost": None,
                "error": None
            }

            if result.result.type == "succeeded":
                message = result.result.message
                result_dict["content"] = message.content[0].text if message.content else ""
                result_dict["usage"] = message.usage.model_dump() if hasattr(message.usage, 'model_dump') else {}

                # Calculate cost (50% discount for batch)
                cost = self._calculate_cost(
                    message.model if hasattr(message, 'model') else "claude-haiku-4-5-20251001",
                    result_dict["usage"]
                ) * 0.5
                result_dict["cost"] = cost
                total_cost += cost
            else:
                result_dict["error"] = str(result.result)

            results.append(result_dict)

        self.total_cost += total_cost
        logger.info(f"Batch {batch_id} completed: {len(results)} results, ${total_cost:.4f} cost")

        return results

    async def wait_for_batch(
        self,
        batch_id: str,
        poll_interval: int = 30,
        max_wait: int = 3600
    ) -> List[Dict]:
        """
        Wait for batch to complete and return results.

        Args:
            batch_id: The batch ID to wait for
            poll_interval: Seconds between status checks
            max_wait: Maximum seconds to wait

        Returns:
            List of result dicts

        Raises:
            TimeoutError: If batch doesn't complete in time
            AnthropicClientError: If batch fails
        """
        start_time = datetime.now()

        while True:
            status = self.get_batch_status(batch_id)

            if status["status"] == "ended":
                return self.get_batch_results(batch_id)

            if status["status"] in ["failed", "canceled", "expired"]:
                raise AnthropicClientError(f"Batch {batch_id} failed with status: {status['status']}")

            elapsed = (datetime.now() - start_time).total_seconds()
            if elapsed > max_wait:
                raise TimeoutError(f"Batch {batch_id} did not complete within {max_wait} seconds")

            logger.info(
                f"Batch {batch_id} status: {status['status']}, "
                f"counts: {status['request_counts']}, waiting {poll_interval}s..."
            )
            await asyncio.sleep(poll_interval)

    async def chat_with_structured_output(
        self,
        messages: List[Dict],
        system_prompt: str,
        model: Optional[str] = None,
        max_tokens: int = 4096,
        use_cache: bool = True
    ) -> Dict:
        """
        Send a chat request expecting JSON output.

        Adds instructions to return valid JSON and attempts to parse the response.

        Args:
            messages: List of message dicts
            system_prompt: System prompt
            model: Model to use
            max_tokens: Maximum tokens
            use_cache: Whether to cache

        Returns:
            Dict with parsed content, raw_content, usage, cost
        """
        import json

        # Add JSON instruction to system prompt
        json_system = system_prompt + "\n\nIMPORTANT: Respond with valid JSON only. No markdown code blocks, no explanation, just the JSON object."

        response = await self.chat(
            messages=messages,
            system_prompt=json_system,
            model=model,
            max_tokens=max_tokens,
            temperature=0.3,  # Lower temperature for structured output
            use_cache=use_cache
        )

        raw_content = response["content"]

        # Try to parse JSON from response
        try:
            # Remove markdown code blocks if present
            content = raw_content
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                content = content.split("```")[1].split("```")[0]

            parsed = json.loads(content.strip())
            response["parsed_content"] = parsed
            response["raw_content"] = raw_content
        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse JSON response: {e}")
            response["parsed_content"] = None
            response["raw_content"] = raw_content
            response["parse_error"] = str(e)

        return response

    def get_cost_summary(self) -> Dict:
        """
        Get summary of API costs with per-model breakdown.

        Returns:
            Dict with cost breakdown including per-model usage
        """
        # Calculate cache savings based on weighted average of models used
        # More accurate than using hardcoded Opus pricing
        total_tokens = self.total_input_tokens + self.total_cache_read_tokens
        if total_tokens > 0:
            # Estimate average input price based on models used
            avg_input_price = 3.0  # Default to Sonnet pricing
            if self.models_token_usage:
                weighted_sum = 0
                for model, usage in self.models_token_usage.items():
                    pricing = PRICING.get(model, PRICING["claude-sonnet-4-5-20250929"])
                    weighted_sum += usage["input_tokens"] * pricing["input"]
                avg_input_price = weighted_sum / total_tokens if total_tokens > 0 else 3.0

            cache_savings = (self.total_cache_read_tokens / 1_000_000) * (avg_input_price * 0.9)
        else:
            cache_savings = 0

        return {
            "total_cost_usd": round(self.total_cost, 4),
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "cache_read_tokens": self.total_cache_read_tokens,
            "cache_write_tokens": self.total_cache_write_tokens,
            "estimated_cache_savings_usd": round(cache_savings, 4),
            "models_used": {
                model: {
                    "input_tokens": usage["input_tokens"],
                    "output_tokens": usage["output_tokens"],
                    "cost_usd": round(usage["cost"], 4)
                }
                for model, usage in self.models_token_usage.items()
            }
        }

    def reset_cost_tracking(self):
        """Reset cost tracking counters"""
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cache_read_tokens = 0
        self.total_cache_write_tokens = 0
        self.total_cost = 0.0
        self.models_token_usage = {}
        logger.info("Cost tracking reset")

    async def estimate_tokens(self, text: str) -> int:
        """
        Estimate token count for text.

        Uses a simple heuristic of ~4 characters per token.
        For more accurate counts, use the tokenizer.

        Args:
            text: Text to estimate

        Returns:
            Estimated token count
        """
        # Rough estimate: ~4 characters per token for English
        # ~3 characters for Hindi/Hinglish due to different encoding
        avg_chars_per_token = 3.5
        return int(len(text) / avg_chars_per_token)
