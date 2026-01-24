"""
Custom exceptions for Teacher AI infrastructure.

Following pattern from conversation_lock_service.py - custom exceptions with rich context.
"""
from typing import Optional
import uuid


class TeacherAIError(Exception):
    """Base exception for Teacher AI operations."""

    def __init__(
        self,
        message: str,
        conversation_id: Optional[uuid.UUID] = None,
        error_code: Optional[str] = None,
        retry_able: bool = False
    ):
        self.message = message
        self.conversation_id = conversation_id
        self.error_code = error_code
        self.retry_able = retry_able
        super().__init__(message)


class AnalysisTimeoutError(TeacherAIError):
    """Analysis operation exceeded timeout."""

    def __init__(self, conversation_id: uuid.UUID, timeout_seconds: int):
        super().__init__(
            f"Analysis timeout after {timeout_seconds}s",
            conversation_id=conversation_id,
            error_code="ANALYSIS_TIMEOUT",
            retry_able=True
        )
        self.timeout_seconds = timeout_seconds


class ClaudeCLIError(TeacherAIError):
    """Claude CLI subprocess failed."""

    def __init__(
        self,
        message: str,
        conversation_id: Optional[uuid.UUID] = None,
        stderr_output: Optional[str] = None,
        return_code: Optional[int] = None
    ):
        super().__init__(
            message,
            conversation_id=conversation_id,
            error_code="CLAUDE_CLI_ERROR",
            retry_able=True
        )
        self.stderr_output = stderr_output
        self.return_code = return_code


class DatabaseLockError(TeacherAIError):
    """Failed to acquire database lock on conversation."""

    def __init__(self, conversation_id: uuid.UUID, lock_holder: Optional[str] = None):
        super().__init__(
            f"Conversation {conversation_id} locked by {lock_holder or 'unknown'}",
            conversation_id=conversation_id,
            error_code="DATABASE_LOCK_ERROR",
            retry_able=False
        )


class JSONParseError(TeacherAIError):
    """Failed to parse JSON response from Claude CLI."""

    def __init__(
        self,
        conversation_id: uuid.UUID,
        raw_output: str,
        parse_error: str
    ):
        super().__init__(
            f"JSON parse failed: {parse_error}",
            conversation_id=conversation_id,
            error_code="JSON_PARSE_ERROR",
            retry_able=False
        )
        self.raw_output = raw_output[:500]  # First 500 chars for debugging
        self.parse_error = parse_error


class HTTPConnectionError(TeacherAIError):
    """HTTP connection to claude-agent failed."""

    def __init__(self, message: str, url: str, conversation_id: Optional[uuid.UUID] = None):
        super().__init__(
            f"HTTP connection failed to {url}: {message}",
            conversation_id=conversation_id,
            error_code="HTTP_CONNECTION_ERROR",
            retry_able=True
        )
        self.url = url
