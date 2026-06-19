"""
CarbonCraft - Scheduler Service

Runs scheduled maintenance tasks via APScheduler. The WhatsApp tool is a
manual-agent inbox with no AI automation, so the only scheduled job is the
daily data-retention cleanup of unbounded tables.

Run in a dedicated process via: python -m app.scheduler_runner
"""

import logging
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.database import async_session_maker
from app.services.data_retention_service import DataRetentionService

logger = logging.getLogger(__name__)

# Global scheduler instance
scheduler: Optional[AsyncIOScheduler] = None


async def daily_data_retention():
    """
    Delete old rows from unbounded tables to prevent disk growth.

    Runs daily at 4 AM IST. Policies (see DataRetentionService):
    - error_logs: 30 days
    - lead_score_history: 90 days
    - lead_score_alerts (actioned): 30 days
    - conversation_locks (expired): 1 day
    """
    logger.info("Starting daily data retention cleanup")
    try:
        async with async_session_maker() as db:
            service = DataRetentionService(db)
            results = await service.run_all()
            total = sum(results.values())
            logger.info(
                f"Data retention cleanup completed: {total} rows deleted",
                extra={"retention_results": results},
            )
    except Exception as e:
        logger.error(f"Data retention cleanup failed: {e}", exc_info=True)


def start_scheduler():
    """Initialize and start the scheduler (daily data retention only)."""
    global scheduler

    if scheduler is not None:
        logger.warning("Scheduler already running")
        return

    scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")

    # Daily data retention cleanup - 4 AM IST
    scheduler.add_job(
        daily_data_retention,
        CronTrigger(hour=4, minute=0, timezone="Asia/Kolkata"),
        id="daily_data_retention",
        name="Daily Data Retention Cleanup",
        replace_existing=True,
        max_instances=1,
    )

    scheduler.start()

    jobs_info = [
        {"id": job.id, "name": job.name, "next_run": str(job.next_run_time)}
        for job in scheduler.get_jobs()
    ]
    logger.info(f"Scheduler started with jobs: {jobs_info}")


def stop_scheduler():
    """Stop the scheduler gracefully."""
    global scheduler

    if scheduler is None:
        logger.warning("Scheduler not running")
        return

    scheduler.shutdown(wait=True)
    scheduler = None
    logger.info("Scheduler stopped")


def get_scheduler_status():
    """Get current scheduler status and job information."""
    global scheduler

    if scheduler is None:
        return {"running": False, "jobs": []}

    jobs = [
        {
            "id": job.id,
            "name": job.name,
            "next_run_time": str(job.next_run_time) if job.next_run_time else None,
            "pending": job.pending,
        }
        for job in scheduler.get_jobs()
    ]
    return {"running": scheduler.running, "jobs": jobs}
