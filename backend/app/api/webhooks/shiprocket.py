"""
CarbonCraft AI System - Shiprocket Tracking Webhook

Receives shipment status updates from Shiprocket and reconciles them onto our
`shipments` (+ mirrored member orders). Webhook-primary; a scheduled poll is the
fallback for missed events.

Configure in Shiprocket Settings -> API -> Webhooks:
  URL    : https://api-dashboard.carboncraft.in/api/v1/webhooks/logistics/tracking
  Token  : SHIPROCKET_WEBHOOK_SECRET (sent back as the 'x-api-key' header)
NOTE: Shiprocket forbids the words shiprocket/sr/kr/kartrocket in the URL — hence
the neutral '/logistics/tracking' path.
"""

import hmac
import json

import structlog
from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/logistics", tags=["Shiprocket Webhook"])


def _authorized(request: Request) -> bool:
    """
    Validate the inbound 'x-api-key' against SHIPROCKET_WEBHOOK_SECRET.

    Fail-closed when a secret IS configured. If no secret is configured yet, accept
    but log a warning (Shiprocket's webhook token is optional; the poll fallback +
    obscure path keep tracking working until the owner sets one).
    """
    secret = settings.shiprocket_webhook_secret
    if not secret:
        logger.warning("Shiprocket webhook secret not configured — accepting unauthenticated event")
        return True
    provided = request.headers.get("x-api-key", "")
    return bool(provided) and hmac.compare_digest(provided, secret)


@router.post("/tracking")
async def shiprocket_tracking(request: Request, db: AsyncSession = Depends(get_db)):
    """Handle a Shiprocket tracking event (always returns 200 once authorized)."""
    if not _authorized(request):
        logger.warning("Shiprocket webhook rejected — bad x-api-key")
        return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"status": "unauthorized"})

    raw = await request.body()
    try:
        body = json.loads(raw)
    except Exception:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"status": "bad json"})

    # A payload may be a single event or a list of events.
    events = body if isinstance(body, list) else [body]

    # Queue-first (same pattern as the WhatsApp webhook); fall back to in-process.
    if settings.webhook_queue_enabled:
        try:
            from app.queue.client import enqueue

            for ev in events:
                await enqueue("process_logistics_tracking_task", ev,
                    verified=bool(settings.shiprocket_webhook_secret))
            return {"status": "queued", "count": len(events)}
        except Exception as e:
            logger.warning("Shiprocket webhook enqueue failed — processing inline", error=str(e))

    from app.services.shipment_service import ShipmentService

    service = ShipmentService(db)
    for ev in events:
        try:
            if settings.shiprocket_webhook_secret:
                from app.services.shiprocket_pickup_service import apply_tracking
                if await apply_tracking(db, ev):
                    continue
            await service.apply_tracking_update(ev)
        except Exception as e:
            # Acknowledge (200) so Shiprocket doesn't hammer retries; the poll
            # fallback will reconcile anything missed.
            logger.error("Shiprocket tracking apply failed", error=str(e))

    return {"status": "ok", "count": len(events)}
