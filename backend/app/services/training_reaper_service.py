"""
CarbonCraft AI System - Training Reaper Service

Detects and resets stuck PROCESSING conversations based on heartbeat timeout.
This service runs periodically (every 5 minutes) to ensure no rows get stuck
in PROCESSING state forever when a worker dies or times out.

Root cause fix: Conversations can get stuck in PROCESSING state if:
1. Worker process crashes
2. Claude CLI times out (>15 minutes)
3. Database connection drops during analysis
4. Container restarts mid-processing

The reaper resets these rows to PENDING so they can be retried.
"""

import logging
from datetime import datetime, timedelta
from typing import List, Optional
from uuid import UUID

from sqlalchemy import text, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.training import AnalysisStatus, TrainingConversation

logger = logging.getLogger(__name__)


class TrainingReaperService:
    """
    Reaper service that detects and resets stuck PROCESSING conversations.

    Design principles:
    - Heartbeat-based detection (not wall-clock time)
    - Configurable threshold (default: 15 minutes, matches ULTRATHINK timeout)
    - Atomic reset operation (no race conditions)
    - Detailed logging for observability
    """

    # Default threshold: 15 minutes (matches Claude CLI ULTRATHINK timeout of 900s)
    # If a worker is alive, it should heartbeat every 30 seconds
    DEFAULT_STUCK_THRESHOLD_SECONDS = 900

    def __init__(self, stuck_threshold_seconds: int = None):
        """
        Initialize the reaper service.

        Args:
            stuck_threshold_seconds: Time in seconds before a PROCESSING row
                                     is considered stuck. Default: 900 (15 min)
        """
        self.stuck_threshold_seconds = (
            stuck_threshold_seconds or self.DEFAULT_STUCK_THRESHOLD_SECONDS
        )

    async def reset_stuck_processing(self, db: AsyncSession) -> int:
        """
        Reset conversations stuck in PROCESSING state beyond the threshold.

        Rows are considered stuck if:
        1. analysis_status = 'PROCESSING'
        2. last_heartbeat_at is NULL OR older than threshold

        Reset action:
        - Sets analysis_status back to 'PENDING'
        - Clears processing_started_at, last_heartbeat_at, processing_worker_id

        Returns:
            Number of conversations reset
        """
        cutoff = datetime.utcnow() - timedelta(seconds=self.stuck_threshold_seconds)

        # Use raw SQL for atomic UPDATE with RETURNING
        # This avoids race conditions between SELECT and UPDATE
        # IMPORTANT: Use UPPERCASE to match PostgreSQL enum values
        result = await db.execute(text('''
            UPDATE training_conversations
            SET analysis_status = 'PENDING',
                processing_started_at = NULL,
                last_heartbeat_at = NULL,
                processing_worker_id = NULL
            WHERE analysis_status = 'PROCESSING'
              AND (last_heartbeat_at IS NULL OR last_heartbeat_at < :cutoff)
            RETURNING id, processing_worker_id, processing_started_at
        '''), {'cutoff': cutoff})

        reset_rows = result.fetchall()
        await db.commit()

        reset_count = len(reset_rows)

        if reset_count > 0:
            # Log details of reset conversations for debugging
            worker_ids = set(row[1] for row in reset_rows if row[1])
            oldest_start = min((row[2] for row in reset_rows if row[2]), default=None)

            logger.warning(
                f"Reset {reset_count} stuck PROCESSING conversations",
                extra={
                    "reset_count": reset_count,
                    "affected_workers": list(worker_ids),
                    "oldest_processing_start": oldest_start.isoformat() if oldest_start else None,
                    "threshold_seconds": self.stuck_threshold_seconds,
                }
            )
        else:
            logger.debug("No stuck PROCESSING conversations found")

        return reset_count

    async def get_stuck_processing_count(self, db: AsyncSession) -> int:
        """
        Get count of conversations currently stuck in PROCESSING.

        Useful for monitoring/metrics without taking action.

        Returns:
            Number of stuck PROCESSING conversations
        """
        cutoff = datetime.utcnow() - timedelta(seconds=self.stuck_threshold_seconds)

        # IMPORTANT: Use UPPERCASE to match PostgreSQL enum values
        result = await db.execute(text('''
            SELECT COUNT(*) FROM training_conversations
            WHERE analysis_status = 'PROCESSING'
              AND (last_heartbeat_at IS NULL OR last_heartbeat_at < :cutoff)
        '''), {'cutoff': cutoff})

        return result.scalar() or 0

    async def get_processing_stats(self, db: AsyncSession) -> dict:
        """
        Get detailed statistics about PROCESSING conversations.

        Returns:
            Dictionary with:
            - total_processing: Total in PROCESSING state
            - stuck_count: Count considered stuck (no recent heartbeat)
            - healthy_count: Count with recent heartbeat
            - workers: List of worker IDs currently processing
        """
        cutoff = datetime.utcnow() - timedelta(seconds=self.stuck_threshold_seconds)

        # IMPORTANT: Use UPPERCASE to match PostgreSQL enum values
        result = await db.execute(text('''
            SELECT
                COUNT(*) FILTER (WHERE analysis_status = 'PROCESSING') as total_processing,
                COUNT(*) FILTER (
                    WHERE analysis_status = 'PROCESSING'
                    AND (last_heartbeat_at IS NULL OR last_heartbeat_at < :cutoff)
                ) as stuck_count,
                COUNT(*) FILTER (
                    WHERE analysis_status = 'PROCESSING'
                    AND last_heartbeat_at >= :cutoff
                ) as healthy_count,
                ARRAY_AGG(DISTINCT processing_worker_id) FILTER (
                    WHERE analysis_status = 'PROCESSING'
                    AND processing_worker_id IS NOT NULL
                ) as workers
            FROM training_conversations
        '''), {'cutoff': cutoff})

        row = result.fetchone()

        return {
            "total_processing": row[0] or 0,
            "stuck_count": row[1] or 0,
            "healthy_count": row[2] or 0,
            "workers": [w for w in (row[3] or []) if w],  # Filter None values
            "threshold_seconds": self.stuck_threshold_seconds,
        }
