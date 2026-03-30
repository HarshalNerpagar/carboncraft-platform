"""
CarbonCraft AI System - Scheduler Service

Manages scheduled tasks including:
- Weekly learning cycles (Sunday 2 AM IST) - uses unified orchestrator
- Daily pattern extraction - uses unified orchestrator
- Daily metrics collection

Uses APScheduler for reliable task scheduling with timezone support.
All learning tasks now use the unified training_orchestrator pipeline.
"""

import asyncio
import logging
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.jobstores.base import JobLookupError

from app.core.database import async_session_maker
from app.services.training_metrics_service import TrainingMetricsService
from app.services.training_reaper_service import TrainingReaperService
from app.services.data_retention_service import DataRetentionService

logger = logging.getLogger(__name__)

# Path to orchestrator script
ORCHESTRATOR_PATH = Path(__file__).parent.parent.parent / "scripts" / "training_orchestrator.py"

# Global scheduler instance
scheduler: Optional[AsyncIOScheduler] = None


async def weekly_learning_cycle():
    """
    Run the weekly learning cycle using the unified orchestrator.

    This task runs every Sunday at 2 AM IST and uses the unified
    training_orchestrator.py which provides:
    - Full coverage (paginated pattern extraction)
    - Window-based conversion attribution
    - Automatic retry queue for failed analyses
    - Comprehensive observability metrics

    $0 API cost (CLI-based via claude-agent proxy).
    """
    logger.info("Starting scheduled weekly learning cycle (unified orchestrator)")

    try:
        # Import orchestrator functions dynamically to avoid circular imports
        sys.path.insert(0, str(ORCHESTRATOR_PATH.parent))
        from scripts.training_orchestrator import (
            sync_conversations,
            analyze_conversations,
            process_retry_queue,
            extract_patterns_paginated,
            optimize_prompt,
            record_learning_cycle,
        )

        async with async_session_maker() as db:
            # Step 1: Sync last 7 days
            conversations, sync_metrics = await sync_conversations(db, days_back=7, dry_run=False)
            logger.info(f"Synced {sync_metrics['total']} conversations")

            # Step 2: Analyze conversations with retry queue
            analyses, analysis_metrics = await analyze_conversations(
                db, conversations, max_retries=3, dry_run=False
            )
            logger.info(f"Analyzed {analysis_metrics['succeeded']}/{analysis_metrics['total']} conversations")

            # Step 3: Process retry queue
            retry_metrics = await process_retry_queue(db, batch_size=10, dry_run=False)
            logger.info(f"Retry queue: {retry_metrics['succeeded']} succeeded")

            # Step 4: Extract patterns (paginated - full coverage)
            pattern_metrics = await extract_patterns_paginated(db, dry_run=False)
            logger.info(f"Extracted {pattern_metrics['created']} new patterns across {pattern_metrics['pages']} pages")

            # Step 5: Optimize prompt
            new_prompt, prompt_metrics = await optimize_prompt(db, dry_run=False)

            # Step 6: Record learning cycle
            cycle = await record_learning_cycle(
                db, "weekly",
                sync_metrics, analysis_metrics, retry_metrics,
                pattern_metrics, prompt_metrics, dry_run=False
            )

            logger.info(
                "Weekly learning cycle completed (unified orchestrator)",
                cycle_id=str(cycle.id) if cycle else None,
                conversations_analyzed=analysis_metrics['succeeded'],
                patterns_created=pattern_metrics['created'],
                prompt_updated=prompt_metrics.get('updated', False),
                coverage_percentage=float(cycle.coverage_percentage) if cycle and cycle.coverage_percentage else 0,
                cost_usd=0.0
            )

    except Exception as e:
        logger.error(f"Weekly learning cycle failed: {e}", exc_info=True)


async def daily_pattern_check():
    """
    Daily lightweight analysis using unified orchestrator.

    Runs every day at 3 AM IST to:
    1. Sync today's conversations
    2. Analyze new conversations
    3. Process retry queue
    4. Does NOT extract patterns or update prompt (that's weekly)

    $0 API cost (CLI-based via claude-agent proxy).
    """
    logger.info("Starting daily pattern check (unified orchestrator)")

    try:
        # Import orchestrator functions dynamically
        sys.path.insert(0, str(ORCHESTRATOR_PATH.parent))
        from scripts.training_orchestrator import (
            sync_conversations,
            analyze_conversations,
            process_retry_queue,
            record_learning_cycle,
        )

        async with async_session_maker() as db:
            # Step 1: Sync last 1 day
            conversations, sync_metrics = await sync_conversations(db, days_back=1, dry_run=False)
            logger.info(f"Synced {sync_metrics['total']} conversations for today")

            # Step 2: Analyze new conversations
            analyses, analysis_metrics = await analyze_conversations(
                db, conversations, max_retries=3, dry_run=False
            )

            # Step 3: Process retry queue
            retry_metrics = await process_retry_queue(db, batch_size=10, dry_run=False)

            # Step 4: Record as daily cycle (no pattern extraction)
            cycle = await record_learning_cycle(
                db, "daily",
                sync_metrics, analysis_metrics, retry_metrics,
                {"pages": 0, "created": 0, "reinforced": 0, "deprecated": 0},
                {"updated": False},
                dry_run=False
            )

            logger.info(
                "Daily pattern check completed (unified orchestrator)",
                cycle_id=str(cycle.id) if cycle else None,
                conversations_analyzed=analysis_metrics['succeeded'],
                retries_succeeded=retry_metrics['succeeded']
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


async def reset_stuck_training():
    """
    Reset stuck PROCESSING training conversations.

    Runs every 5 minutes to detect and reset conversations that:
    1. Have been in PROCESSING state too long (>15 min)
    2. Have no recent heartbeat from a worker

    This prevents rows from being stuck forever when workers crash.
    """
    logger.debug("Running stuck training conversation check")

    try:
        async with async_session_maker() as db:
            reaper = TrainingReaperService()
            reset_count = await reaper.reset_stuck_processing(db)

            if reset_count > 0:
                logger.info(f"Reaper reset {reset_count} stuck PROCESSING conversations")

    except Exception as e:
        logger.error(f"Stuck training reset failed: {e}", exc_info=True)


async def daily_data_retention():
    """
    Run data retention cleanup to delete old rows from unbounded tables.

    Runs daily at 4 AM IST. Policies:
    - conversation_scratchpads: 30 days
    - error_logs: 30 days
    - lead_score_history: 90 days
    - lead_score_alerts (actioned): 30 days
    - conversation_locks (expired): 1 day
    - analysis_retry_queue (terminal): 30 days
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
    """
    Initialize and start the scheduler.

    Configures:
    - Weekly learning cycle: Sunday 2 AM IST (Saturday 8:30 PM UTC)
    - Daily pattern check: 3 AM IST (9:30 PM UTC previous day)
    - Daily metrics collection: Midnight IST
    - Startup metrics backfill: One-time on startup
    - Stuck training reaper: Every 5 minutes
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

    # Stuck training reaper - Run every 5 minutes
    # Detects and resets conversations stuck in PROCESSING state
    scheduler.add_job(
        reset_stuck_training,
        IntervalTrigger(minutes=5),
        id='reset_stuck_training',
        name='Reset Stuck Training Conversations',
        replace_existing=True,
        max_instances=1
    )

    # Daily data retention cleanup - 4 AM IST
    # Deletes old rows from unbounded tables to prevent disk growth
    scheduler.add_job(
        daily_data_retention,
        CronTrigger(
            hour=4,
            minute=0,
            timezone="Asia/Kolkata"
        ),
        id='daily_data_retention',
        name='Daily Data Retention Cleanup',
        replace_existing=True,
        max_instances=1
    )

    scheduler.start()

    jobs_info = [
        {"id": job.id, "name": job.name, "next_run": str(job.next_run_time)}
        for job in scheduler.get_jobs()
    ]
    logger.info(f"Scheduler started with jobs: {jobs_info}")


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
