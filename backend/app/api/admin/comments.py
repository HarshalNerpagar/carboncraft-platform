"""
CarbonCraft Admin API - Instagram Comment Moderation (Comment Sentinel)

Dashboard endpoints for the comment review queue + audit log + denylist editor:
- GET    /admin/comments            list/filter comments (review queue + audit log)
- GET    /admin/comments/stats      counts by status + risk category
- GET    /admin/comments/denylist   current editable brand @-handle denylist
- PUT    /admin/comments/denylist   replace the denylist
- POST   /admin/comments/{id}/action  manual delete / hide / unhide / keep
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.database import get_db
from app.integrations.instagram_client import InstagramAPIError, instagram_client_for
from app.models.agent import Agent
from app.models.channel import Channel
from app.models.comment import Comment, CommentRiskCategory, CommentStatus
from app.services.settings_service import settings_service

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/comments", tags=["Comment Moderation"])


@router.get("")
async def list_comments(
    status_filter: Optional[str] = Query(None, alias="status"),
    risk_category: Optional[str] = None,
    channel_id: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """List comments with optional filters (review queue + audit log)."""
    conds = []
    if status_filter:
        try:
            conds.append(Comment.status == CommentStatus(status_filter))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"invalid status: {status_filter}")
    if risk_category:
        try:
            conds.append(Comment.risk_category == CommentRiskCategory(risk_category))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"invalid risk_category: {risk_category}")
    if channel_id:
        try:
            conds.append(Comment.channel_id == UUID(channel_id))
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid channel_id")
    if q:
        conds.append(Comment.text.ilike(f"%{q}%"))

    count_q = select(func.count()).select_from(Comment)
    rows_q = select(Comment)
    for c in conds:
        count_q = count_q.where(c)
        rows_q = rows_q.where(c)

    total = (await db.execute(count_q)).scalar() or 0
    rows = (
        await db.execute(rows_q.order_by(Comment.created_at.desc()).limit(limit).offset(offset))
    ).scalars().all()
    return {
        "items": [c.to_dict() for c in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/stats")
async def comment_stats(
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """Counts by status and risk category (dashboard header)."""
    by_status_rows = (
        await db.execute(select(Comment.status, func.count()).group_by(Comment.status))
    ).all()
    by_risk_rows = (
        await db.execute(
            select(Comment.risk_category, func.count())
            .where(Comment.risk_category.isnot(None))
            .group_by(Comment.risk_category)
        )
    ).all()
    by_status = {(s.value if s else "unknown"): n for s, n in by_status_rows}
    by_risk = {(r.value if r else "unknown"): n for r, n in by_risk_rows}
    return {"by_status": by_status, "by_risk": by_risk, "total": sum(by_status.values())}


@router.get("/denylist")
async def get_denylist(
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """The editable brand @-handle denylist (added to the built-in list)."""
    s = await settings_service.get_settings(db)
    return {"handles": getattr(s, "comment_brand_denylist", None) or []}


class DenylistUpdate(BaseModel):
    handles: list[str] = Field(default_factory=list)


@router.put("/denylist")
async def set_denylist(
    body: DenylistUpdate,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """Replace the editable denylist (handles normalized: no '@', lowercased, deduped)."""
    normalized = sorted({h.strip().lstrip("@").lower() for h in body.handles if h and h.strip()})
    await settings_service.update_settings(
        db, {"comment_brand_denylist": normalized}, updated_by_id=admin.id
    )
    return {"handles": normalized}


class ActionRequest(BaseModel):
    action: str  # delete | hide | unhide | keep


@router.post("/{comment_id}/action")
async def moderate_comment(
    comment_id: str,
    body: ActionRequest,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """Apply a manual moderation action to a comment (and to Instagram)."""
    try:
        cid = UUID(comment_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid comment_id")

    comment = (
        await db.execute(select(Comment).where(Comment.id == cid))
    ).scalar_one_or_none()
    if not comment:
        raise HTTPException(status_code=404, detail="comment not found")

    channel = (
        await db.execute(select(Channel).where(Channel.id == comment.channel_id))
    ).scalar_one_or_none()
    if not channel:
        raise HTTPException(status_code=404, detail="channel not found")

    client = instagram_client_for(channel)
    action = (body.action or "").lower()
    try:
        if action == "delete":
            await client.delete_comment(comment.ig_comment_id)
            comment.status = CommentStatus.DELETED
            comment.action_taken = "deleted"
        elif action == "hide":
            await client.hide_comment(comment.ig_comment_id, hide=True)
            comment.status = CommentStatus.HIDDEN
            comment.action_taken = "hidden"
        elif action == "unhide":
            await client.hide_comment(comment.ig_comment_id, hide=False)
            comment.status = CommentStatus.KEPT
            comment.action_taken = "kept"
        elif action == "keep":
            comment.status = CommentStatus.KEPT
            comment.action_taken = "kept"
        else:
            raise HTTPException(status_code=400, detail=f"unknown action: {body.action}")
    except InstagramAPIError as e:
        await db.rollback()
        raise HTTPException(status_code=502, detail=f"Instagram API error: {e}")

    comment.classified_by = "human"
    comment.moderated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(comment)
    logger.info("comment manually moderated", comment_id=comment_id, action=action, by=str(admin.id))
    return comment.to_dict()
