"""Authenticated CRM controls for outward DTDC bookings."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_agent, require_agent_or_admin
from app.core.database import get_db
from app.core.config import settings
from app.models.agent import Agent
from app.models.dtdc import DtdcIntent
from app.schemas.dtdc import OutboundParcel, DeliveryAddress
from app.services.dtdc_service import DtdcService, now

router = APIRouter(prefix='/dtdc', tags=['DTDC outward'], dependencies=[Depends(require_agent_or_admin)])


@router.get('/config')
async def config(db: AsyncSession = Depends(get_db)):
    return dict(enabled=settings.dtdc_enabled and bool(settings.dtdc_api_key),
        cod_enabled=settings.dtdc_cod_enabled, brand_slug=settings.dtdc_brand_slug,
        inventory=await DtdcService(db).inventory(),
        docket_check='carrier_history_before_submission',
        delivery_otp={'capability': 'not_verified', 'enforced': False})


@router.get('/orders/{order_id}')
async def get_intent(order_id: UUID, db: AsyncSession = Depends(get_db)):
    intent = (await db.execute(select(DtdcIntent).where(DtdcIntent.order_id == order_id))).scalar_one_or_none()
    return await DtdcService(db).summary(intent) if intent else None


@router.post('/orders/{order_id}/address-link')
async def create_link(order_id: UUID, data: OutboundParcel, db: AsyncSession = Depends(get_db),
                      agent: Agent = Depends(get_current_agent)):
    service = DtdcService(db)
    intent, url = await service.prepare(order_id, data, agent.id)
    return {**await service.summary(intent), 'url': url}


@router.post('/intents/{intent_id}/submit', status_code=202)
async def submit(intent_id: UUID, data: DeliveryAddress, db: AsyncSession = Depends(get_db)):
    service = DtdcService(db)
    return await service.summary(await service.submit(intent_id, data))


@router.post('/intents/{intent_id}/revoke')
async def revoke(intent_id: UUID, db: AsyncSession = Depends(get_db)):
    await DtdcService(db).revoke(intent_id)
    return {'success': True}


@router.post('/intents/{intent_id}/refresh')
async def refresh(intent_id: UUID, db: AsyncSession = Depends(get_db)):
    intent = (await db.execute(select(DtdcIntent).where(DtdcIntent.id == intent_id).with_for_update())).scalar_one_or_none()
    if not intent:
        raise HTTPException(404, 'Shipping request not found')
    if intent.state not in ('booked', 'uncertain', 'awaiting_stock'):
        raise HTTPException(409, 'This operation needs review; booking will not be repeated')
    if intent.next_run_at and intent.next_run_at > now() and intent.state == 'uncertain':
        return await DtdcService(db).summary(intent)
    if intent.state == 'awaiting_stock':
        from app.services.dtdc_service import ensure_enabled
        ensure_enabled()
        await DtdcService(db).allocate(intent)
    else:
        # Do not break an active worker lease. Idle booked rows are polled by cron.
        if not intent.next_run_at or (intent.next_run_at - now()).total_seconds() > 300:
            intent.next_run_at = now()
    await db.commit()
    return await DtdcService(db).summary(intent)


@router.get('/shipments/{shipment_id}/label')
async def label(shipment_id: UUID, db: AsyncSession = Depends(get_db)):
    data = await DtdcService(db).label_bytes(shipment_id)
    return Response(data, media_type='application/pdf', headers={
        'Cache-Control': 'private, no-store',
        'Content-Disposition': f'attachment; filename="dtdc-{shipment_id}.pdf"'})
