"""
Claude Code CLI Helper - Invoke Claude Code terminal for AI operations.

Uses the Claude Code CLI instead of the Anthropic API to:
1. Avoid per-token costs (uses Claude Max subscription)
2. Leverage Claude Code's capabilities
3. Maintain consistency with the Claude Agent approach
"""

import asyncio
import subprocess
import json
import os
from typing import Optional, Dict, Any
from pathlib import Path
import structlog

logger = structlog.get_logger(__name__)


class ClaudeCodeCLI:
    """
    Wrapper for Claude Code CLI operations.

    Uses subprocess to invoke Claude Code with prompts and parse responses.
    """

    def __init__(
        self,
        model: str = "sonnet",
        work_dir: str = "/app",
        timeout: int = 300
    ):
        """
        Initialize Claude Code CLI wrapper.

        Args:
            model: Model to use (sonnet, opus, haiku)
            work_dir: Working directory for claude
            timeout: Timeout in seconds for CLI operations
        """
        self.model = model
        self.work_dir = work_dir
        self.timeout = timeout

        # Check if claude is available
        self.claude_path = self._find_claude_path()

    def _find_claude_path(self) -> str:
        """Find the claude CLI executable path."""
        # Check common locations
        possible_paths = [
            "/usr/local/bin/claude",
            "/usr/bin/claude",
            "/root/.claude/local/claude",
            "/home/claude/.claude/local/claude",
            os.path.expanduser("~/.claude/local/claude"),
        ]

        for path in possible_paths:
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path

        # Try to find via which
        try:
            result = subprocess.run(
                ["which", "claude"],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except Exception:
            pass

        # Default to npx
        return "npx"

    async def prompt(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        output_format: str = "text",
        max_tokens: int = 4000
    ) -> str:
        """
        Send a prompt to Claude Code CLI and get a response.

        Args:
            prompt: The user prompt
            system_prompt: Optional system prompt
            output_format: Expected output format (text, json)
            max_tokens: Maximum tokens for response

        Returns:
            Claude's response as a string
        """
        # Build the command
        cmd = self._build_command(prompt, system_prompt, output_format, max_tokens)

        logger.debug("Invoking Claude CLI", command_preview=cmd[:100])

        try:
            # Run command asynchronously
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.work_dir
            )

            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=self.timeout
            )

            if process.returncode != 0:
                logger.error(
                    "Claude CLI failed",
                    returncode=process.returncode,
                    stderr=stderr.decode()[:500]
                )
                raise RuntimeError(f"Claude CLI failed: {stderr.decode()[:200]}")

            response = stdout.decode().strip()
            logger.debug("Claude CLI response received", length=len(response))

            return response

        except asyncio.TimeoutError:
            logger.error("Claude CLI timed out", timeout=self.timeout)
            raise TimeoutError(f"Claude CLI timed out after {self.timeout}s")
        except Exception as e:
            logger.error("Claude CLI error", error=str(e))
            raise

    def _build_command(
        self,
        prompt: str,
        system_prompt: Optional[str],
        output_format: str,
        max_tokens: int
    ) -> list:
        """Build the CLI command arguments."""
        cmd = []

        if self.claude_path == "npx":
            cmd = ["npx", "@anthropic-ai/claude-code"]
        else:
            cmd = [self.claude_path]

        # Add model selection
        cmd.extend(["--model", self.model])

        # Add print mode (non-interactive, just print response)
        cmd.append("--print")

        # Add max tokens
        cmd.extend(["--max-tokens", str(max_tokens)])

        # Add system prompt if provided
        if system_prompt:
            cmd.extend(["--system-prompt", system_prompt])

        # Add output format hint
        if output_format == "json":
            cmd.append("--output-format=json")

        # Add the prompt as the final argument
        cmd.append(prompt)

        return cmd

    async def prompt_json(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: int = 4000
    ) -> Dict[str, Any]:
        """
        Send a prompt expecting a JSON response.

        Args:
            prompt: The user prompt (should request JSON output)
            system_prompt: Optional system prompt
            max_tokens: Maximum tokens for response

        Returns:
            Parsed JSON response as a dictionary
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

        # Parse JSON from response
        return self._parse_json_response(response)

    def _parse_json_response(self, response: str) -> Dict[str, Any]:
        """Parse JSON from Claude's response, handling markdown code blocks."""
        text = response.strip()

        # Try direct parse first
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Handle markdown code blocks
        if "```" in text:
            lines = text.split("\n")
            json_lines = []
            in_json = False
            for line in lines:
                if line.strip().startswith("```"):
                    if in_json:
                        break
                    in_json = True
                    continue
                if in_json:
                    json_lines.append(line)
            text = "\n".join(json_lines)

        # Try parsing again
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            logger.error("Failed to parse JSON response", error=str(e), response_preview=text[:200])
            return {}


# Global instance for convenience
_cli_sonnet = None
_cli_opus = None


def get_claude_sonnet() -> ClaudeCodeCLI:
    """Get a Claude Code CLI instance configured for Sonnet."""
    global _cli_sonnet
    if _cli_sonnet is None:
        _cli_sonnet = ClaudeCodeCLI(model="sonnet")
    return _cli_sonnet


def get_claude_opus() -> ClaudeCodeCLI:
    """Get a Claude Code CLI instance configured for Opus."""
    global _cli_opus
    if _cli_opus is None:
        _cli_opus = ClaudeCodeCLI(model="opus")
    return _cli_opus
