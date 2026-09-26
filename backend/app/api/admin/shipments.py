"""
CarbonCraft AI System - Shipments API

Dashboard-driven Shiprocket logistics: consolidate orders, check couriers, create
shipments (AWB + label), schedule pickups, generate documents, track, and the
Ready-to-Ship queue. All endpoints require an authenticated agent.
"""

from decimal import Decimal
from typing import Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_agent
from app.core.database import get_db
from app.integrations.shiprocket_client import ShiprocketAPIError
from app.models.agent import Agent
from app.models.shipment import Shipment, ShipmentStatus
from app.schemas.print_job import (
    PrintBatchRequest,
    PrintBatchResponse,
    PrintJobListResponse,
    PrintJobResponse,
    PrinterStatusResponse,
)
from app.schemas.shipment import (
    ShipToPreview,
    ShipmentCreateRequest,
    ShipmentDocumentsRequest,
    ShipmentListResponse,
    ShipmentOrderRef,
    ShipmentPreviewRequest,
    ShipmentResponse,
    ShipmentServiceabilityRequest,
    ShipmentStatsResponse,
)
from app.services.print_job_service import PrintJobError, PrintJobService
from app.services.shipment_service import ShipmentError, ShipmentService

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Shipments"])


def _shipment_to_response(s: Shipment) -> ShipmentResponse:
    brand = s.brand
    orders = [
        ShipmentOrderRef(
            id=o.id,
            order_number=o.order_number,
            customer_name=(o.customer.name if o.customer else None),
            amount=o.amount or Decimal("0"),
            card_design=o.card_design or (o.card_type.value if o.card_type else None),
            status=o.status.value,
        )
        for o in (s.orders or [])
    ]
    return ShipmentResponse(
        provider=s.provider,
        id=s.id,
        shipment_number=s.shipment_number,
        status=s.status,
        payment_method=s.payment_method,
        brand_id=s.brand_id,
        brand_slug=brand.slug if brand else None,
        brand_name=brand.name if brand else None,
        brand_color=brand.color if brand else None,
        ship_to=ShipToPreview(
            name=s.ship_to_name,
            phone=s.ship_to_phone,
            address=s.ship_to_address,
            city=s.ship_to_city,
            state=s.ship_to_state,
            pincode=s.ship_to_pincode,
            landmark=s.ship_to_landmark,
        ),
        total_weight_kg=s.total_weight_kg,
        length_cm=s.length_cm,
        breadth_cm=s.breadth_cm,
        height_cm=s.height_cm,
        sub_total=s.sub_total,
        item_count=s.item_count,
        shiprocket_order_id=s.shiprocket_order_id,
        shiprocket_shipment_id=s.shiprocket_shipment_id,
        awb_code=s.awb_code,
        courier_company_id=s.courier_company_id,
        courier_name=s.courier_name,
        pickup_location_nickname=s.pickup_location_nickname,
        pickup_token_number=s.pickup_token_number,
        label_url=s.label_url,
        manifest_url=s.manifest_url,
        invoice_url=s.invoice_url,
        sr_status_id=s.sr_status_id,
        sr_status_label=s.sr_status_label,
        tracking_events=s.tracking_events,
        edd=s.edd,
        last_tracked_at=s.last_tracked_at,
        pickup_scheduled_date=s.pickup_scheduled_date,
        last_error=s.last_error,
        created_at=s.created_at,
        updated_at=s.updated_at,
        orders=orders,
    )


def _raise_sr(e: ShiprocketAPIError) -> None:
    """Map a Shiprocket API failure to a 502 with a readable detail."""
    raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=e.message)


# ---------------------------------------------------- read / queue

@router.get("", response_model=ShipmentListResponse)
async def list_shipments(
    brand_id: Optional[UUID] = Query(default=None),
    shipment_status: Optional[ShipmentStatus] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """List shipments (tracking board), newest first."""
    service = ShipmentService(db)
    shipments = await service.list_shipments(brand_id=brand_id, status=shipment_status, limit=limit)
    return ShipmentListResponse(
        shipments=[_shipment_to_response(s) for s in shipments],
        total=len(shipments),
    )


@router.get("/ready-to-ship")
async def ready_to_ship(
    brand_id: Optional[UUID] = Query(default=None),
    created_here: bool = Query(default=True, description="Only dashboard-created orders"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Auto-grouped suggested shippable bundles (customer+address+brand)."""
    service = ShipmentService(db)
    return await service.get_ready_to_ship_groups(brand_id=brand_id, dashboard_only=created_here)


@router.get("/wallet")
async def wallet(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Current Shiprocket wallet balance (prepaid — needed for AWB assignment)."""
    try:
        return await ShipmentService(db).wallet()
    except ShiprocketAPIError as e:
        _raise_sr(e)


@router.get("/stats", response_model=ShipmentStatsResponse)
async def shipment_stats(
    brand_id: Optional[UUID] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Cockpit KPIs: counts by status, exception counts, in-flight value, 30d perf."""
    return ShipmentStatsResponse(**await ShipmentService(db).shipment_stats(brand_id=brand_id))


# ---------------------------------------------------- office printing (labels)
# NOTE: these literal collection routes are defined BEFORE the dynamic
# "/{shipment_id}" routes so FastAPI doesn't try to parse "printer-status" /
# "print-batch" as a shipment UUID.

@router.get("/printer-status", response_model=PrinterStatusResponse)
async def printer_status(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Is the office print bridge online (polled recently) and which printer?"""
    return PrinterStatusResponse(**await PrintJobService(db).printer_status())


@router.post("/print-batch", response_model=PrintBatchResponse)
async def print_labels_batch(
    data: PrintBatchRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Enqueue label prints for several shipments at once (bulk Print labels)."""
    created, errors = await PrintJobService(db).create_jobs_batch(
        data.shipment_ids, current_agent.id
    )
    return PrintBatchResponse(
        created=[PrintJobResponse.model_validate(j) for j in created],
        errors=errors,
    )


# ---------------------------------------------------- preview / serviceability

@router.post("/preview")
async def preview_shipment(
    data: ShipmentPreviewRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Consolidate the selected orders into one shipment preview (no SR call)."""
    return await ShipmentService(db).preview_group(data.order_ids)


@router.post("/serviceability")
async def serviceability(
    data: ShipmentServiceabilityRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Courier options + rates/ETD for the selected order group."""
    service = ShipmentService(db)
    try:
        return await service.check_serviceability(
            data.order_ids,
            weight_kg=data.weight_kg,
            length_cm=data.length_cm,
            breadth_cm=data.breadth_cm,
            height_cm=data.height_cm,
        )
    except ShipmentError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ShiprocketAPIError as e:
        _raise_sr(e)


# ---------------------------------------------------- create + manage

@router.post("", response_model=ShipmentResponse, status_code=status.HTTP_201_CREATED)
async def create_shipment(
    data: ShipmentCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Create a consolidated shipment and run create -> AWB -> label."""
    service = ShipmentService(db)
    try:
        shipment = await service.create_shipment(
            order_ids=data.order_ids,
            weight_kg=data.weight_kg,
            courier_id=data.courier_id,
            length_cm=data.length_cm,
            breadth_cm=data.breadth_cm,
            height_cm=data.height_cm,
            idempotency_key=data.idempotency_key,
            agent_id=current_agent.id,
        )
        return _shipment_to_response(shipment)
    except ShipmentError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ShiprocketAPIError as e:
        _raise_sr(e)


@router.get("/{shipment_id}", response_model=ShipmentResponse)
async def get_shipment(
    shipment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    shipment = await ShipmentService(db).get_shipment(shipment_id)
    if not shipment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found")
    return _shipment_to_response(shipment)


@router.post("/{shipment_id}/retry", response_model=ShipmentResponse)
async def retry_shipment(
    shipment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Resume a failed/partial shipment from its last successful step."""
    service = ShipmentService(db)
    try:
        return _shipment_to_response(await service.retry_shipment(shipment_id))
    except ShipmentError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ShiprocketAPIError as e:
        _raise_sr(e)


@router.post("/{shipment_id}/pickup", response_model=ShipmentResponse)
async def schedule_pickup(
    shipment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    service = ShipmentService(db)
    try:
        return _shipment_to_response(await service.schedule_pickup(shipment_id))
    except ShipmentError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ShiprocketAPIError as e:
        _raise_sr(e)


@router.post("/{shipment_id}/documents", response_model=ShipmentResponse)
async def generate_documents(
    shipment_id: UUID,
    data: ShipmentDocumentsRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    service = ShipmentService(db)
    try:
        return _shipment_to_response(
            await service.generate_documents(
                shipment_id, manifest=data.manifest, invoice=data.invoice, label=data.label
            )
        )
    except ShipmentError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ShiprocketAPIError as e:
        _raise_sr(e)


@router.post("/{shipment_id}/cancel", response_model=ShipmentResponse)
async def cancel_shipment(
    shipment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    service = ShipmentService(db)
    try:
        return _shipment_to_response(await service.cancel_shipment(shipment_id))
    except ShipmentError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ShiprocketAPIError as e:
        _raise_sr(e)


@router.post("/{shipment_id}/refresh-tracking", response_model=ShipmentResponse)
async def refresh_tracking(
    shipment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Pull the latest tracking from Shiprocket on demand and apply it."""
    from app.integrations.shiprocket_client import shiprocket_client

    service = ShipmentService(db)
    shipment = await service.get_shipment(shipment_id)
    if not shipment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found")
    if shipment.provider == "dtdc":
        from app.models.dtdc import DtdcIntent
        from app.services.dtdc_service import now
        from sqlalchemy import select
        intent = (await db.execute(select(DtdcIntent).where(DtdcIntent.shipment_id == shipment_id).with_for_update())).scalar_one()
        if intent.state in ("booked", "uncertain") and (not intent.next_run_at or (intent.next_run_at - now()).total_seconds() > 300):
            intent.next_run_at = now()
            await db.commit()
        return _shipment_to_response(shipment)
    if not shipment.shiprocket_shipment_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Shipment has no AWB yet")

    try:
        data = await shiprocket_client.track_by_shipment(shipment.shiprocket_shipment_id)
    except ShiprocketAPIError as e:
        _raise_sr(e)

    tracking = data.get("tracking_data") or {}
    track_rows = tracking.get("shipment_track") or []
    first = track_rows[0] if track_rows else {}
    payload = {
        "awb": shipment.awb_code or first.get("awb_code"),
        "sr_order_id": shipment.shiprocket_order_id,
        "shipment_status_id": tracking.get("shipment_status"),
        "scans": tracking.get("shipment_track_activities") or [],
        "etd": first.get("edd"),
    }
    await service.apply_tracking_update(payload)
    return _shipment_to_response(await service.get_shipment(shipment_id))


@router.post("/{shipment_id}/print", response_model=PrintJobResponse)
async def print_label(
    shipment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Queue this shipment's label to print on the office printer."""
    try:
        job = await PrintJobService(db).create_job(shipment_id, current_agent.id)
        return PrintJobResponse.model_validate(job)
    except PrintJobError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/{shipment_id}/print-jobs", response_model=PrintJobListResponse)
async def list_print_jobs(
    shipment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Recent print jobs for a shipment (for the live status pill)."""
    jobs = await PrintJobService(db).list_jobs_for_shipment(shipment_id)
    return PrintJobListResponse(jobs=[PrintJobResponse.model_validate(j) for j in jobs])
