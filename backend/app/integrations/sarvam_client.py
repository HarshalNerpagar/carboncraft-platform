"""
CarbonCraft AI System - Sarvam AI Client

Optimized client for Sarvam-M with Think Mode support.

Features:
- Think Mode with reasoning_effort levels
- Proper <think> tag extraction
- Usage tracking for cost monitoring
- Comprehensive logging for Teacher AI learning
- Retry logic for reliability

Think Mode provides:
- Better objection handling
- More accurate contextual responses
- Superior Hindi/Hinglish quality
- Smarter sales conversations

Trade-off: ~2-4 second latency (acceptable for quality)
"""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

import httpx
import structlog
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings
from app.utils.response_parser import strip_think_tags

logger = structlog.get_logger(__name__)


# Local copies of config classes to avoid circular import
# These are synchronized with app.services.sarvam_config

class ReasoningEffort(str, Enum):
    """Reasoning depth levels for Think mode"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class SarvamThinkConfig:
    """Configuration for Sarvam-M Think Mode API calls."""
    temperature: float = 0.5
    max_tokens: int = 5000  # High limit to ensure reasoning + response never gets truncated
    top_p: float = 0.9
    frequency_penalty: float = 0.2
    presence_penalty: float = 0.1
    reasoning_effort: ReasoningEffort = ReasoningEffort.MEDIUM

    def to_dict(self) -> Dict:
        return {
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "top_p": self.top_p,
            "frequency_penalty": self.frequency_penalty,
            "presence_penalty": self.presence_penalty,
            "reasoning_effort": self.reasoning_effort.value,
        }

# Sarvam API endpoint
SARVAM_API_BASE = "https://api.sarvam.ai"


class SarvamAPIError(Exception):
    """Custom exception for Sarvam API errors."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        details: Optional[dict] = None
    ):
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)


class SarvamClient:
    """
    Client for Sarvam AI API.

    Sarvam is optimized for Indian languages including Hindi and Hinglish.
    This client supports both standard and Think mode operations.
    """

    def __init__(self):
        """Initialize Sarvam client with API key from settings."""
        self.api_key = settings.sarvam_api_key
        self.base_url = SARVAM_API_BASE

        if not self.api_key:
            logger.warning("Sarvam API key not configured")

    def _get_headers(self) -> Dict[str, str]:
        """Get authorization headers for API requests."""
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def _handle_response(self, response: httpx.Response) -> Dict[str, Any]:
        """Handle API response and raise appropriate errors."""
        try:
            data = response.json()
        except Exception:
            data = {"raw_text": response.text}

        if response.status_code >= 400:
            error_message = data.get("error", {}).get("message", f"HTTP {response.status_code}")

            logger.error(
                "Sarvam API error",
                status_code=response.status_code,
                error_message=error_message,
                details=data,
            )

            raise SarvamAPIError(
                message=error_message,
                status_code=response.status_code,
                details=data,
            )

        return data

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        before_sleep=lambda retry_state: logger.warning(
            "Retrying Sarvam API call",
            attempt=retry_state.attempt_number,
        ),
    )
    async def chat_completion(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        model: str = "sarvam-m",
        temperature: float = 0.7,
        max_tokens: int = 5000,  # High limit for Think mode - ensures no truncation
    ) -> str:
        """
        Generate a chat completion using Sarvam AI (standard mode).

        Args:
            messages: List of message dicts with 'role' and 'content'
            system_prompt: Optional system prompt to set context
            model: Model to use (default: sarvam-m)
            temperature: Creativity level (0-1)
            max_tokens: Maximum response length

        Returns:
            Generated response text
        """
        # Build messages array
        api_messages = []

        if system_prompt:
            api_messages.append({
                "role": "system",
                "content": system_prompt
            })

        api_messages.extend(messages)

        payload = {
            "model": model,
            "messages": api_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        logger.info(
            "Calling Sarvam API",
            model=model,
            message_count=len(api_messages),
        )

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{self.base_url}/v1/chat/completions",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)

        # Extract the response text
        try:
            content = result["choices"][0]["message"]["content"]
            logger.info(
                "Sarvam raw response received",
                response_preview=content[:100] if content else None,
            )

            # CRITICAL: Strip <think> tags before returning
            # Think tags contain internal AI reasoning that should NEVER be sent to customers
            clean_content = strip_think_tags(content)

            if clean_content != content:
                logger.info(
                    "Think tags stripped from response",
                    original_length=len(content),
                    clean_length=len(clean_content),
                    had_think_tags=True,
                )

            return clean_content
        except (KeyError, IndexError) as e:
            logger.error("Failed to parse Sarvam response", error=str(e), response=result)
            raise SarvamAPIError(
                message="Failed to parse response",
                details=result,
            )

    async def translate(
        self,
        text: str,
        source_lang: str = "en",
        target_lang: str = "hi",
    ) -> str:
        """
        Translate text using Sarvam AI.

        Args:
            text: Text to translate
            source_lang: Source language code
            target_lang: Target language code

        Returns:
            Translated text
        """
        payload = {
            "input": text,
            "source_language_code": source_lang,
            "target_language_code": target_lang,
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/translate",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)
        return result.get("translated_text", text)


class SarvamThinkClient:
    """
    Async client for Sarvam-M Think Mode.

    Think Mode provides deeper reasoning before responding, resulting in:
    - Better objection handling
    - More accurate contextual responses
    - Superior Hindi/Hinglish quality
    - Smarter sales conversations

    Handles:
    - Think mode responses with <think> tags
    - Reasoning extraction for Teacher learning
    - Usage tracking
    - Latency monitoring
    """

    def __init__(self):
        """Initialize Think Mode client with API key from settings."""
        self.api_key = settings.sarvam_api_key
        self.base_url = SARVAM_API_BASE

        if not self.api_key:
            logger.warning("Sarvam API key not configured for Think Mode")

        # Usage tracking
        self._stats = {
            "total_requests": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "thinking_extractions": 0,
            "total_latency_ms": 0,
            "avg_latency_ms": 0.0,
        }

    def _get_headers(self) -> Dict[str, str]:
        """Get authorization headers for API requests."""
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=15),
        before_sleep=lambda retry_state: logger.warning(
            "Retrying Sarvam Think Mode call",
            attempt=retry_state.attempt_number,
        ),
    )
    async def chat_completion(
        self,
        messages: List[Dict[str, str]],
        config: SarvamThinkConfig,
        extract_thinking: bool = True
    ) -> Tuple[str, Optional[str]]:
        """
        Generate Think Mode chat completion.

        Args:
            messages: List of message dicts (including system prompt)
            config: Think mode configuration
            extract_thinking: Whether to extract and return thinking

        Returns:
            Tuple of (response_text, thinking_text)
            thinking_text is None if not extracted or not present
        """
        start_time = datetime.utcnow()
        self._stats["total_requests"] += 1

        try:
            # Build payload with Think Mode parameters
            payload = {
                "model": "sarvam-m",
                "messages": messages,
                "temperature": config.temperature,
                "max_tokens": config.max_tokens,
                "top_p": config.top_p,
                "frequency_penalty": config.frequency_penalty,
                "presence_penalty": config.presence_penalty,
                "reasoning_effort": config.reasoning_effort.value,
            }

            logger.info(
                "Calling Sarvam-M Think Mode",
                reasoning_effort=config.reasoning_effort.value,
                temperature=config.temperature,
                max_tokens=config.max_tokens,
                message_count=len(messages),
            )

            # Use longer timeout for Think mode (reasoning takes time)
            timeout = 45.0 if config.reasoning_effort == ReasoningEffort.HIGH else 30.0

            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    f"{self.base_url}/v1/chat/completions",
                    headers=self._get_headers(),
                    json=payload,
                )

            # Handle response
            if response.status_code >= 400:
                self._stats["failed_requests"] += 1
                try:
                    error_data = response.json()
                    error_msg = error_data.get("error", {}).get("message", f"HTTP {response.status_code}")
                except Exception:
                    error_msg = f"HTTP {response.status_code}"

                logger.error(
                    "Sarvam Think Mode error",
                    status_code=response.status_code,
                    error=error_msg,
                )
                raise SarvamAPIError(error_msg, response.status_code)

            result = response.json()

            # Calculate latency
            latency_ms = (datetime.utcnow() - start_time).total_seconds() * 1000
            self._update_stats(result, latency_ms)

            # Get full content
            try:
                full_content = result["choices"][0]["message"]["content"]
            except (KeyError, IndexError) as e:
                logger.error("Failed to parse Think Mode response", error=str(e))
                raise SarvamAPIError("Failed to parse response", details=result)

            # Extract thinking and response
            if extract_thinking:
                thinking, final_response = self._extract_thinking(full_content)
                if thinking:
                    self._stats["thinking_extractions"] += 1
            else:
                thinking = None
                final_response = full_content

            self._stats["successful_requests"] += 1

            logger.info(
                "Sarvam Think Mode response",
                latency_ms=round(latency_ms),
                has_thinking=bool(thinking),
                thinking_length=len(thinking) if thinking else 0,
                response_length=len(final_response),
                reasoning_effort=config.reasoning_effort.value,
            )

            return final_response, thinking

        except SarvamAPIError:
            raise
        except Exception as e:
            self._stats["failed_requests"] += 1
            logger.error(
                "Sarvam Think Mode call failed",
                error=str(e),
                error_type=type(e).__name__,
            )
            raise SarvamAPIError(f"Think Mode call failed: {e}")

    def _extract_thinking(self, content: str) -> Tuple[Optional[str], str]:
        """
        Extract thinking and final response from Think mode output.

        Format: <think>reasoning here</think> final response

        Args:
            content: Full response content

        Returns:
            Tuple of (thinking_text, final_response)
        """
        if not content:
            return None, ""

        # Pattern to match <think>...</think>
        think_pattern = r'<think>(.*?)</think>'
        match = re.search(think_pattern, content, re.DOTALL | re.IGNORECASE)

        if match:
            thinking = match.group(1).strip()
            # Get everything after </think>
            parts = re.split(r'</think>', content, flags=re.IGNORECASE)
            if len(parts) > 1:
                final_response = parts[-1].strip()
            else:
                final_response = content.strip()
            return thinking, final_response

        # No thinking tags found - return content as-is
        return None, content.strip()

    def _update_stats(self, response: Dict, latency_ms: float):
        """
        Update usage statistics.

        Args:
            response: API response dict
            latency_ms: Request latency in milliseconds
        """
        # Update token counts if available
        usage = response.get("usage", {})
        if usage:
            self._stats["input_tokens"] += usage.get("prompt_tokens", 0)
            self._stats["output_tokens"] += usage.get("completion_tokens", 0)

        # Update latency stats
        self._stats["total_latency_ms"] += latency_ms
        n = self._stats["successful_requests"] + 1
        self._stats["avg_latency_ms"] = self._stats["total_latency_ms"] / n

    def get_stats(self) -> Dict:
        """
        Get usage statistics.

        Returns:
            Dict with usage statistics
        """
        return {
            **self._stats,
            "total_tokens": self._stats["input_tokens"] + self._stats["output_tokens"],
            "success_rate": (
                self._stats["successful_requests"] / self._stats["total_requests"]
                if self._stats["total_requests"] > 0 else 0
            ),
        }

    def reset_stats(self):
        """Reset usage statistics."""
        self._stats = {
            "total_requests": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "thinking_extractions": 0,
            "total_latency_ms": 0,
            "avg_latency_ms": 0.0,
        }
        logger.info("Sarvam Think Mode stats reset")


# Singleton instances
sarvam_client = SarvamClient()
sarvam_think_client = SarvamThinkClient()
