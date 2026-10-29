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


async def sweep_instagram_comments():
    """
    Safety-net sweep of recent Instagram comments on all active IG channels.

    The `comments` webhook is the primary, real-time path; this periodic sweep
    catches anything the webhook missed and backfills comments on recent posts.
    Deterministic fast-lane rules delete brand @-tags / spam / abuse; nuanced
    cases are stored (KEPT) until the LLM stage adjudicates them. Bounded per run
    and idempotent (dedup on ig_comment_id), so overlapping work is safe.
    """
    from sqlalchemy import select

    from app.core.database import async_session_maker
    from app.integrations.instagram_client import InstagramAPIError, instagram_client_for
    from app.models import Channel
    from app.models.conversation import ConversationChannel
    from app.services.comment_moderation_service import CommentModerationService

    logger.info("Starting Instagram comment sweep")
    seen = 0
    deleted = 0
    try:
        async with async_session_maker() as db:
            channels = (
                await db.execute(
                    select(Channel).where(
                        Channel.channel_type == ConversationChannel.INSTAGRAM,
                        Channel.is_active.is_(True),
                    )
                )
            ).scalars().all()
            svc = CommentModerationService(db)
            for ch in channels:
                client = instagram_client_for(ch)
                try:
                    media_resp = await client.list_media(limit=25)
                except InstagramAPIError as e:
                    logger.warning(f"comment sweep: list_media failed for {ch.phone_number_id}: {e}")
                    continue
                for media in media_resp.get("data", []):
                    if not media.get("comments_count"):
                        continue
                    media_id = media.get("id")
                    permalink = media.get("permalink")
                    after = None
                    pages = 0
                    while pages < 40:
                        try:
                            cresp = await client.list_comments(media_id, limit=50, after=after)
                        except InstagramAPIError as e:
                            logger.warning(f"comment sweep: list_comments failed for {media_id}: {e}")
                            break
                        for c in cresp.get("data", []):
                            cm = await svc.ingest_from_api_comment(
                                ch, c, media_id=media_id, media_permalink=permalink
                            )
                            seen += 1
                            try:
                                from app.services import ig_bridge
                                if cm is not None:
                                    await ig_bridge.plan_comment_isolated(ch.id, cm.ig_comment_id)
                            except Exception as e:
                                logger.error(f"IG bridge comment planning failed: {type(e).__name__}: {str(e)[:200]}")
                            if cm is not None and cm.action_taken == "deleted":
                                deleted += 1
                            for r in (c.get("replies", {}) or {}).get("data", []):
                                rm = await svc.ingest_from_api_comment(
                                    ch, r, media_id=media_id, media_permalink=permalink,
                                    is_reply=True, parent_ig_comment_id=c.get("id"),
                                )
                                seen += 1
                                if rm is not None and rm.action_taken == "deleted":
                                    deleted += 1
                        cursors = (cresp.get("paging") or {}).get("cursors") or {}
                        after = cursors.get("after")
                        pages += 1
                        if not after or not (cresp.get("paging") or {}).get("next"):
                            break
        logger.info(f"Instagram comment sweep complete: {seen} seen, {deleted} deleted")
    except Exception as e:
        logger.error(f"Instagram comment sweep failed: {e}", exc_info=True)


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

    # Instagram comment sweep (safety net; the comments webhook is primary)
    # - every 15 min, offset off the :00 mark
    scheduler.add_job(
        sweep_instagram_comments,
        CronTrigger(minute="4-59/15", timezone="Asia/Kolkata"),
        id="sweep_instagram_comments",
        name="Instagram Comment Sweep (safety net)",
        replace_existing=True,
        max_instances=1,
    )

    # Instagram-Login tokens die after 60 days unless refreshed while valid; the
    # first run is shortly after start so a deploy never skips a day.
    from datetime import datetime, timedelta
    from app.services.instagram_token_service import refresh_instagram_tokens
    scheduler.add_job(
        refresh_instagram_tokens,
        CronTrigger(hour=3, minute=45, timezone="Asia/Kolkata"),
        id="refresh_instagram_tokens",
        name="Instagram token refresh",
        replace_existing=True,
        max_instances=1,
        next_run_time=datetime.now().astimezone() + timedelta(minutes=2),
    )

    from app.services.order_pickup_workflow import reconcile as reconcile_pickups
    scheduler.add_job(reconcile_pickups, 'interval', seconds=60,
        id='order_pickup_intake', name='Paid pickup address verification',
        replace_existing=True, max_instances=1)

    from app.services.shiprocket_pickup_service import process_due as forward_pickups_due
    from app.services.shiprocket_pickup_notifications import process_due as pickup_notifications_due
    scheduler.add_job(pickup_notifications_due, 'interval', seconds=30,
        id='forward_pickup_notifications', name='Confirmed collection label delivery',
        max_instances=1, coalesce=True, replace_existing=True)
    scheduler.add_job(forward_pickups_due, 'interval', seconds=20,
        id='forward_pickup_booking', name='Forward customer collection reconciliation',
        replace_existing=True, max_instances=1)

    # Metadata review is gated by its durable next_due_at. Polling uses no model
    # and cannot send customers messages or publish business policy.
    from app.services.customer_pilot_learning import scheduled_review
    scheduler.add_job(scheduled_review, 'interval', minutes=30,
        id='mira_learning_review', name='Mira evidence review (approved cadence)',
        replace_existing=True, max_instances=1)

    # Off until customer_pilot.reengage.enabled; a hard monthly budget is reserved
    # before every template send, so overlapping runs cannot overspend.
    from app.services.customer_pilot_reengage import scheduled_send as reengage_due
    scheduler.add_job(reengage_due, 'interval', minutes=20,
        id='mira_reengage', name='Mira budgeted re-engagement of quiet leads',
        replace_existing=True, max_instances=1, coalesce=True)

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
