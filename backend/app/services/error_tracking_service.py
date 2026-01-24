"""
Error tracking and aggregation service.

Stores detailed error context in database for analysis and debugging.
"""
import uuid
from datetime import datetime
from typing import Optional
import traceback

import structlog
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.error_log import ErrorLog
from app.services.exceptions import TeacherAIError

logger = structlog.get_logger(__name__)


class ErrorTrackingService:
    """Service for logging and aggregating errors in Teacher AI operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def log_error(
        self,
        error: Exception,
        conversation_id: Optional[uuid.UUID] = None,
        operation: str = "unknown",
        correlation_id: Optional[str] = None,
        additional_context: Optional[dict] = None
    ) -> ErrorLog:
        """
        Log an error to database and structured logs.

        Args:
            error: The exception that occurred
            conversation_id: UUID of conversation being processed
            operation: Name of operation (e.g., "analyze_conversation")
            correlation_id: Unique ID for tracking related operations
            additional_context: Extra debugging info

        Returns:
            ErrorLog database record
        """
        # Extract error details
        error_type = type(error).__name__
        error_message = str(error)
        error_traceback = traceback.format_exc()

        # Check if retryable
        retry_able = getattr(error, "retry_able", False)
        error_code = getattr(error, "error_code", None)

        # Create error log record
        error_log = ErrorLog(
            conversation_id=conversation_id,
            operation=operation,
            error_type=error_type,
            error_code=error_code,
            error_message=error_message[:1000],  # Limit message length
            error_traceback=error_traceback,
            retry_able=retry_able,
            correlation_id=correlation_id,
            context_data=additional_context or {},
            occurred_at=datetime.utcnow()
        )

        self.db.add(error_log)
        await self.db.commit()

        # Structured logging with full context
        logger.error(
            "Teacher AI error occurred",
            error_type=error_type,
            error_code=error_code,
            error_message=error_message,
            conversation_id=str(conversation_id) if conversation_id else None,
            operation=operation,
            correlation_id=correlation_id,
            retry_able=retry_able,
            **(additional_context or {})
        )

        return error_log

    async def get_error_stats(
        self,
        operation: Optional[str] = None,
        hours: int = 24
    ) -> dict:
        """
        Get error statistics for monitoring.

        Args:
            operation: Filter by operation name
            hours: Time window in hours

        Returns:
            Dictionary with error counts by type
        """
        from datetime import timedelta

        cutoff = datetime.utcnow() - timedelta(hours=hours)

        # Build query
        query = select(ErrorLog).where(ErrorLog.occurred_at >= cutoff)
        if operation:
            query = query.where(ErrorLog.operation == operation)

        result = await self.db.execute(query)
        errors = result.scalars().all()

        # Aggregate statistics
        total_errors = len(errors)
        by_type = {}
        retryable_count = 0
        permanent_count = 0

        for error in errors:
            by_type[error.error_type] = by_type.get(error.error_type, 0) + 1
            if error.retry_able:
                retryable_count += 1
            else:
                permanent_count += 1

        return {
            "time_window_hours": hours,
            "total_errors": total_errors,
            "retryable_errors": retryable_count,
            "permanent_errors": permanent_count,
            "errors_by_type": by_type,
            "most_common_error": max(by_type.items(), key=lambda x: x[1])[0] if by_type else None
        }
