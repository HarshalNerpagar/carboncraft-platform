"""
Data Retention Service

Automated cleanup of tables that grow without bounds.
Runs daily at 4:00 AM IST via the scheduler.

Retention policies:
- conversation_scratchpads: 30 days (extended thinking traces)
- error_logs: 30 days (debugging value diminishes rapidly)
- lead_score_history: 90 days (analytics, summary on Customer model)
- lead_score_alerts (resolved): 30 days (already actioned)
- conversation_locks (expired): 1 day (transient locks)
- analysis_retry_queue (terminal): 30 days (succeeded/exhausted entries)
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation_scratchpad import ConversationScratchpad
from app.models.error_log import ErrorLog
from app.models.lead_score import LeadScoreHistory, LeadScoreAlert
from app.models.conversation_lock import ConversationLock
from app.models.analysis_retry_queue import AnalysisRetryQueue, RetryStatus

logger = logging.getLogger(__name__)


class DataRetentionService:
    """Enforces data retention policies by deleting old rows."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def run_all(self) -> dict:
        """Run all retention policies. Returns a summary of rows deleted."""
        results = {}

        results["conversation_scratchpads"] = await self.cleanup_scratchpads(days=30)
        results["error_logs"] = await self.cleanup_error_logs(days=30)
        results["lead_score_history"] = await self.cleanup_lead_score_history(days=90)
        results["lead_score_alerts"] = await self.cleanup_lead_score_alerts(days=30)
        results["conversation_locks"] = await self.cleanup_expired_locks(days=1)
        results["analysis_retry_queue"] = await self.cleanup_retry_queue(days=30)

        await self.db.commit()

        total = sum(results.values())
        logger.info(
            f"Data retention cleanup complete: {total} total rows deleted",
            extra={"retention_results": results},
        )
        return results

    async def cleanup_scratchpads(self, days: int) -> int:
        """Delete conversation scratchpads older than `days`."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        result = await self.db.execute(
            delete(ConversationScratchpad).where(
                ConversationScratchpad.created_at < cutoff
            )
        )
        count = result.rowcount
        if count > 0:
            logger.info(f"Deleted {count} conversation_scratchpads older than {days} days")
        return count

    async def cleanup_error_logs(self, days: int) -> int:
        """Delete error logs older than `days`."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        result = await self.db.execute(
            delete(ErrorLog).where(ErrorLog.occurred_at < cutoff)
        )
        count = result.rowcount
        if count > 0:
            logger.info(f"Deleted {count} error_logs older than {days} days")
        return count

    async def cleanup_lead_score_history(self, days: int) -> int:
        """Delete lead score history entries older than `days`."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        result = await self.db.execute(
            delete(LeadScoreHistory).where(LeadScoreHistory.created_at < cutoff)
        )
        count = result.rowcount
        if count > 0:
            logger.info(f"Deleted {count} lead_score_history entries older than {days} days")
        return count

    async def cleanup_lead_score_alerts(self, days: int) -> int:
        """Delete resolved/actioned lead score alerts older than `days`."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        result = await self.db.execute(
            delete(LeadScoreAlert).where(
                and_(
                    LeadScoreAlert.is_actioned.is_(True),
                    LeadScoreAlert.created_at < cutoff,
                )
            )
        )
        count = result.rowcount
        if count > 0:
            logger.info(f"Deleted {count} actioned lead_score_alerts older than {days} days")
        return count

    async def cleanup_expired_locks(self, days: int) -> int:
        """Delete expired conversation locks older than `days`."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        result = await self.db.execute(
            delete(ConversationLock).where(ConversationLock.expires_at < cutoff)
        )
        count = result.rowcount
        if count > 0:
            logger.info(f"Deleted {count} expired conversation_locks older than {days} days")
        return count

    async def cleanup_retry_queue(self, days: int) -> int:
        """Delete terminal (SUCCEEDED/EXHAUSTED) retry queue entries older than `days`."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        result = await self.db.execute(
            delete(AnalysisRetryQueue).where(
                and_(
                    AnalysisRetryQueue.status.in_([
                        RetryStatus.SUCCEEDED,
                        RetryStatus.EXHAUSTED,
                    ]),
                    AnalysisRetryQueue.created_at < cutoff,
                )
            )
        )
        count = result.rowcount
        if count > 0:
            logger.info(f"Deleted {count} terminal analysis_retry_queue entries older than {days} days")
        return count
