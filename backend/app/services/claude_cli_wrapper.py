"""
Claude Code CLI Wrapper - Uses claude-agent proxy for AI operations.

Calls the claude-agent service's Teacher AI endpoint, which has working Claude CLI.
NO local Claude CLI or API keys needed in backend.
"""

import asyncio
import json
import os
import random
from functools import wraps
from typing import Optional, Dict, Any
import structlog
import httpx

from app.services.exceptions import HTTPConnectionError, ClaudeCLIError, JSONParseError

logger = structlog.get_logger(__name__)


def retry_with_backoff(
    max_retries: int = 3,
    initial_delay: float = 2.0,
    max_delay: float = 30.0,
    exponential_base: float = 2.0,
    jitter: bool = True
):
    """
    Retry decorator with exponential backoff and jitter.

    Based on anthropic_client.py @retry pattern but adapted for async.

    Args:
        max_retries: Maximum number of retry attempts (default: 3)
        initial_delay: Starting delay in seconds (default: 2.0s)
        max_delay: Maximum delay between retries (default: 30.0s)
        exponential_base: Base for exponential backoff (default: 2.0)
        jitter: Add random jitter to prevent thundering herd (default: True)

    Retries on:
        - httpx.TimeoutException
        - HTTPConnectionError
        - ClaudeCLIError

    Does NOT retry on:
        - JSONParseError (malformed response)
        - DatabaseLockError (concurrent processing)
    """
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None

            for attempt in range(max_retries + 1):
                try:
                    return await func(*args, **kwargs)

                except (httpx.TimeoutException, HTTPConnectionError, ClaudeCLIError) as e:
                    # Retryable errors
                    last_exception = e

                    if attempt == max_retries:
                        logger.error(
                            "Max retries exceeded",
                            function=func.__name__,
                            attempts=attempt + 1,
                            error_type=type(e).__name__
                        )
                        raise

                    # Calculate backoff with jitter
                    delay = min(
                        initial_delay * (exponential_base ** attempt),
                        max_delay
                    )

                    if jitter:
                        delay = delay * (0.5 + random.random() * 0.5)  # 50-100% of delay

                    logger.warning(
                        "Retrying after error",
                        function=func.__name__,
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        delay_seconds=f"{delay:.2f}",
                        error_type=type(e).__name__,
                        error_message=str(e)
                    )

                    await asyncio.sleep(delay)

                except Exception as e:
                    # Non-retryable errors (JSONParseError, DatabaseLockError, etc.)
                    logger.error(
                        "Non-retryable error",
                        function=func.__name__,
                        error_type=type(e).__name__
                    )
                    raise

            # Should never reach here
            raise last_exception

        return wrapper
    return decorator


class ClaudeCodeCLI:
    """
    Wrapper for Claude operations via claude-agent proxy.

    Calls claude-agent's /api/teacher-ai/prompt endpoint which uses Claude CLI.
    """

    def __init__(
        self,
        model: str = "sonnet",
        work_dir: str = "/app",
        timeout: int = 900  # 15 minutes for ULTRATHINK analysis
    ):
        """
        Initialize Claude CLI wrapper.

        Args:
            model: Model to use (sonnet, opus, haiku)
            work_dir: Working directory (unused, kept for compatibility)
            timeout: Timeout in seconds for HTTP operations
        """
        self.model = model
        self.work_dir = work_dir
        self.timeout_seconds = timeout  # Store numeric value for logging
        self.timeout = httpx.Timeout(timeout)

        # Claude agent service URL
        self.claude_agent_url = os.getenv("CLAUDE_AGENT_URL", "http://claude-agent:8001")
        self.internal_api_key = os.getenv("INTERNAL_API_KEY")

        if not self.internal_api_key:
            raise ValueError("INTERNAL_API_KEY environment variable required")

        # CRITICAL FIX: Reuse AsyncClient to prevent connection exhaustion (BUG #8)
        self.client = httpx.AsyncClient(timeout=self.timeout)

        logger.info(
            "Claude CLI wrapper initialized (via claude-agent proxy)",
            model=self.model,
            agent_url=self.claude_agent_url
        )

    async def __aenter__(self):
        """Context manager entry - allows 'async with ClaudeCodeCLI() as claude'"""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - ensures proper cleanup of HTTP client"""
        await self.client.aclose()

    @retry_with_backoff(max_retries=3, initial_delay=2.0)
    async def prompt(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        output_format: str = "text",
        max_tokens: int = 4000
    ) -> str:
        """
        Send a prompt to Claude via claude-agent proxy (with retry).

        Args:
            prompt: The user prompt
            system_prompt: Optional system prompt
            output_format: Expected output format (text, json)
            max_tokens: Maximum tokens (informational only)

        Returns:
            Claude's response as a string

        Raises:
            HTTPConnectionError: On connection/HTTP errors (retryable)
            ClaudeCLIError: On Claude CLI execution errors (retryable)
        """
        try:
            logger.debug(
                "Calling Claude via claude-agent proxy",
                model=self.model,
                prompt_length=len(prompt)
            )

            # Call claude-agent's Teacher AI endpoint (using reusable client)
            response = await self.client.post(
                f"{self.claude_agent_url}/api/teacher-ai/prompt",
                json={
                    "prompt": prompt,
                    "system_prompt": system_prompt,
                    "model": self.model,
                    "output_format": output_format
                },
                headers={"X-API-Key": self.internal_api_key}
            )

            if response.status_code != 200:
                error_msg = f"HTTP {response.status_code}: {response.text[:200]}"
                logger.error("Claude agent proxy failed", error=error_msg)
                raise HTTPConnectionError(
                    message=error_msg,
                    url=self.claude_agent_url
                )

            result = response.json()

            if not result.get("success"):
                error = result.get("error", "Unknown error")
                logger.error("Claude CLI execution failed", error=error)
                raise ClaudeCLIError(
                    message=f"Claude CLI failed: {error}",
                    stderr_output=str(error)  # Fixed: correct parameter name
                )

            # Extract response (could be dict or string)
            response_data = result.get("response")

            # DEBUG: Log response type and preview
            logger.debug(
                "Claude response received",
                response_type=type(response_data).__name__,
                preview=str(response_data)[:500] if response_data else "empty"
            )

            # Claude CLI returns wrapper object: {"type": "result", "result": "actual content"}
            # Extract the actual result field
            if isinstance(response_data, dict) and "result" in response_data:
                actual_response = response_data["result"]
                logger.debug("Extracted from wrapper", result_type=type(actual_response).__name__)
                return actual_response
            elif isinstance(response_data, dict):
                # JSON response - return as JSON string
                return json.dumps(response_data)
            else:
                # Text response
                return str(response_data)

        except httpx.TimeoutException as e:
            logger.error("Claude agent proxy timed out", timeout_seconds=self.timeout_seconds)
            raise HTTPConnectionError(
                message=f"Timeout calling claude-agent after {self.timeout_seconds}s",
                url=self.claude_agent_url
            )
        except httpx.HTTPStatusError as e:
            raise HTTPConnectionError(
                message=f"HTTP {e.response.status_code}: {e.response.text[:200]}",
                url=self.claude_agent_url
            )
        except (HTTPConnectionError, ClaudeCLIError):
            # Re-raise these errors to be caught by retry decorator
            raise
        except Exception as e:
            logger.error("Claude proxy error", error=str(e), error_type=type(e).__name__)
            raise

    @retry_with_backoff(max_retries=3, initial_delay=2.0)
    async def prompt_json(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: int = 4000
    ) -> Dict[str, Any]:
        """
        Send a prompt expecting a JSON response (with retry).

        Args:
            prompt: The user prompt (should request JSON output)
            system_prompt: Optional system prompt
            max_tokens: Maximum tokens (informational only)

        Returns:
            Parsed JSON response as a dictionary

        Raises:
            JSONParseError: On malformed JSON response (NOT retryable)
            HTTPConnectionError: On connection/HTTP errors (retryable via inner prompt())
            ClaudeCLIError: On Claude CLI execution errors (retryable via inner prompt())
        """
        # Add JSON instruction to prompt if not already present
        if "JSON" not in prompt and "json" not in prompt:
            prompt += "\n\nRespond with valid JSON only, no markdown formatting."

        response = await self.prompt(
            prompt,
            system_prompt=system_prompt,
            output_format="json",
            max_tokens=max_tokens
        )

        # Parse JSON from response (strip markdown and extra text if present)
        try:
            json_text = response.strip()

            # Strip markdown code block wrapping if present
            if json_text.startswith("```json"):
                json_text = json_text[7:]
            elif json_text.startswith("```"):
                json_text = json_text[3:]

            if json_text.endswith("```"):
                json_text = json_text[:-3]

            json_text = json_text.strip()

            # Handle "Extra data" error by extracting just the JSON object
            # Find the first { and match to the last } at the same nesting level
            if json_text.startswith("{"):
                json_text = self._extract_json_object(json_text)

            return json.loads(json_text)
        except json.JSONDecodeError as e:
            logger.error("Failed to parse JSON response", error=str(e), response_preview=response[:200])
            # NOT retryable - malformed JSON response
            raise JSONParseError(
                conversation_id=None,  # Set by caller if available
                raw_output=response[:500],
                parse_error=str(e)
            )

    def _extract_json_object(self, text: str) -> str:
        """
        Extract a complete JSON object from text that may have trailing content.

        Handles the common case where Claude adds explanation text after the JSON.
        Uses brace counting to find the matching closing brace.

        Args:
            text: Text starting with '{'

        Returns:
            The extracted JSON object string
        """
        if not text.startswith("{"):
            return text

        depth = 0
        in_string = False
        escape_next = False

        for i, char in enumerate(text):
            if escape_next:
                escape_next = False
                continue

            if char == '\\' and in_string:
                escape_next = True
                continue

            if char == '"' and not escape_next:
                in_string = not in_string
                continue

            if in_string:
                continue

            if char == '{':
                depth += 1
            elif char == '}':
                depth -= 1
                if depth == 0:
                    # Found the matching closing brace
                    extracted = text[:i+1]
                    if len(text) > i + 1:
                        logger.debug(
                            "Stripped trailing content after JSON",
                            trailing_length=len(text) - i - 1,
                            trailing_preview=text[i+1:i+51]
                        )
                    return extracted

        # No matching brace found, return original
        return text


# Global instance for convenience
_cli_sonnet = None
_cli_opus = None


def get_claude_sonnet() -> ClaudeCodeCLI:
    """Get a Claude instance configured for Sonnet (via claude-agent proxy)."""
    global _cli_sonnet
    if _cli_sonnet is None:
        _cli_sonnet = ClaudeCodeCLI(model="sonnet")
    return _cli_sonnet


def get_claude_opus() -> ClaudeCodeCLI:
    """Get a Claude instance configured for Opus (via claude-agent proxy)."""
    global _cli_opus
    if _cli_opus is None:
        _cli_opus = ClaudeCodeCLI(model="opus")
    return _cli_opus
