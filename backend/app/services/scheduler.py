"""
CarbonCraft AI System - Scheduler Service

Manages scheduled tasks including:
- Weekly learning cycles (Sunday 2 AM IST)
- Automatic pattern extraction
- Prompt optimization checks

Uses APScheduler for reliable task scheduling with timezone support.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.jobstores.base import JobLookupError

from app.core.database import async_session_maker
from app.services.teacher_service import TeacherService
from app.services.training_metrics_service import TrainingMetricsService

logger = logging.getLogger(__name__)

# Global scheduler instance
scheduler: Optional[AsyncIOScheduler] = None


async def weekly_learning_cycle():
    """
    Run the weekly learning cycle.

    This task runs every Sunday at 2 AM IST and:
    1. Collects all pending conversations from the past week
    2. Summarizes them using Haiku (cheap)
    3. Analyzes them using Opus (best quality)
    4. Extracts and consolidates patterns
    5. Checks for drift
    6. Updates the Student prompt if needed
    """
    logger.info("Starting scheduled weekly learning cycle")

    try:
        async with async_session_maker() as session:
            teacher = TeacherService(session)
            cycle = await teacher.run_learning_cycle(cycle_type="weekly")

            logger.info(
                "Weekly learning cycle completed",
                cycle_number=cycle.cycle_number,
                conversations_analyzed=cycle.conversations_analyzed,
                patterns_discovered=cycle.new_patterns_discovered,
                prompt_updated=cycle.prompt_updated,
                cost_usd=cycle.total_cost_usd
            )

    except Exception as e:
        logger.error(f"Weekly learning cycle failed: {e}", exc_info=True)


async def daily_pattern_check():
    """
    Daily check for new patterns.

    Runs every day at 3 AM IST to:
    1. Check for any new analyzed conversations
    2. Extract patterns from new analyses
    3. Does NOT update the prompt (that's weekly)
    """
    logger.info("Starting daily pattern check")

    try:
        async with async_session_maker() as session:
            teacher = TeacherService(session)
            new_patterns = await teacher.extract_patterns_from_analyses()

            logger.info(
                "Daily pattern check completed",
                new_patterns_found=new_patterns
            )

    except Exception as e:
        logger.error(f"Daily pattern check failed: {e}", exc_info=True)


async def daily_metrics_collection():
    """
    Collect daily metrics for training analytics.

    Runs every day at midnight IST to:
    1. Collect conversation stats from the previous day
    2. Calculate conversion rates and trends
    3. Store in daily_metrics table for dashboard
    """
    logger.info("Starting daily metrics collection")

    try:
        async with async_session_maker() as session:
            metrics_service = TrainingMetricsService(session)

            # Collect yesterday's metrics (default behavior)
            metrics = await metrics_service.collect_daily_metrics()

            logger.info(
                "Daily metrics collected",
                date=metrics.date.isoformat() if metrics.date else None,
                conversations=metrics.total_conversations,
                converted=metrics.converted,
                conversion_rate=metrics.conversion_rate
            )

    except Exception as e:
        logger.error(f"Daily metrics collection failed: {e}", exc_info=True)


async def startup_metrics_backfill():
    """
    Backfill any missing metrics on startup.

    Called once at application startup to ensure
    we have metrics data for recent days.
    """
    logger.info("Running startup metrics backfill")

    try:
        async with async_session_maker() as session:
            metrics_service = TrainingMetricsService(session)

            # Backfill last 7 days to catch any gaps
            for i in range(1, 8):  # Last 7 days
                target_date = datetime.now() - timedelta(days=i)
                try:
                    await metrics_service.collect_daily_metrics(
                        target_date=target_date,
                        force_recalculate=False  # Don't overwrite existing
                    )
                except Exception as e:
                    logger.warning(f"Failed to backfill metrics for {target_date.date()}: {e}")

            logger.info("Startup metrics backfill completed")

    except Exception as e:
        logger.error(f"Startup metrics backfill failed: {e}", exc_info=True)


def start_scheduler():
    """
    Initialize and start the scheduler.

    Configures:
    - Weekly learning cycle: Sunday 2 AM IST (Saturday 8:30 PM UTC)
    - Daily pattern check: 3 AM IST (9:30 PM UTC previous day)
    - Daily metrics collection: Midnight IST
    - Startup metrics backfill: One-time on startup
    """
    global scheduler

    if scheduler is not None:
        logger.warning("Scheduler already running")
        return

    scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")

    # Weekly learning cycle - Sunday 2 AM IST
    scheduler.add_job(
        weekly_learning_cycle,
        CronTrigger(
            day_of_week='sun',
            hour=2,
            minute=0,
            timezone="Asia/Kolkata"
        ),
        id='weekly_learning_cycle',
        name='Weekly AI Learning Cycle',
        replace_existing=True,
        max_instances=1  # Ensure only one instance runs at a time
    )

    # Daily pattern check - 3 AM IST (only if not Sunday to avoid overlap)
    scheduler.add_job(
        daily_pattern_check,
        CronTrigger(
            day_of_week='mon,tue,wed,thu,fri,sat',
            hour=3,
            minute=0,
            timezone="Asia/Kolkata"
        ),
        id='daily_pattern_check',
        name='Daily Pattern Check',
        replace_existing=True,
        max_instances=1
    )

    # Daily metrics collection - Midnight IST (collects previous day's data)
    scheduler.add_job(
        daily_metrics_collection,
        CronTrigger(
            hour=0,
            minute=5,  # 5 minutes past midnight to ensure day has fully ended
            timezone="Asia/Kolkata"
        ),
        id='daily_metrics_collection',
        name='Daily Metrics Collection',
        replace_existing=True,
        max_instances=1
    )

    # Startup metrics backfill - Run once at startup (delayed by 30 seconds)
    scheduler.add_job(
        startup_metrics_backfill,
        'date',
        run_date=datetime.now().replace(microsecond=0) + timedelta(seconds=30),
        id='startup_metrics_backfill',
        name='Startup Metrics Backfill',
        replace_existing=True
    )

    scheduler.start()

    logger.info(
        "Scheduler started",
        jobs=[
            {"id": job.id, "name": job.name, "next_run": str(job.next_run_time)}
            for job in scheduler.get_jobs()
        ]
    )


def stop_scheduler():
    """Stop the scheduler gracefully"""
    global scheduler

    if scheduler is None:
        logger.warning("Scheduler not running")
        return

    scheduler.shutdown(wait=True)
    scheduler = None
    logger.info("Scheduler stopped")


def get_scheduler_status():
    """Get current scheduler status and job information"""
    global scheduler

    if scheduler is None:
        return {"running": False, "jobs": []}

    jobs = []
    for job in scheduler.get_jobs():
        jobs.append({
            "id": job.id,
            "name": job.name,
            "next_run_time": str(job.next_run_time) if job.next_run_time else None,
            "pending": job.pending
        })

    return {
        "running": scheduler.running,
        "jobs": jobs
    }


def trigger_learning_cycle_now():
    """
    Manually trigger a learning cycle immediately.

    Returns the job that was scheduled.
    """
    global scheduler

    if scheduler is None:
        logger.error("Scheduler not running, cannot trigger job")
        return None

    # Add a one-time job to run immediately
    job = scheduler.add_job(
        weekly_learning_cycle,
        'date',
        run_date=datetime.now(),
        id='manual_learning_cycle',
        name='Manual Learning Cycle',
        replace_existing=True
    )

    logger.info(f"Manual learning cycle triggered: {job.id}")
    return job


def pause_scheduler():
    """Pause all scheduled jobs"""
    global scheduler

    if scheduler is None:
        return

    scheduler.pause()
    logger.info("Scheduler paused")


def resume_scheduler():
    """Resume all scheduled jobs"""
    global scheduler

    if scheduler is None:
        return

    scheduler.resume()
    logger.info("Scheduler resumed")


def reschedule_learning_cycle(day_of_week: str = 'sun', hour: int = 2, minute: int = 0):
    """
    Reschedule the weekly learning cycle.

    Args:
        day_of_week: Day to run (mon, tue, wed, thu, fri, sat, sun)
        hour: Hour to run (0-23, IST)
        minute: Minute to run (0-59)
    """
    global scheduler

    if scheduler is None:
        logger.error("Scheduler not running")
        return

    try:
        scheduler.reschedule_job(
            'weekly_learning_cycle',
            trigger=CronTrigger(
                day_of_week=day_of_week,
                hour=hour,
                minute=minute,
                timezone="Asia/Kolkata"
            )
        )

        logger.info(
            f"Learning cycle rescheduled to {day_of_week} at {hour:02d}:{minute:02d} IST"
        )

    except JobLookupError:
        logger.error("Weekly learning cycle job not found")
