"""
CarbonCraft AI System - Retry Queue Service

Manages the analysis retry queue for failed conversation analyses.
Part of the unified training pipeline.

Usage:
    async with async_session_maker() as db:
        service = RetryQueueService(db)

        # Enqueue a failed analysis
        await service.enqueue_failed(conversation_id, error)

        # Get items ready for retry
        items = await service.get_ready_for_retry(batch_size=10)

        # Mark success/failure
        await service.mark_succeeded(conversation_id)
        await service.mark_failed(conversation_id, error)
"""

import uuid
from datetime import datetime
from typing import List, Optional

import structlog
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis_retry_queue import AnalysisRetryQueue, RetryStatus
from app.models.training import TrainingConversation, AnalysisStatus

logger = structlog.get_logger(__name__)


class RetryQueueService:
    """
    Service for managing the analysis retry queue.

    Provides methods for:
    - Enqueuing failed analyses
    - Retrieving items ready for retry
    - Marking items as succeeded/failed
    - Cleanup and statistics
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize retry queue service.

        Args:
            db: Async database session
        """
        self.db = db

    async def enqueue_failed(
        self,
        conversation_id: uuid.UUID,
        error: Exception,
        max_retries: int = 3,
        base_delay_seconds: int = 60
    ) -> Optional[AnalysisRetryQueue]:
        """
        Enqueue a failed analysis for retry.

        If already in queue, updates error info and schedules next retry.
        If max retries exhausted, marks as exhausted.

        Args:
            conversation_id: UUID of the conversation
            error: Exception that caused failure
            max_retries: Maximum retry attempts
            base_delay_seconds: Base delay for exponential backoff

        Returns:
            AnalysisRetryQueue entry or None if exhausted
        """
        error_type = type(error).__name__
        error_message = str(error)

        # Check if already in queue
        result = await self.db.execute(
            select(AnalysisRetryQueue).where(
                AnalysisRetryQueue.conversation_id == conversation_id
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            # Update existing entry
            existing.mark_attempt(error_type, error_message)
            await self.db.commit()

            if existing.status == RetryStatus.EXHAUSTED.value:
                logger.warning(
                    "Retry exhausted",
                    conversation_id=str(conversation_id),
                    total_retries=existing.retry_count,
                    last_error=error_type
                )
                # Mark conversation as failed
                await self._mark_conversation_failed(conversation_id)
                return None

            logger.info(
                "Retry scheduled",
                conversation_id=str(conversation_id),
                retry_count=existing.retry_count,
                next_retry_at=existing.next_retry_at.isoformat()
            )
            return existing

        # Create new queue entry
        entry = AnalysisRetryQueue(
            conversation_id=conversation_id,
            max_retries=max_retries,
            base_delay_seconds=base_delay_seconds,
            last_error_type=error_type,
            last_error_message=error_message[:2000] if error_message else None,
            status=RetryStatus.PENDING.value,
            next_retry_at=datetime.utcnow()  # Will be calculated on first retry
        )
        entry.next_retry_at = entry.calculate_next_retry()

        self.db.add(entry)
        await self.db.commit()

        logger.info(
            "Enqueued for retry",
            conversation_id=str(conversation_id),
            next_retry_at=entry.next_retry_at.isoformat()
        )

        return entry

    async def get_ready_for_retry(
        self,
        batch_size: int = 10
    ) -> List[AnalysisRetryQueue]:
        """
        Get entries ready for retry with row-level locking.

        Returns pending entries where next_retry_at <= now.
        Uses FOR UPDATE SKIP LOCKED to prevent concurrent pickup.

        Args:
            batch_size: Maximum entries to return

        Returns:
            List of queue entries ready for retry
        """
        now = datetime.utcnow()

        # Use FOR UPDATE SKIP LOCKED to atomically claim entries
        # SKIP LOCKED ensures other workers don't block waiting - they just skip
        result = await self.db.execute(
            select(AnalysisRetryQueue)
            .where(
                and_(
                    AnalysisRetryQueue.status == RetryStatus.PENDING.value,
                    AnalysisRetryQueue.next_retry_at <= now
                )
            )
            .order_by(AnalysisRetryQueue.next_retry_at)
            .limit(batch_size)
            .with_for_update(skip_locked=True)  # Prevents race conditions
        )
        entries = list(result.scalars().all())

        # Mark as processing (already locked, safe to update)
        for entry in entries:
            entry.mark_processing()

        await self.db.commit()

        if entries:
            logger.info(
                "Retrieved retry queue entries (with lock)",
                count=len(entries),
                batch_size=batch_size
            )

        return entries

    async def mark_succeeded(
        self,
        conversation_id: uuid.UUID
    ) -> bool:
        """
        Mark a retry as succeeded.

        Args:
            conversation_id: UUID of the conversation

        Returns:
            True if entry found and updated, False otherwise
        """
        result = await self.db.execute(
            select(AnalysisRetryQueue).where(
                AnalysisRetryQueue.conversation_id == conversation_id
            )
        )
        entry = result.scalar_one_or_none()

        if not entry:
            return False

        entry.mark_succeeded()
        await self.db.commit()

        logger.info(
            "Retry succeeded",
            conversation_id=str(conversation_id),
            total_attempts=entry.retry_count + 1
        )

        return True

    async def mark_failed(
        self,
        conversation_id: uuid.UUID,
        error: Exception
    ) -> Optional[AnalysisRetryQueue]:
        """
        Mark a retry attempt as failed.

        Updates error info and schedules next retry or marks exhausted.

        Args:
            conversation_id: UUID of the conversation
            error: Exception that caused failure

        Returns:
            Updated queue entry or None if not found
        """
        result = await self.db.execute(
            select(AnalysisRetryQueue).where(
                AnalysisRetryQueue.conversation_id == conversation_id
            )
        )
        entry = result.scalar_one_or_none()

        if not entry:
            return None

        error_type = type(error).__name__
        error_message = str(error)

        entry.mark_attempt(error_type, error_message)
        await self.db.commit()

        if entry.status == RetryStatus.EXHAUSTED.value:
            logger.warning(
                "Retry exhausted after failure",
                conversation_id=str(conversation_id),
                total_retries=entry.retry_count,
                last_error=error_type
            )
            # Mark conversation as failed
            await self._mark_conversation_failed(conversation_id)
        else:
            logger.info(
                "Retry rescheduled after failure",
                conversation_id=str(conversation_id),
                retry_count=entry.retry_count,
                next_retry_at=entry.next_retry_at.isoformat()
            )

        return entry

    async def get_queue_stats(self) -> dict:
        """
        Get statistics about the retry queue.

        Returns:
            Dict with counts by status and other metrics
        """
        from sqlalchemy import func

        # Count by status
        status_counts = {}
        for status in RetryStatus:
            result = await self.db.execute(
                select(func.count(AnalysisRetryQueue.id)).where(
                    AnalysisRetryQueue.status == status.value
                )
            )
            status_counts[status.value] = result.scalar() or 0

        # Count ready for retry
        now = datetime.utcnow()
        result = await self.db.execute(
            select(func.count(AnalysisRetryQueue.id)).where(
                and_(
                    AnalysisRetryQueue.status == RetryStatus.PENDING.value,
                    AnalysisRetryQueue.next_retry_at <= now
                )
            )
        )
        ready_count = result.scalar() or 0

        return {
            "by_status": status_counts,
            "ready_for_retry": ready_count,
            "total": sum(status_counts.values())
        }

    async def cleanup_old_entries(
        self,
        days_old: int = 30
    ) -> int:
        """
        Remove old succeeded/exhausted entries.

        Args:
            days_old: Remove entries older than this many days

        Returns:
            Number of entries removed
        """
        from datetime import timedelta
        from sqlalchemy import delete

        cutoff = datetime.utcnow() - timedelta(days=days_old)

        result = await self.db.execute(
            delete(AnalysisRetryQueue).where(
                and_(
                    AnalysisRetryQueue.status.in_([
                        RetryStatus.SUCCEEDED.value,
                        RetryStatus.EXHAUSTED.value
                    ]),
                    AnalysisRetryQueue.created_at < cutoff
                )
            )
        )
        await self.db.commit()

        deleted = result.rowcount
        if deleted:
            logger.info(
                "Cleaned up old retry queue entries",
                deleted=deleted,
                days_old=days_old
            )

        return deleted

    async def reset_stuck_processing(
        self,
        timeout_minutes: int = 30
    ) -> int:
        """
        Reset entries stuck in PROCESSING status.

        If an entry has been PROCESSING for too long, reset to PENDING.

        Args:
            timeout_minutes: Consider stuck if processing longer than this

        Returns:
            Number of entries reset
        """
        from datetime import timedelta

        cutoff = datetime.utcnow() - timedelta(minutes=timeout_minutes)

        result = await self.db.execute(
            select(AnalysisRetryQueue).where(
                and_(
                    AnalysisRetryQueue.status == RetryStatus.PROCESSING.value,
                    AnalysisRetryQueue.last_attempted_at < cutoff
                )
            )
        )
        stuck_entries = list(result.scalars().all())

        for entry in stuck_entries:
            entry.status = RetryStatus.PENDING.value
            entry.next_retry_at = datetime.utcnow()

        await self.db.commit()

        if stuck_entries:
            logger.warning(
                "Reset stuck processing entries",
                count=len(stuck_entries),
                timeout_minutes=timeout_minutes
            )

        return len(stuck_entries)

    async def _mark_conversation_failed(
        self,
        conversation_id: uuid.UUID
    ) -> None:
        """Mark the training conversation as failed."""
        result = await self.db.execute(
            select(TrainingConversation).where(
                TrainingConversation.id == conversation_id
            )
        )
        conv = result.scalar_one_or_none()

        if conv:
            conv.analysis_status = AnalysisStatus.FAILED
            await self.db.commit()
