"""
CarbonCraft AI System - Durable Training Worker

A dedicated worker process for processing training conversations durably.
Uses SELECT ... FOR UPDATE SKIP LOCKED for safe concurrent processing.

Key features:
1. Heartbeat-based liveness detection (updates every 30 seconds)
2. Atomic claim with FOR UPDATE SKIP LOCKED (no race conditions)
3. Graceful shutdown handling (finishes current work before stopping)
4. Automatic retry via reaper (if worker dies, row is reset to PENDING)

This worker should run in a separate container from the main backend.
Run with: python -m app.workers.training_worker
"""

import asyncio
import json
import logging
import os
import signal
import uuid as uuid_module
from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Configure logging before imports
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class TrainingWorker:
    """
    Durable worker that processes training conversations one at a time.

    Uses SELECT ... FOR UPDATE SKIP LOCKED for safe concurrent processing.
    Multiple workers can run in parallel - each claims different rows.
    """

    # How often to send heartbeat (seconds)
    HEARTBEAT_INTERVAL = 30

    # How long to wait when no work is available (seconds)
    IDLE_WAIT = 5

    def __init__(self, worker_id: str = None):
        """
        Initialize the training worker.

        Args:
            worker_id: Unique identifier for this worker. Auto-generated if not provided.
        """
        self.worker_id = worker_id or f"worker-{uuid_module.uuid4().hex[:8]}"
        self.running = True
        self.current_conversation_id: Optional[UUID] = None
        self._heartbeat_task: Optional[asyncio.Task] = None

    async def claim_conversation(self, db: AsyncSession) -> Optional[UUID]:
        """
        Atomically claim one PENDING conversation for processing.

        Uses FOR UPDATE SKIP LOCKED to:
        1. Prevent multiple workers from claiming the same row
        2. Skip rows already locked by other workers (no blocking)
        3. Ensure at-most-once processing per worker

        Returns:
            UUID of claimed conversation, or None if no work available
        """
        result = await db.execute(text('''
            UPDATE training_conversations
            SET analysis_status = 'PROCESSING',
                processing_started_at = NOW(),
                last_heartbeat_at = NOW(),
                processing_worker_id = :worker_id
            WHERE id = (
                SELECT id FROM training_conversations
                WHERE analysis_status = 'PENDING'
                ORDER BY created_at ASC
                LIMIT 1
                FOR UPDATE SKIP LOCKED
            )
            RETURNING id
        '''), {'worker_id': self.worker_id})

        row = result.fetchone()
        await db.commit()
        return row[0] if row else None

    async def update_heartbeat(self, db: AsyncSession, conv_id: UUID):
        """
        Update heartbeat to signal we're still alive.

        Called every HEARTBEAT_INTERVAL seconds while processing.
        The reaper uses this to detect dead workers.
        """
        await db.execute(text('''
            UPDATE training_conversations
            SET last_heartbeat_at = NOW()
            WHERE id = :id AND processing_worker_id = :worker_id
        '''), {'id': conv_id, 'worker_id': self.worker_id})
        await db.commit()

    async def mark_completed(self, db: AsyncSession, conv_id: UUID, success: bool):
        """
        Mark a conversation as COMPLETED or FAILED.

        Clears the processing metadata after completion.
        """
        # Use UPPERCASE to match PostgreSQL enum values
        status = 'COMPLETED' if success else 'FAILED'
        await db.execute(text('''
            UPDATE training_conversations
            SET analysis_status = :status,
                analyzed_at = NOW(),
                processing_started_at = NULL,
                last_heartbeat_at = NULL,
                processing_worker_id = NULL
            WHERE id = :id AND processing_worker_id = :worker_id
        '''), {'id': conv_id, 'status': status, 'worker_id': self.worker_id})
        await db.commit()

    async def _heartbeat_loop(self, conv_id: UUID):
        """
        Send heartbeat every HEARTBEAT_INTERVAL seconds.

        Runs as a background task while processing a conversation.
        Uses its own database session to avoid sharing session with analysis.
        """
        # Import here to avoid circular imports
        from app.core.database import async_session_maker

        try:
            while True:
                await asyncio.sleep(self.HEARTBEAT_INTERVAL)
                logger.debug(f"Heartbeat for conversation {conv_id}")
                # Use separate session for heartbeat to avoid session sharing issues
                async with async_session_maker() as heartbeat_db:
                    await self.update_heartbeat(heartbeat_db, conv_id)
        except asyncio.CancelledError:
            logger.debug(f"Heartbeat task cancelled for conversation {conv_id}")
            raise

    async def process_one(self, db: AsyncSession, conv_id: UUID) -> bool:
        """
        Process a single conversation with heartbeat updates.

        Wraps the TeacherAIService.analyze_claimed_conversation call with:
        1. Background heartbeat task (uses separate session)
        2. Proper cleanup on success/failure
        3. Error tracking integration
        4. Retry queue for transient errors

        Uses analyze_claimed_conversation() instead of analyze_conversation()
        because the worker has already set analysis_status='PROCESSING' in
        claim_conversation(). The regular analyze_conversation() would reject
        rows already in PROCESSING status.

        Returns:
            True if analysis succeeded, False otherwise
        """
        # Import here to avoid circular imports
        from app.services.teacher_ai_service import TeacherAIService
        from app.services.exceptions import ClaudeCLIError, HTTPConnectionError, AnalysisTimeoutError

        # Retryable errors - these may succeed on retry
        RETRYABLE_ERRORS = (ClaudeCLIError, HTTPConnectionError, AnalysisTimeoutError)

        # Start heartbeat task (uses its own session)
        self._heartbeat_task = asyncio.create_task(
            self._heartbeat_loop(conv_id)
        )

        try:
            teacher = TeacherAIService(db)
            # Use analyze_claimed_conversation() which:
            # - Skips the PROCESSING status check (we already set it)
            # - Verifies worker_id matches (prevents cross-worker interference)
            # - Proceeds directly to analysis
            analysis = await teacher.analyze_claimed_conversation(
                conv_id,
                self.worker_id
            )
            return analysis is not None

        except RETRYABLE_ERRORS as e:
            # Transient errors - may be enqueued for retry
            logger.warning(
                f"Transient error for {conv_id}, may retry: {type(e).__name__}: {e}",
                exc_info=False
            )
            # Try to log to error tracking service
            await self._log_error_to_db(db, conv_id, e, is_retryable=True)
            return False

        except Exception as e:
            # Permanent failure - log with full context
            logger.error(
                f"Permanent failure for {conv_id}: {type(e).__name__}: {e}",
                exc_info=True
            )
            # Log to error tracking service
            await self._log_error_to_db(db, conv_id, e, is_retryable=False)
            return False

        finally:
            # Cancel heartbeat task
            if self._heartbeat_task:
                self._heartbeat_task.cancel()
                try:
                    await self._heartbeat_task
                except asyncio.CancelledError:
                    pass
                self._heartbeat_task = None

    async def _log_error_to_db(
        self,
        db: AsyncSession,
        conv_id: UUID,
        error: Exception,
        is_retryable: bool
    ):
        """
        Log error to error_logs table for monitoring and debugging.

        Uses a fresh session to avoid transaction conflicts.
        """
        try:
            from app.core.database import async_session_maker

            async with async_session_maker() as error_db:
                await error_db.execute(text('''
                    INSERT INTO error_logs (
                        id, error_type, error_message, context, occurred_at
                    ) VALUES (
                        gen_random_uuid(),
                        :error_type,
                        :error_message,
                        :context::jsonb,
                        NOW()
                    )
                '''), {
                    'error_type': type(error).__name__,
                    'error_message': str(error)[:2000],  # Truncate long messages
                    'context': json.dumps({
                        'conversation_id': str(conv_id),
                        'worker_id': self.worker_id,
                        'operation': 'analyze_conversation',
                        'is_retryable': is_retryable,
                    })
                })
                await error_db.commit()
        except Exception as log_error:
            # Don't fail the main operation if logging fails
            logger.warning(f"Failed to log error to DB: {log_error}")

    async def run(self):
        """
        Main worker loop - process until stopped.

        Gracefully handles shutdown signals to finish current work.
        """
        # Import database session maker
        from app.core.database import async_session_maker

        logger.info(f"Training worker {self.worker_id} started")

        while self.running:
            try:
                async with async_session_maker() as db:
                    # Claim a conversation
                    conv_id = await self.claim_conversation(db)

                    if conv_id is None:
                        # No work available, wait before checking again
                        await asyncio.sleep(self.IDLE_WAIT)
                        continue

                    self.current_conversation_id = conv_id
                    logger.info(f"Processing conversation {conv_id}")

                    try:
                        success = await self.process_one(db, conv_id)
                        await self.mark_completed(db, conv_id, success)

                        if success:
                            logger.info(f"Completed analysis for {conv_id}")
                        else:
                            logger.warning(f"Failed analysis for {conv_id}")

                    except Exception as e:
                        logger.error(f"Unexpected error processing {conv_id}: {e}", exc_info=True)
                        # Don't mark as failed - let the reaper handle it
                        # This allows for retry if the error is transient

                    self.current_conversation_id = None

            except Exception as e:
                logger.error(f"Worker loop error: {e}", exc_info=True)
                await asyncio.sleep(self.IDLE_WAIT)

        logger.info(f"Training worker {self.worker_id} stopped")

    def stop(self):
        """Signal the worker to stop after current work completes."""
        logger.info(f"Stopping worker {self.worker_id}...")
        self.running = False


async def main():
    """Entry point for running the worker as a standalone process."""
    worker = TrainingWorker()

    # Handle shutdown signals
    loop = asyncio.get_event_loop()

    def shutdown(signum, frame):
        logger.info(f"Received signal {signum}, shutting down...")
        worker.stop()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
