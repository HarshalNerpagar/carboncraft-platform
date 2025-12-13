"""Level 2 healing: Claude Code CLI for complex analysis and fixes."""

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import structlog

from app.storage.models import Issue

logger = structlog.get_logger(__name__)


@dataclass
class LevelTwoResult:
    """Result of a Level 2 healing attempt."""
    success: bool
    action_taken: str
    output: Optional[str]
    next_action: Optional[str]


class LevelTwoHealer:
    """
    Level 2 healing: Invoke Claude Code CLI for complex issues.

    Claude Code can:
    - Analyze logs to find root cause
    - Make code/config fixes
    - Run diagnostics
    - Execute multi-step repair procedures
    """

    def __init__(
        self,
        cli_path: str = "/root/.claude/local/claude",
        work_dir: str = "/opt/carboncraft",
        timeout_seconds: int = 300,
    ):
        """
        Initialize Level 2 healer.

        Args:
            cli_path: Path to Claude Code CLI executable
            work_dir: Working directory for Claude Code
            timeout_seconds: Timeout for Claude Code invocation
        """
        self.cli_path = cli_path
        self.work_dir = work_dir
        self.timeout = timeout_seconds

    async def heal(self, issue: Issue) -> LevelTwoResult:
        """
        Invoke Claude Code to analyze and fix the issue.

        Args:
            issue: The issue to heal

        Returns:
            LevelTwoResult with outcome
        """
        logger.info(
            "Invoking Claude Code for Level 2 healing",
            component=issue.component,
            issue_type=issue.issue_type.value,
        )

        try:
            # Build context for Claude
            context = await self._build_context(issue)

            # Build the prompt
            prompt = await self._build_prompt(issue, context)

            # Run Claude Code
            output = await self._run_claude(prompt)

            # Evaluate if fix was successful
            success = self._evaluate_success(output, issue)

            return LevelTwoResult(
                success=success,
                action_taken=f"Claude Code analyzed {issue.issue_type.value}",
                output=output[:3000] if output else None,  # Truncate for storage
                next_action=None if success else "Escalate to Level 3 (human)",
            )

        except asyncio.TimeoutError:
            logger.error("Claude Code timed out", timeout=self.timeout)
            return LevelTwoResult(
                success=False,
                action_taken="Claude Code timed out",
                output=f"Timeout after {self.timeout} seconds",
                next_action="Escalate to Level 3 (human)",
            )

        except FileNotFoundError:
            logger.error("Claude CLI not found", path=self.cli_path)
            return LevelTwoResult(
                success=False,
                action_taken="Claude CLI not found",
                output=f"CLI not found at {self.cli_path}",
                next_action="Escalate to Level 3 (human)",
            )

        except Exception as e:
            logger.error("Claude Code invocation failed", error=str(e))
            return LevelTwoResult(
                success=False,
                action_taken="Claude Code invocation failed",
                output=str(e),
                next_action="Escalate to Level 3 (human)",
            )

    async def _build_context(self, issue: Issue) -> dict:
        """Gather context for Claude Code analysis."""
        context = {
            "issue": {
                "type": issue.issue_type.value,
                "component": issue.component,
                "severity": issue.severity.value,
                "message": issue.message,
                "occurrence_count": issue.occurrence_count,
            },
        }

        # Get recent logs for the component
        context["logs"] = await self._get_recent_logs(issue.component)

        # Get Docker status
        context["docker_status"] = await self._get_docker_status()

        return context

    async def _get_recent_logs(self, component: str, lines: int = 100) -> str:
        """Get recent logs for the component."""
        container_map = {
            "backend": "carboncraft_backend",
            "website": "carboncraft_website",
            "dashboard": "carboncraft_dashboard",
            "postgres": "carboncraft_postgres",
            "redis": "carboncraft_redis",
            "caddy": "carboncraft_caddy",
        }
        container = container_map.get(component, component)

        try:
            proc = await asyncio.create_subprocess_exec(
                "docker", "logs", "--tail", str(lines), container,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
            return stdout.decode("utf-8", errors="replace")[:5000]
        except Exception as e:
            return f"Failed to get logs: {e}"

    async def _get_docker_status(self) -> str:
        """Get current Docker container status."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker", "ps", "-a", "--format",
                "table {{.Names}}\t{{.Status}}\t{{.Ports}}",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
            return stdout.decode("utf-8", errors="replace")
        except Exception as e:
            return f"Failed to get Docker status: {e}"

    async def _build_prompt(self, issue: Issue, context: dict) -> str:
        """Build the prompt for Claude Code."""
        return f"""You are the CarbonCraft infrastructure watchdog. An automated health check has detected an issue that requires investigation and fixing.

## Issue Details
- **Type:** {issue.issue_type.value}
- **Component:** {issue.component}
- **Severity:** {issue.severity.value}
- **Message:** {issue.message}
- **Occurrences:** {issue.occurrence_count}

## Current Docker Status
```
{context.get('docker_status', 'unavailable')}
```

## Recent Logs ({issue.component})
```
{context.get('logs', 'unavailable')}
```

## Your Task
1. Analyze the issue and determine the root cause
2. If this is a configuration or code issue you can fix, make the necessary changes
3. If this requires a container restart, execute: `docker restart <container_name>`
4. If this requires database maintenance, connect and run necessary commands
5. After making fixes, verify the service is healthy
6. If you cannot fix the issue, explain what needs human intervention

## Important Rules
- DO NOT make changes that could cause data loss
- DO NOT modify .env files with secrets
- DO NOT stop or remove containers (restart only)
- DO NOT push to git without explicit approval
- Focus on quick fixes, not major refactoring
- Verify your fix worked before completing

## Expected Output
After your analysis and fix attempt, clearly state:
- What was the root cause?
- What action did you take?
- Was the fix successful?
- Does this need human intervention?

Begin your analysis and fix the issue."""

    async def _run_claude(self, prompt: str) -> str:
        """Run Claude Code CLI in headless mode."""
        cmd = [
            self.cli_path,
            "--print",  # Non-interactive mode
            "--output-format", "text",
            "--dangerously-skip-permissions",
            prompt,
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=self.work_dir,
        )

        stdout, _ = await asyncio.wait_for(
            proc.communicate(),
            timeout=self.timeout,
        )

        return stdout.decode("utf-8", errors="replace")

    def _evaluate_success(self, output: str, issue: Issue) -> bool:
        """
        Evaluate if Claude's fix was successful.

        Looks for success/failure indicators in the output.
        """
        if not output:
            return False

        output_lower = output.lower()

        # Explicit failure indicators
        failure_indicators = [
            "failed",
            "could not fix",
            "cannot fix",
            "unable to",
            "needs human",
            "manual intervention",
            "human intervention required",
            "escalate",
            "error occurred",
        ]

        for indicator in failure_indicators:
            if indicator in output_lower:
                return False

        # Success indicators
        success_indicators = [
            "successfully",
            "fixed",
            "resolved",
            "healthy",
            "completed",
            "fix was successful",
            "issue resolved",
            "service is healthy",
        ]

        for indicator in success_indicators:
            if indicator in output_lower:
                return True

        # If Claude restarted a container and it appears healthy, consider success
        if "restart" in output_lower and "running" in output_lower:
            return True

        # Default to false if uncertain
        return False
