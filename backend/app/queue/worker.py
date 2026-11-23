"""
arq worker definition. Run by the dedicated `queue-worker` container:
    arq app.queue.worker.WorkerSettings

The worker must be able to PUBLISH WebSocket events (new_message broadcasts) so they
reach the web workers' sockets via the Redis backplane — so it starts the backplane
on startup (publish side). It holds no sockets itself, so received envelopes are no-ops.
"""

import structlog
from arq.connections import RedisSettings
from arq import cron
from app.services.qualification_live import process_qualification_session_task, recover_qualification_task

from app.core.config import settings
from app.services.whatsapp_webhook_inbox import recover_whatsapp_webhooks_task
from app.services.instagram_webhook_inbox import recover_instagram_webhooks_task
from app.services.ig_bridge import tick_task as ig_bridge_tick_task
from app.services.payment_approval import payment_approval_tick_task
from app.services.customer_pilot_owed import owed_tick_task, stuck_snapshot_task
from app.services.customer_pilot_fallback import quota_fallback_tick_task
from app.services.dtdc_service import process_dtdc_task
from app.services.greeting_sequence import send_greeting_designs_task
from app.services.ops.brain.files import ops_brain_fetch_file
from app.services.ops.telegram.dispatcher import ops_job_task
from app.services.ops.telegram.outbox import ops_outbox_tick_task
from app.services.ops.telegram.webhook import ops_minute_tick_task, ops_process_update_task
from app.queue.tasks import (
    ping_task,
    continue_verified_payment_task,
    process_whatsapp_webhook_task,
    process_instagram_webhook_task,
    process_instagram_receipt_task,
    process_logistics_tracking_task,
    send_ig_whatsapp_redirect_task,
    send_card_details_request_task,
    send_shipment_tracking_task,
)

logger = structlog.get_logger(__name__)

from app.core.log_redaction import install as _install_log_redaction  # noqa: E402
_install_log_redaction()


async def on_startup(ctx) -> None:
    logger.info("queue-worker starting", environment=settings.environment)
    # Enable WS publish so this worker's broadcasts fan out to the web workers.
    try:
        from app.websocket.manager import connection_manager
        await connection_manager.start_backplane()
    except Exception as e:
        logger.warning("queue-worker: WS backplane start failed", error=str(e))
    # Keep settings cache fresh across workers.
    try:
        from app.services.settings_service import settings_service
        await settings_service.start_invalidation_listener()
    except Exception as e:
        logger.warning("queue-worker: settings listener start failed", error=str(e))


async def on_shutdown(ctx) -> None:
    try:
        from app.websocket.manager import connection_manager
        await connection_manager.stop_backplane()
    except Exception:
        pass
    try:
        from app.services.settings_service import settings_service
        await settings_service.stop_invalidation_listener()
    except Exception:
        pass
    try:
        from app.core.database import close_db
        await close_db()
    except Exception:
        pass
    try:
        from app.integrations.http_pool import close_http_pool
        await close_http_pool()
    except Exception:
        pass


class WorkerSettings:
    cron_jobs = [cron(recover_qualification_task, second=15, unique=True),
                 cron(process_dtdc_task, second={0, 20, 40}, unique=True, timeout=300),
                 cron(recover_whatsapp_webhooks_task, second={10, 30, 50}, unique=True),
                 cron(recover_instagram_webhooks_task, second={5, 25, 45}, unique=True),
                 # IG Lead Bridge sender: a no-op unless mode is assist/auto and not paused.
                 cron(ig_bridge_tick_task, second={15, 35, 55}, unique=True, timeout=120),
                 # WhatsApp payment approval: a no-op unless mode is shadow or live.
                 cron(payment_approval_tick_task, second=20, unique=True, timeout=60),
                 # Owed items close on evidence; each is alerted to its owner only when customer_pilot.owed_alerts.mode is live (mode off stops the tick).
                 cron(owed_tick_task, second=50, unique=True, timeout=60),
                 # Confirmed usage limit: move owed chats to the old flow in small batches (never inside /runtime-health);
                 # after it, bring parked chats back to Mira. A no-op otherwise.
                 cron(quota_fallback_tick_task, second={2, 17, 32, 47}, unique=True, timeout=60),
                 # Invariant watcher: customers with nobody responsible, logged every 5 minutes.
                 cron(stuck_snapshot_task, minute=set(range(0, 60, 5)), second=40, unique=True, timeout=60),
                 # Mira Ops Hub: both are no-ops unless ops_config.hub.enabled.
                 cron(ops_outbox_tick_task, second=0, unique=True, timeout=65),   # drains in a 55 s loop (every 0.5 s)
                 cron(ops_minute_tick_task, second=5, unique=True, timeout=55)]
    functions = [
        process_qualification_session_task,
        recover_qualification_task,
        send_greeting_designs_task,
        ping_task,
        continue_verified_payment_task,
        process_whatsapp_webhook_task,
        process_instagram_webhook_task,
        process_instagram_receipt_task,
        process_logistics_tracking_task,
        send_ig_whatsapp_redirect_task,
        send_card_details_request_task,
        send_shipment_tracking_task,
        ops_process_update_task,
        ops_job_task,
        ops_brain_fetch_file,      # ctx.defer("ops_brain_fetch_file", file_row_id=...) from brain.files
    ]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    on_startup = on_startup
    on_shutdown = on_shutdown
    max_jobs = 20        # concurrent jobs per worker
    job_timeout = 180    # seconds (first-touch greeting + media can take ~10s)
    keep_result = 0      # fire-and-forget; don't retain job results
