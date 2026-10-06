"""Administrator trial invitation and read-only inbound collection monitoring."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.config import settings
from app.core.database import get_db
from app.models.brand import Brand
from app.models.order import Order
from app.models.shiprocket_pickup import ShiprocketPickupIntent, ShiprocketPickupStep
from app.schemas.shiprocket_pickup import ForwardPickupTrial
from app.services import shiprocket_pickup_service as service

router = APIRouter(prefix="/forward-pickups", tags=["Inbound pickup"], dependencies=[Depends(require_admin)])


def trial_url(intent):
    return "https://shiprocket.carboncraft.in/pickup/forward/" + service.token_for(intent)


@router.get("")
async def status(db: AsyncSession = Depends(get_db)):
    rows = list(await db.scalars(select(ShiprocketPickupIntent)
        .order_by(ShiprocketPickupIntent.created_at.desc()).limit(100)))
    order_ids = [row.order_id for row in rows if row.order_id]
    numbers = dict((await db.execute(select(Order.id, Order.order_number).where(Order.id.in_(order_ids)))).all()) if order_ids else {}
    steps = {}
    if rows:
        for step in await db.scalars(select(ShiprocketPickupStep).where(
                ShiprocketPickupStep.intent_id.in_([row.id for row in rows])).order_by(ShiprocketPickupStep.created_at)):
            steps.setdefault(step.intent_id, []).append({"step": step.step.split(":", 1)[0],
                "state": step.state, "updated_at": step.updated_at})
    return {
        "enabled": settings.sr_forward_pickup_enabled,
        "mode": "production" if settings.sr_forward_pickup_enabled else "founder_trial",
        "trial_enabled": settings.sr_forward_pickup_trial_enabled,
        "seller_session": {"state": "broker_configured" if settings.sr_pickup_broker_url and settings.sr_pickup_broker_token else "not_configured"},
        "intents": [{**service.view(row), "id": str(row.id),
            "order_number": numbers.get(row.order_id), "trial_url": trial_url(row),
            "steps": steps.get(row.id, [])} for row in rows],
    }


@router.post("/trials", status_code=201)
async def create_trial(body: ForwardPickupTrial, db: AsyncSession = Depends(get_db)):
    brand_id = await db.scalar(select(Brand.id).where(Brand.slug == "carboncraft", Brand.is_active.is_(True)))
    intent = await service.create_trial(db, brand_id, body.model_dump())
    return {"url": trial_url(intent), "intent": {**service.view(intent), "id": str(intent.id)}}


@router.get("/{intent_id}/label")
async def label(intent_id: UUID, db: AsyncSession = Depends(get_db)):
    intent = await db.get(ShiprocketPickupIntent, intent_id)
    if not intent:
        raise HTTPException(404, "Pickup request not found")
    pdf = await service.label_bytes(db, intent)
    return Response(pdf, media_type="application/pdf", headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Disposition": 'attachment; filename="carboncraft-pickup-label.pdf"',
    })
