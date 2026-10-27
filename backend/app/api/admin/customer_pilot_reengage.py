"""Admin control of budgeted re-engagement. Spend is capped server-side."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.database import get_db
from app.services import customer_pilot as pilot, customer_pilot_reengage as reengage

router = APIRouter(prefix="/customer-pilot/reengage", tags=["Customer Pilot"], dependencies=[Depends(require_admin)])
# Founder-approved ceiling (2026-10-27): no setting can raise monthly spend above this.
MAX_MONTHLY_BUDGET_PAISE = 300_000


class ReengageConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool
    tiers: list[int] = Field(min_length=1, max_length=4)
    daily_cap: int = Field(ge=1, le=200)
    monthly_budget_paise: int = Field(ge=0, le=MAX_MONTHLY_BUDGET_PAISE)


@router.get("")
async def overview(db: AsyncSession = Depends(get_db)):
    cfg = await pilot.config(db)
    return await reengage.stats(db, cfg)


@router.get("/preview")
async def preview(db: AsyncSession = Depends(get_db)):
    """Who the next run would message, without sending. First names only."""
    from app.models import Customer
    cfg = await pilot.config(db)
    rows = (await reengage.candidates(db, cfg))[:25]
    items = []
    for row in rows:
        customer = await db.get(Customer, row['customer_id'])
        items.append({'conversation_id': str(row['conversation_id']), 'tier': row['tier'],
                      'tier_label': reengage.TIERS[row['tier']], 'template': reengage.TEMPLATES[row['tier']],
                      'greeting': reengage.first_name(customer.name if customer else None),
                      'quiet_since': row['last_customer_at'].isoformat()})
    return {'items': items}


@router.post("/config")
async def configure(body: ReengageConfig, db: AsyncSession = Depends(get_db)):
    if any(t not in reengage.TIERS for t in body.tiers):
        from fastapi import HTTPException
        raise HTTPException(422, 'Unknown tier')
    from app.models.settings import SystemSettings
    from sqlalchemy import select
    row = await db.scalar(select(SystemSettings).where(SystemSettings.id == 1).with_for_update())
    current = dict(row.customer_pilot or {})
    current['reengage'] = {**(current.get('reengage') or {}), **body.model_dump(),
                           'tiers': sorted(set(body.tiers))}
    row.customer_pilot = current
    await db.commit()
    return await reengage.stats(db, await pilot.config(db))
