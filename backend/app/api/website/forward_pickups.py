"""Invited forward pickup flow. Read-only status never sends a code or books."""
import hashlib

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.api.website.deps import get_website_brand
from app.models.brand import Brand
from app.queue.client import get_arq_pool
from app.schemas.shiprocket_pickup import ForwardPickupAddress, ForwardPickupOtp
from app.services import shiprocket_pickup_service as service

router = APIRouter(prefix="/pickups", tags=["Customer collection"])


def private(response):
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"


async def throttle(token, action):
    try:
        redis = await get_arq_pool()
        digest = hashlib.sha256(token.encode()).hexdigest()
        key = f"forward-pickup-limit:{action}:{digest}"
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, 60)
        limit = 40 if action == "status" else 6
        if count > limit:
            raise HTTPException(429, "Please wait a minute and try again")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Pickup service is temporarily unavailable") from None


async def resolve(db, token, brand):
    intent = await service.resolve_token(db, token)
    if intent.brand_id != brand.id:
        raise HTTPException(404, "Pickup request not found")
    return intent


@router.get("/{token}")
async def status(token: str, response: Response, db: AsyncSession = Depends(get_db), brand: Brand = Depends(get_website_brand)):
    await throttle(token, "status")
    private(response)
    return service.view(await resolve(db, token, brand))


@router.post("/{token}/confirm", status_code=202)
async def confirm(token: str, body: ForwardPickupAddress, response: Response,
                  db: AsyncSession = Depends(get_db), brand: Brand = Depends(get_website_brand)):
    await throttle(token, "confirm")
    private(response)
    intent = await resolve(db, token, brand)
    address = body.model_dump(exclude={"ready", "expected_digest"})
    intent = await service.confirm(db, intent, address, body.ready, body.expected_digest)
    return service.view(intent)


@router.post("/{token}/otp/request", status_code=202)
async def request_code(token: str, response: Response, db: AsyncSession = Depends(get_db), brand: Brand = Depends(get_website_brand)):
    await throttle(token, "request_code")
    private(response)
    intent = await service.request_otp(db, await resolve(db, token, brand))
    return service.view(intent)


@router.post("/{token}/otp/verify", status_code=202)
async def verify_code(token: str, body: ForwardPickupOtp, response: Response,
                      db: AsyncSession = Depends(get_db), brand: Brand = Depends(get_website_brand)):
    await throttle(token, "verify_code")
    private(response)
    # The code is transmitted directly; no journey/chat/audit body is generated.
    intent = await service.verify_otp(db, await resolve(db, token, brand), body.code)
    return service.view(intent)


@router.get("/{token}/label")
async def label(token: str, db: AsyncSession = Depends(get_db), brand: Brand = Depends(get_website_brand)):
    await throttle(token, "label")
    intent = await resolve(db, token, brand)
    pdf = await service.label_bytes(db, intent)
    return Response(pdf, media_type="application/pdf", headers={
        "Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff", "X-Robots-Tag": "noindex, nofollow",
        "Content-Disposition": 'attachment; filename="metalexpress-pickup-label.pdf"' if brand.slug == "metalexpress" else 'attachment; filename="carboncraft-pickup-label.pdf"',
    })
