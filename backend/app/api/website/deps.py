"""
CarbonCraft AI System - Website API Dependencies

Resolves the brand a website request belongs to. The APIKeyMiddleware has already
authenticated the X-API-Key and stamped request.state.brand_slug; here we load the
Brand row so endpoints can scope products/orders/payments to it.
"""

import structlog
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Brand, Channel
from app.models.conversation import ConversationChannel

logger = structlog.get_logger(__name__)


async def get_brand_whatsapp_channel(db: AsyncSession, brand_id) -> "Channel | None":
    """Return a brand's primary active WhatsApp channel (for outbound sends), or None."""
    result = await db.execute(
        select(Channel).where(
            Channel.brand_id == brand_id,
            Channel.channel_type == ConversationChannel.WHATSAPP,
            Channel.is_active.is_(True),
        )
    )
    return result.scalars().first()


async def get_website_brand(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Brand:
    """
    Resolve the active Brand for this website request.

    Defaults to 'carboncraft' if the middleware didn't stamp a slug (e.g. the
    shared key path), preserving existing CarbonCraft behaviour.
    """
    brand_slug = getattr(request.state, "brand_slug", None) or "carboncraft"
    result = await db.execute(
        select(Brand).where(Brand.slug == brand_slug, Brand.is_active.is_(True))
    )
    brand = result.scalar_one_or_none()
    if brand is None:
        logger.error("Website request for unknown/inactive brand", brand_slug=brand_slug)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown brand for this API key",
        )
    return brand
