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


async def poll_shipment_tracking():
    """
    Fallback reconciliation for shipment tracking (webhook is primary).

    Every ~2h, pull the latest status for non-terminal shipments straight from
    Shiprocket and apply it. Covers any webhook events we missed (network/SR
    outage). Bounded per run; honors rate limits via the client's 429 backoff.
    """
    from app.core.database import async_session_maker
    from app.integrations.shiprocket_client import ShiprocketAPIError, shiprocket_client
    from app.services.shipment_service import ShipmentService

    logger.info("Starting shipment tracking poll")
    updated = 0
    try:
        async with async_session_maker() as db:
            service = ShipmentService(db)
            shipments = await service.non_terminal_shipments_to_poll(limit=100)
            for s in shipments:
                if not s.shiprocket_shipment_id:
                    continue
                try:
                    data = await shiprocket_client.track_by_shipment(s.shiprocket_shipment_id)
                except ShiprocketAPIError as e:
                    logger.warning("Tracking poll failed for shipment", shipment=s.shipment_number, error=str(e))
                    continue
                td = data.get("tracking_data") or {}
                rows = td.get("shipment_track") or []
                first = rows[0] if rows else {}
                payload = {
                    "awb": s.awb_code,
                    "sr_order_id": s.shiprocket_order_id,
                    "shipment_status_id": td.get("shipment_status"),
                    "scans": td.get("shipment_track_activities") or [],
                    "etd": first.get("edd"),
                }
                try:
                    await service.apply_tracking_update(payload)
                    updated += 1
                except Exception as e:
                    logger.warning("Tracking apply failed", shipment=s.shipment_number, error=str(e))
        logger.info(f"Shipment tracking poll completed: {updated} shipments refreshed")
    except Exception as e:
        logger.error(f"Shipment tracking poll failed: {e}", exc_info=True)


async def close_stale_presence():
    """Close presence sessions whose heartbeat went silent (closed tab / crash)."""
    from app.services.presence_service import presence_service
    try:
        closed = await presence_service.close_stale_sessions()
        if closed:
            logger.info(f"Closed {closed} stale presence session(s)")
    except Exception as e:
        logger.error(f"Stale presence cleanup failed: {e}", exc_info=True)


async def daily_performance_snapshot():
    """Roll up yesterday's per-agent/brand performance into agent_performance_snapshots."""
    from app.services.snapshot_service import snapshot_service
    try:
        await snapshot_service.rollup_yesterday()
    except Exception as e:
        logger.error(f"Performance snapshot rollup failed: {e}", exc_info=True)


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

    # Shipment tracking poll (fallback for missed webhooks) - every 2h at :37
    scheduler.add_job(
        poll_shipment_tracking,
        CronTrigger(hour="*/2", minute=37, timezone="Asia/Kolkata"),
        id="poll_shipment_tracking",
        name="Shipment Tracking Poll (fallback)",
        replace_existing=True,
        max_instances=1,
    )

    # Close stale agent presence sessions - every 3 minutes
    scheduler.add_job(
        close_stale_presence,
        CronTrigger(minute="*/3", timezone="Asia/Kolkata"),
        id="close_stale_presence",
        name="Close Stale Presence Sessions",
        replace_existing=True,
        max_instances=1,
    )

    # Daily performance snapshot rollup - 3:20 AM IST (after the day closes)
    scheduler.add_job(
        daily_performance_snapshot,
        CronTrigger(hour=3, minute=20, timezone="Asia/Kolkata"),
        id="daily_performance_snapshot",
        name="Daily Performance Snapshot Rollup",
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
