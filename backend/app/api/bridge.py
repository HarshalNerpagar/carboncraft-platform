"""
CarbonCraft AI System - Print Bridge API

Token-authenticated endpoints for the office "print bridge" — a small program on
the office PC that polls outbound-only over HTTPS, claims label print jobs,
downloads the label PDF from us (we are the single trust boundary; the bridge
never touches Shiprocket), prints it, and acks.

Auth: a dedicated shared secret (`print_bridge_token`) sent in the `x-api-key`
header, compared with `hmac.compare_digest` — mirrors the Shiprocket webhook, but
FAILS CLOSED when unset (these endpoints serve customer-PII label PDFs).

Mounted at `/api/v1/bridge/*`, which is added to APIKeyMiddleware.EXEMPT_PREFIXES
so the bridge's own `x-api-key` doesn't collide with the website-key check.
"""

import hmac

import structlog
from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.integrations.shiprocket_client import ShiprocketAPIError
from app.schemas.print_job import (
    BridgeAckRequest,
    BridgeHeartbeatRequest,
    BridgePollResponse,
    PrintJobResponse,
)
from app.services.print_job_service import PrintJobError, PrintJobService
from app.services import remora_print_bridge

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/api/v1/bridge", tags=["Print Bridge"])

_UNAUTH = JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"status": "unauthorized"})


def _authorized(request: Request) -> bool:
    secret = settings.print_bridge_token
    if not secret:
        logger.warning("print_bridge_token not configured — refusing bridge request (fail-closed)")
        return False
    provided = request.headers.get("x-api-key", "")
    return bool(provided) and hmac.compare_digest(provided, secret)


@router.get("/poll", response_model=BridgePollResponse)
async def poll(
    request: Request,
    bridge_id: str = Query(default="", max_length=64),
    db: AsyncSession = Depends(get_db),
):
    """Heartbeat + atomically claim the next queued job (or `{job: null}`)."""
    if not _authorized(request):
        return _UNAUTH
    service = PrintJobService(db)
    await service.record_heartbeat(bridge_id=bridge_id or None)
    await remora_print_bridge.heartbeat(bridge_id)
    job = await service.claim_next_job(bridge_id or None)
    if not job:
        external = await remora_print_bridge.poll(bridge_id)
        if external is not None:
            return external
    return BridgePollResponse(job=PrintJobResponse.model_validate(job) if job else None)


@router.get("/jobs/{job_id}/label.pdf")
async def get_label_pdf(job_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Stream the label PDF bytes for a claimed job. On backend-side failure the
    job is marked FAILED and a 502 is returned (the bridge then gives up)."""
    if not _authorized(request):
        return _UNAUTH
    if job_id.startswith("remora-"):
        return await remora_print_bridge.forward(job_id, "label.pdf")
    service = PrintJobService(db)
    from uuid import UUID

    try:
        jid = UUID(job_id)
    except (ValueError, TypeError):
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": "bad job id"})

    job = await service.get_job(jid)
    if not job:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": "job not found"})

    try:
        data = await service.get_label_pdf_bytes(job)
    except (PrintJobError, ShiprocketAPIError) as e:
        await service.mark_failed(jid, f"label fetch failed: {e}")
        return JSONResponse(status_code=status.HTTP_502_BAD_GATEWAY, content={"detail": str(e)})

    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="label-{job_id}.pdf"'},
    )


@router.post("/jobs/{job_id}/ack")
async def ack(job_id: str, data: BridgeAckRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Bridge reports the outcome: printing -> printed | failed."""
    if not _authorized(request):
        return _UNAUTH
    if job_id.startswith("remora-"):
        return await remora_print_bridge.forward(job_id, "ack", data.model_dump())
    from uuid import UUID

    try:
        jid = UUID(job_id)
    except (ValueError, TypeError):
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": "bad job id"})

    service = PrintJobService(db)
    if data.status == "printing":
        await service.mark_printing(jid, data.printer_name)
    elif data.status == "printed":
        await service.mark_printed(jid, data.printer_name)
    else:  # failed
        await service.mark_failed(jid, data.error or "Print failed", data.printer_name)
    return {"ok": True}


@router.post("/heartbeat")
async def heartbeat(data: BridgeHeartbeatRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Explicit liveness ping (also implied by /poll)."""
    if not _authorized(request):
        return _UNAUTH
    await PrintJobService(db).record_heartbeat(printer_name=data.printer_name, bridge_id=data.bridge_id)
    await remora_print_bridge.heartbeat(data.bridge_id, data.printer_name)
    return {"ok": True}
