"""
CarbonCraft AI System - Ads Engine API

One endpoint, one direction: the ads engine (`/opt/carboncraft-ads`) owns the Meta
token and pushes readable ad/adset/campaign names into `meta_ad_labels`, so the CRM
inbox can answer "which ad did this come from?" without ever holding a Meta token or
making a Graph call itself.

Auth: `Authorization: Bearer <ads_bridge_token>`, compared with `hmac.compare_digest`
and FAILING CLOSED when the token is unset — the same shape as `app/api/bridge.py`.

Mounted at `/api/v1/ads/*`, which is added to `APIKeyMiddleware.EXEMPT_PREFIXES` so
the bearer auth here doesn't collide with the website X-API-Key check.
"""

import hmac
from typing import List, Optional

import structlog
from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.models import MetaAdLabel

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/api/v1/ads", tags=["Ads Engine"])

def _unauthorized() -> JSONResponse:
    """A FRESH 401 per call.

    Deliberately not a module-level singleton: this app runs CORS and rate-limit
    middleware that mutate response headers, and a shared Response instance would
    carry one request's headers into the next.
    """
    return JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED, content={"status": "unauthorized"}
    )

# One push carries at most this many labels; the ads engine pages beyond it.
MAX_LABELS_PER_CALL = 500


def _authorized(request: Request) -> bool:
    """Bearer-token check against `ads_bridge_token`, fail-closed when unset."""
    secret = settings.ads_bridge_token
    if not secret:
        logger.warning("ads_bridge_token not configured — refusing ads request (fail-closed)")
        return False
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return False
    return hmac.compare_digest(token, secret)


class AdLabel(BaseModel):
    """One Meta ad's readable names. Lengths mirror the `meta_ad_labels` columns."""

    ad_id: str = Field(..., min_length=1, max_length=64)
    ad_name: Optional[str] = Field(default=None, max_length=255)
    adset_name: Optional[str] = Field(default=None, max_length=255)
    campaign_name: Optional[str] = Field(default=None, max_length=255)
    creative_slug: Optional[str] = Field(default=None, max_length=64)


class AdLabelsRequest(BaseModel):
    labels: List[AdLabel] = Field(..., max_length=MAX_LABELS_PER_CALL)


class AdLabelsResponse(BaseModel):
    upserted: int


@router.post("/labels", response_model=AdLabelsResponse)
async def upsert_ad_labels(
    data: AdLabelsRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Upsert Meta ad labels on `ad_id`, refreshing `updated_at` on every touch."""
    if not _authorized(request):
        return _unauthorized()

    # Collapse duplicates within the batch (last one wins). Postgres refuses an
    # ON CONFLICT DO UPDATE that would touch the same row twice in one statement, so
    # a repeated ad_id in the engine's payload must not be able to fail the whole push.
    rows = {label.ad_id: label.model_dump() for label in data.labels}
    if not rows:
        return AdLabelsResponse(upserted=0)

    stmt = pg_insert(MetaAdLabel).values(list(rows.values()))
    stmt = stmt.on_conflict_do_update(
        index_elements=[MetaAdLabel.ad_id],
        set_={
            "ad_name": stmt.excluded.ad_name,
            "adset_name": stmt.excluded.adset_name,
            "campaign_name": stmt.excluded.campaign_name,
            "creative_slug": stmt.excluded.creative_slug,
            "updated_at": func.now(),
        },
    )
    await db.execute(stmt)
    await db.commit()

    logger.info("Ad labels upserted", count=len(rows))
    return AdLabelsResponse(upserted=len(rows))
