"""Relay Remora label jobs through the existing office PC protocol.

The PC keeps its current CarbonCraft URL/token. Remora owns its own immutable
PDF queue; namespaced job IDs route acknowledgements back to the correct app.
No external label URL or customer-controlled destination is accepted here.
"""
import os
from uuid import UUID

import structlog
from fastapi.responses import JSONResponse, Response
from app.core.config import settings
from app.integrations.http_pool import pooled_client

logger = structlog.get_logger(__name__)


async def request_remora(path, payload=None):
    base = os.getenv("REMORA_PRINT_BRIDGE_URL", "").rstrip("/")
    if not base or not settings.print_bridge_token:
        return None
    async with pooled_client(timeout=10 if path.endswith("label.pdf") else 3) as client:
        headers = {"x-api-key": settings.print_bridge_token}
        if payload is None:
            response = await client.get(base + "/" + path, headers=headers)
        else:
            response = await client.post(base + "/" + path, headers=headers, json=payload)
    response.raise_for_status()
    return response


async def heartbeat(bridge_id=None, printer_name=None):
    try:
        await request_remora("heartbeat", {"bridge_id": bridge_id or "office", "printer_name": printer_name})
    except Exception as exc:
        logger.warning("Remora print heartbeat unavailable", error_type=type(exc).__name__)


async def poll(bridge_id=None):
    try:
        response = await request_remora("poll", {"bridge_id": bridge_id or "office"})
        if response is None:
            return None
        job = response.json().get("job")
        if job:
            parse_id(job["id"])
            return JSONResponse({"job": job}, headers={"Cache-Control": "no-store"})
    except Exception as exc:
        # A timeout after claiming is not requeued: Remora flags it for review.
        logger.warning("Remora print queue unavailable", error_type=type(exc).__name__)
    return None


def parse_id(job_id):
    if not job_id.startswith("remora-"):
        raise ValueError("Not a Remora job")
    return str(UUID(job_id[len("remora-"):]))


async def forward(job_id, operation, payload=None):
    try:
        jid = parse_id(job_id)
    except (ValueError, TypeError):
        return JSONResponse({"detail": "bad job id"}, status_code=400)
    try:
        response = await request_remora(f"jobs/{jid}/{operation}", payload)
        if response is None:
            raise RuntimeError("Remora office printing not configured")
        if operation == "label.pdf":
            if not response.content.startswith(b"%PDF"):
                raise ValueError("Invalid PDF")
            return Response(response.content, media_type="application/pdf", headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
        return JSONResponse(response.json(), headers={"Cache-Control": "no-store"})
    except Exception as exc:
        logger.warning("Remora print relay failed", error_type=type(exc).__name__)
        return JSONResponse({"detail": "Remora print request unavailable; check its saved status"}, status_code=502)
