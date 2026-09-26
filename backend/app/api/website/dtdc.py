"""Order-scoped address links. GET never allocates or books a docket."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.queue.client import get_arq_pool
from app.schemas.dtdc import DeliveryAddress
from app.services.dtdc_service import DtdcService, digest

router = APIRouter(prefix='/delivery-address', tags=['Delivery address'])


async def throttle(token: str):
    # Distributed per-token limit. A Redis outage leaves booking disabled, not unbounded.
    try:
        redis = await get_arq_pool()
        key = 'delivery-limit:' + digest(token)
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, 60)
        if count > 30:
            raise HTTPException(429, 'Please wait a minute and try again')
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, 'Address service temporarily unavailable') from None


def private(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Robots-Tag'] = 'noindex, nofollow'


@router.get('/{token}')
async def status(token: str, response: Response, db: AsyncSession = Depends(get_db)):
    await throttle(token)
    private(response)
    service = DtdcService(db)
    return await service.summary(await service.by_token(token), public=True)


@router.post('/{token}', status_code=202)
async def submit(token: str, data: DeliveryAddress, response: Response, db: AsyncSession = Depends(get_db)):
    await throttle(token)
    private(response)
    service = DtdcService(db)
    intent = await service.by_token(token)
    # submit rechecks token under the booking lock to close revocation/reissue races.
    intent = await service.submit(intent.id, data, token=token)
    return await service.summary(intent, public=True)
