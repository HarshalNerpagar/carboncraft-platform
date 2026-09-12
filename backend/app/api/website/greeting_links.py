"""Public fixed-destination redirect and administrator-only aggregate report."""

from uuid import UUID
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.database import get_db
from app.services.greeting_click_tracking import (
    aggregate_report, classify_request, record_link_request, verify_token,
)

router = APIRouter(prefix="/greeting-links", tags=["greeting-links"])


@router.get("/report")
async def greeting_click_report(
    days: int = Query(30, ge=1, le=365),
    include_preview: bool = False,
    run_id: UUID | None = None,
    kind: Literal["video", "designs", "amex"] = "video",
    db: AsyncSession = Depends(get_db),
    admin=Depends(require_admin),
):
    return await aggregate_report(db, days=days, include_preview=include_preview,
                                  run_id=str(run_id) if run_id else None, kind=kind)


@router.api_route("/{token}", methods=["GET", "HEAD"])
async def open_order_guide(token: str, request: Request, background_tasks: BackgroundTasks):
    try:
        link = verify_token(token)
    except ValueError:
        raise HTTPException(status_code=404, detail="Link not found") from None
    # Starlette sends the full redirect response BEFORE awaiting these tasks.
    # Neither a database outage nor a slow analytics write delays Location.
    background_tasks.add_task(record_link_request, link, classify_request(request.method, request.headers))
    return RedirectResponse(
        link.destination_url, status_code=302,
        headers={"Cache-Control": "no-store, max-age=0", "Referrer-Policy": "no-referrer",
                 "X-Robots-Tag": "noindex, nofollow"},
    )
