"""
CarbonCraft AI System - Print Job Service

Backend half of the office-printer bridge. Agents enqueue label print jobs from
the dashboard; the office "print bridge" (a small program on the office PC that
polls over HTTPS, outbound-only) claims them, downloads the label PDF *from the
backend* (single trust boundary — the bridge never talks to Shiprocket), prints,
and acks PRINTED/FAILED.

The backend fetches/regenerates the Shiprocket label and streams the PDF bytes,
so the bridge only ever trusts our TLS endpoint authenticated with a shared token.
"""

import json
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple
from uuid import UUID

import redis.asyncio as aioredis
import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.integrations.http_pool import pooled_client
from app.models.print_job import ACTIVE_PRINT_STATUSES, PrintJob, PrintJobStatus
from app.models.shipment import Shipment

logger = structlog.get_logger(__name__)

REDIS_KEY = "cc:print_bridge:last_seen"   # JSON: {ts, printer_name, bridge_id}
STUCK_CLAIM_SECONDS = 180                  # reclaim claimed/printing older than this
MAX_ATTEMPTS = 5                           # fail a job after this many claims

# Module-level Redis singleton (mirrors auth_service; fail-closed to "offline").
_redis_client: Optional[aioredis.Redis] = None
_redis_failed: bool = False


async def _get_redis() -> Optional[aioredis.Redis]:
    global _redis_client, _redis_failed
    if _redis_failed:
        return None
    if _redis_client is None:
        try:
            _redis_client = aioredis.from_url(
                settings.redis_url, encoding="utf-8", decode_responses=True
            )
            await _redis_client.ping()
        except Exception as e:  # noqa: BLE001 - any redis error -> heartbeat disabled
            logger.warning("Redis unavailable for print bridge heartbeat", error=str(e))
            _redis_failed = True
            return None
    return _redis_client


class PrintJobError(Exception):
    """Print-job problem that maps to a 4xx (e.g. label not ready, shipment missing)."""


class PrintJobService:
    """Enqueue, claim, fulfil and track office label print jobs."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # ----------------------------------------------------- enqueue (agent side)

    async def create_job(
        self, shipment_id: UUID, agent_id: Optional[UUID], copies: int = 1
    ) -> PrintJob:
        """Enqueue a label print for a shipment. Idempotent: returns an existing
        in-flight job for the shipment instead of duplicating it (defeats double
        clicks)."""
        shipment = (
            await self.db.execute(select(Shipment).where(Shipment.id == shipment_id))
        ).scalar_one_or_none()
        if not shipment:
            raise PrintJobError("Shipment not found")
        # Label must exist or be regenerable (needs a Shiprocket shipment id).
        if shipment.provider == "dtdc":
            from app.models.dtdc import DtdcIntent
            from app.services.dtdc_service import can_use_label
            intent = await self.db.scalar(select(DtdcIntent).where(DtdcIntent.shipment_id == shipment.id))
            if not intent or not intent.label_ready or not can_use_label(intent):
                raise PrintJobError("DTDC booking identity must be verified before printing its label")
        if shipment.provider != "dtdc" and not shipment.label_url and not shipment.shiprocket_shipment_id:
            raise PrintJobError("Label not available yet — create the shipment/AWB first")

        existing = (
            await self.db.execute(
                select(PrintJob)
                .where(
                    PrintJob.shipment_id == shipment_id,
                    PrintJob.status.in_(list(ACTIVE_PRINT_STATUSES)),
                )
                .order_by(PrintJob.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing:
            return existing

        job = PrintJob(
            shipment_id=shipment_id,
            requested_by_agent_id=agent_id,
            copies=max(1, copies or 1),
            status=PrintJobStatus.QUEUED,
        )
        self.db.add(job)
        await self.db.commit()
        await self.db.refresh(job)
        return job

    async def create_jobs_batch(
        self, shipment_ids: List[UUID], agent_id: Optional[UUID]
    ) -> Tuple[List[PrintJob], List[dict]]:
        """Enqueue many; returns (created_jobs, [{shipment_id, detail} per failure])."""
        created: List[PrintJob] = []
        errors: List[dict] = []
        for sid in shipment_ids:
            try:
                created.append(await self.create_job(sid, agent_id))
            except PrintJobError as e:
                errors.append({"shipment_id": str(sid), "detail": str(e)})
        return created, errors

    # ----------------------------------------------------- claim (bridge side)

    async def claim_next_job(self, bridge_id: Optional[str]) -> Optional[PrintJob]:
        """Atomically claim the oldest QUEUED job (exactly-once even with two
        bridges). Reclaims abandoned claims first."""
        await self.reclaim_stuck_jobs()

        oldest_queued = (
            select(PrintJob.id)
            .where(PrintJob.status == PrintJobStatus.QUEUED)
            .order_by(PrintJob.created_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        stmt = (
            update(PrintJob)
            .where(PrintJob.id == oldest_queued)
            .values(
                status=PrintJobStatus.CLAIMED,
                claimed_at=func.now(),
                attempts=PrintJob.attempts + 1,
                bridge_id=bridge_id,
            )
            .returning(PrintJob.id)
        )
        claimed_id = (await self.db.execute(stmt)).scalar_one_or_none()
        await self.db.commit()
        if not claimed_id:
            return None
        return (
            await self.db.execute(select(PrintJob).where(PrintJob.id == claimed_id))
        ).scalar_one_or_none()

    async def reclaim_stuck_jobs(self) -> int:
        """Re-queue claims abandoned for STUCK_CLAIM_SECONDS (e.g. bridge crashed
        mid-print); fail them out once attempts exhaust."""
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=STUCK_CLAIM_SECONDS)
        stuck = [PrintJobStatus.CLAIMED, PrintJobStatus.PRINTING]

        requeued = await self.db.execute(
            update(PrintJob)
            .where(
                PrintJob.status.in_(stuck),
                PrintJob.claimed_at < cutoff,
                PrintJob.attempts < MAX_ATTEMPTS,
            )
            .values(status=PrintJobStatus.QUEUED, last_error="Reclaimed after a stuck claim")
        )
        failed = await self.db.execute(
            update(PrintJob)
            .where(
                PrintJob.status.in_(stuck),
                PrintJob.claimed_at < cutoff,
                PrintJob.attempts >= MAX_ATTEMPTS,
            )
            .values(status=PrintJobStatus.FAILED, last_error="Exceeded print retry attempts")
        )
        await self.db.commit()
        return (requeued.rowcount or 0) + (failed.rowcount or 0)

    # ----------------------------------------------------- label bytes (bridge)

    async def get_label_pdf_bytes(self, job: PrintJob) -> bytes:
        """Return the label PDF bytes for a job. Backend is the single trust
        boundary: it (re)generates the Shiprocket label and downloads the bytes;
        the bridge never touches Shiprocket S3."""
        shipment = await self._load_shipment(job.shipment_id)
        if not shipment:
            raise PrintJobError("Shipment not found")

        if shipment.provider == "dtdc":
            from app.services.dtdc_service import DtdcService
            from fastapi import HTTPException
            try:
                return await DtdcService(self.db).label_bytes(shipment.id)
            except HTTPException as exc:
                raise PrintJobError(str(exc.detail)) from exc
        if not shipment.label_url:
            await self._regenerate_label(shipment.id)
            shipment = await self._load_shipment(job.shipment_id)
        if not shipment or not shipment.label_url:
            raise PrintJobError("Could not generate the label")

        data = await self._download_pdf(shipment.label_url)
        if data is None:
            # Signed URL likely expired/revoked — regenerate once and retry.
            await self._regenerate_label(shipment.id)
            shipment = await self._load_shipment(job.shipment_id)
            data = (
                await self._download_pdf(shipment.label_url)
                if shipment and shipment.label_url
                else None
            )
        if data is None:
            raise PrintJobError("Could not download the label PDF")
        if data[:4] != b"%PDF":
            raise PrintJobError("Downloaded label is not a valid PDF")
        return data

    async def _load_shipment(self, shipment_id: UUID) -> Optional[Shipment]:
        return (
            await self.db.execute(select(Shipment).where(Shipment.id == shipment_id))
        ).scalar_one_or_none()

    async def _regenerate_label(self, shipment_id: UUID) -> None:
        # Local import avoids any import cycle with shipment_service.
        from app.services.shipment_service import ShipmentService

        await ShipmentService(self.db).generate_documents(shipment_id, label=True)

    async def _download_pdf(self, url: str) -> Optional[bytes]:
        try:
            async with pooled_client(timeout=30.0, follow_redirects=True) as client:
                resp = await client.get(url)
            if resp.status_code in (401, 403, 404, 410):
                logger.warning("Label URL expired/forbidden — will regenerate", status=resp.status_code)
                return None
            resp.raise_for_status()
            return resp.content
        except Exception as e:  # noqa: BLE001 - download failure -> caller regenerates
            logger.warning("Label PDF download failed", error=str(e))
            return None

    # ----------------------------------------------------- ack (bridge side)

    async def get_job(self, job_id: UUID) -> Optional[PrintJob]:
        return (
            await self.db.execute(select(PrintJob).where(PrintJob.id == job_id))
        ).scalar_one_or_none()

    async def mark_printing(self, job_id: UUID, printer_name: Optional[str] = None) -> None:
        job = await self.get_job(job_id)
        if not job or job.is_terminal:
            return
        job.status = PrintJobStatus.PRINTING
        if printer_name:
            job.printer_name = printer_name
        await self.db.commit()

    async def mark_printed(self, job_id: UUID, printer_name: Optional[str] = None) -> None:
        job = await self.get_job(job_id)
        if not job or job.status == PrintJobStatus.PRINTED:
            return
        job.status = PrintJobStatus.PRINTED
        job.printed_at = datetime.now(timezone.utc)
        job.last_error = None
        if printer_name:
            job.printer_name = printer_name
        await self.db.commit()

    async def mark_failed(
        self, job_id: UUID, error: str, printer_name: Optional[str] = None
    ) -> None:
        job = await self.get_job(job_id)
        if not job or job.status == PrintJobStatus.PRINTED:
            return  # never override a success
        job.status = PrintJobStatus.FAILED
        job.last_error = (error or "Print failed")[:1000]
        if printer_name:
            job.printer_name = printer_name
        await self.db.commit()

    # ----------------------------------------------------- status (agent side)

    async def list_jobs_for_shipment(self, shipment_id: UUID, limit: int = 20) -> List[PrintJob]:
        return list(
            (
                await self.db.execute(
                    select(PrintJob)
                    .where(PrintJob.shipment_id == shipment_id)
                    .order_by(PrintJob.created_at.desc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )

    async def record_heartbeat(
        self, printer_name: Optional[str] = None, bridge_id: Optional[str] = None
    ) -> None:
        r = await _get_redis()
        if not r:
            return
        window = settings.print_bridge_online_window_seconds
        payload = json.dumps(
            {
                "ts": datetime.now(timezone.utc).isoformat(),
                "printer_name": printer_name,
                "bridge_id": bridge_id,
            }
        )
        try:
            await r.set(REDIS_KEY, payload, ex=window * 2)
        except Exception as e:  # noqa: BLE001
            logger.warning("print bridge heartbeat write failed", error=str(e))

    async def printer_status(self) -> dict:
        offline = {"online": False, "printer_name": None, "last_seen": None}
        r = await _get_redis()
        if not r:
            return offline
        try:
            raw = await r.get(REDIS_KEY)
        except Exception:  # noqa: BLE001
            return offline
        if not raw:
            return offline
        try:
            d = json.loads(raw)
            ts = datetime.fromisoformat(d["ts"])
        except Exception:  # noqa: BLE001
            return offline
        window = settings.print_bridge_online_window_seconds
        online = (datetime.now(timezone.utc) - ts).total_seconds() <= window
        return {"online": online, "printer_name": d.get("printer_name"), "last_seen": d.get("ts")}
