"""Admin control of the IG Lead Bridge: switches, text approval, review, reels, funnel."""
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.database import get_db
from app.models import Channel
from app.models.conversation import ConversationChannel
from app.models.ig_bridge import IgBridgeAction, IgReel
from app.services import ig_bridge, ig_bridge_texts as T

router = APIRouter(prefix="/instagram-bridge", tags=["Instagram bridge"], dependencies=[Depends(require_admin)])


def _who(agent) -> str:
    return (getattr(agent, "name", None) or getattr(agent, "email", None) or "admin")[:80]


def _row(a: IgBridgeAction) -> dict:
    return {k: (v.isoformat() if isinstance(v, datetime) else str(v) if isinstance(v, UUID) else v)
            for k, v in ((c, getattr(a, c)) for c in (
                "id", "source", "kind", "intent", "reason", "status", "mode", "media_id", "comment_id",
                "conversation_id", "text_key", "text", "handoff_code", "scheduled_at", "sent_at", "approved_by",
                "error_code", "error_detail", "created_at"))}


@router.get("")
async def overview(db: AsyncSession = Depends(get_db)):
    state = await ig_bridge.get_state(db)
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    counts = dict((await db.execute(select(IgBridgeAction.kind, func.count()).where(
        IgBridgeAction.created_at >= since).group_by(IgBridgeAction.kind))).all())
    statuses = dict((await db.execute(select(IgBridgeAction.status, func.count()).where(
        IgBridgeAction.created_at >= since).group_by(IgBridgeAction.status))).all())
    ch = await db.scalar(select(Channel).where(Channel.channel_type == ConversationChannel.INSTAGRAM,
                                               Channel.is_active.is_(True)).limit(1))
    approved = state.approved_texts or {}
    return {
        "mode": state.mode, "paused": state.paused, "pause_reason": state.pause_reason,
        "paused_at": state.paused_at.isoformat() if state.paused_at else None,
        "backoff_until": state.backoff_until.isoformat() if state.backoff_until else None,
        "comments_enabled": state.comments_enabled, "comment_flow": state.comment_flow,
        "caps": ig_bridge.caps(state),
        "texts_approved": sum(approved.get(k) == T.text_hash(k) for k in T.TEXTS), "texts_total": len(T.TEXTS),
        "last_24h": {"by_kind": counts, "by_status": statuses},
        "token_expires_at": ch.token_expires_at.isoformat() if ch and ch.token_expires_at else None,
    }


class Switches(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Optional[Literal["off", "shadow", "assist", "auto"]] = None
    comments_enabled: Optional[bool] = None
    comment_flow: Optional[Literal["two_step", "one_step"]] = None
    caps: Optional[dict] = None


@router.post("/switches")
async def switches(body: Switches, db: AsyncSession = Depends(get_db), agent=Depends(require_admin)):
    state = await ig_bridge.get_state(db, lock=True)
    if body.mode is not None:
        state.mode = body.mode
    if body.comments_enabled is not None:
        state.comments_enabled = body.comments_enabled
    if body.comment_flow is not None:
        state.comment_flow = body.comment_flow
    if body.caps is not None:
        bad = [k for k, v in body.caps.items() if k not in ig_bridge.DEFAULT_CAPS or not isinstance(v, int) or v < 0]
        if bad:
            raise HTTPException(422, f"Unknown or invalid caps: {bad}")
        state.settings = {**(state.settings or {}), **body.caps}
    state.updated_by, state.updated_at = _who(agent), datetime.now(timezone.utc)
    await db.commit()
    return await overview(db)


class PauseBody(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@router.post("/pause")
async def pause(body: PauseBody, db: AsyncSession = Depends(get_db), agent=Depends(require_admin)):
    await ig_bridge.pause(db, f"{body.reason} (by {_who(agent)})", actor=_who(agent))
    return await overview(db)


@router.post("/resume")
async def resume(db: AsyncSession = Depends(get_db), agent=Depends(require_admin)):
    await ig_bridge.resume(db, actor=_who(agent))
    return await overview(db)


@router.get("/texts")
async def texts(db: AsyncSession = Depends(get_db)):
    approved = (await ig_bridge.get_state(db)).approved_texts or {}
    return {"texts": [{**t, "approved": approved.get(t["key"]) == t["version"]} for t in T.catalogue()]}


class ApproveTexts(BaseModel):
    keys: list[str] = Field(min_length=1)


@router.post("/texts/approve")
async def approve_texts(body: ApproveTexts, db: AsyncSession = Depends(get_db), agent=Depends(require_admin)):
    catalogue = {t["key"]: t for t in T.catalogue()}
    unknown = [k for k in body.keys if k not in catalogue]
    dirty = [k for k in body.keys if k in catalogue and catalogue[k]["lint"]]
    if unknown or dirty:
        raise HTTPException(422, {"unknown": unknown, "lint_failed": dirty})
    state = await ig_bridge.get_state(db, lock=True)
    state.approved_texts = {**(state.approved_texts or {}), **{k: catalogue[k]["version"] for k in body.keys}}
    state.updated_by, state.updated_at = _who(agent), datetime.now(timezone.utc)
    await db.commit()
    return await texts(db)


@router.get("/actions")
async def actions(status: Optional[str] = None, kind: Optional[str] = None, source: Optional[str] = None,
                  limit: int = Query(100, ge=1, le=500), db: AsyncSession = Depends(get_db)):
    q = select(IgBridgeAction).order_by(IgBridgeAction.created_at.desc()).limit(limit)
    for col, val in ((IgBridgeAction.status, status), (IgBridgeAction.kind, kind), (IgBridgeAction.source, source)):
        if val:
            q = q.where(col == val)
    return {"items": [_row(a) for a in (await db.execute(q)).scalars()]}


@router.post("/actions/{action_id}/approve")
async def approve_action(action_id: UUID, db: AsyncSession = Depends(get_db), agent=Depends(require_admin)):
    a = await db.scalar(select(IgBridgeAction).where(IgBridgeAction.id == action_id).with_for_update())
    if a is None or a.status != "awaiting_approval":
        raise HTTPException(409, "Not awaiting approval")
    a.status, a.approved_by, a.scheduled_at = "planned", _who(agent), datetime.now(timezone.utc)
    await db.commit()
    return _row(a)


@router.post("/actions/{action_id}/skip")
async def skip_action(action_id: UUID, db: AsyncSession = Depends(get_db), agent=Depends(require_admin)):
    a = await db.scalar(select(IgBridgeAction).where(IgBridgeAction.id == action_id).with_for_update())
    if a is None or a.status not in ("awaiting_approval", "planned", "shadow"):
        raise HTTPException(409, "Nothing to skip")
    a.status, a.approved_by, a.error_detail = "skipped", _who(agent), "skipped by a person"
    await db.commit()
    return _row(a)


class ReelBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    media_id: str = Field(min_length=5, max_length=64)
    keyword: Optional[str] = Field(None, max_length=40)
    aliases: list[str] = []
    card_name: Optional[str] = Field(None, max_length=80)
    fact_line: Optional[str] = Field(None, max_length=160)
    mira_brief: Optional[str] = None
    permalink: Optional[str] = None
    active: bool = True


@router.get("/reels")
async def reels(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(IgReel).order_by(IgReel.created_at.desc()))).scalars()
    return {"items": [{"media_id": r.media_id, "keyword": r.keyword, "aliases": r.aliases, "card_name": r.card_name,
                       "fact_line": r.fact_line, "active": r.active, "permalink": r.permalink} for r in rows]}


@router.post("/reels")
async def upsert_reel(body: ReelBody, db: AsyncSession = Depends(get_db), agent=Depends(require_admin)):
    if body.fact_line:
        problems = T.lint(body.fact_line)
        if problems:
            raise HTTPException(422, {"fact_line": problems})
    row = await db.scalar(select(IgReel).where(IgReel.media_id == body.media_id).with_for_update())
    if row is None:
        row = IgReel(media_id=body.media_id, created_by=_who(agent))
        db.add(row)
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    row.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return await reels(db)


@router.get("/funnel")
async def funnel(days: int = Query(14, ge=1, le=120), db: AsyncSession = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    return {"since": since.isoformat(), "reels": [
        {k: (float(v) if hasattr(v, "is_finite") else v) for k, v in r.items()} for r in await ig_bridge.funnel(db, since)]}


@router.get("/junk-senders")
async def junk_senders(days: int = Query(30, ge=1, le=180), minimum: int = Query(2, ge=1),
                       db: AsyncSession = Depends(get_db)):
    """Repeat junk senders, to block by hand in the Instagram app (the API cannot block)."""
    rows = await ig_bridge.junk_senders(db, days=days, minimum=minimum)
    return {"items": [{**r, "last_seen": r["last_seen"].isoformat() if r.get("last_seen") else None} for r in rows]}
