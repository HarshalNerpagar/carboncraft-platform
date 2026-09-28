"""Founder-pilot review desk. No global rollout or commercial execution controls."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task
from app.services import customer_pilot as pilot

router = APIRouter(prefix="/customer-pilot", tags=["Founder pilot"], dependencies=[Depends(require_admin)])


@router.get("")
async def overview(db=Depends(get_db)):
    cfg = await pilot.config(db)
    sessions = (await db.execute(select(Session).order_by(Session.updated_at.desc()).limit(20))).scalars().all()
    tasks = (await db.execute(select(Task).order_by(Task.created_at.desc()).limit(100))).scalars().all()
    runs = (await db.execute(select(Run).order_by(Run.created_at.desc()).limit(50))).scalars().all()
    assets = {item["id"]: item for item in pilot.catalogue()}
    return {"enabled": cfg.get("enabled") is True, "configured": bool(cfg.get("recipient") and cfg.get("channel_id")),
        "recipient_masked": "•••• " + cfg["recipient"][-4:] if cfg.get("recipient") else None,
        "model": cfg.get("model"), "mode": "simulation",
        "real_payments": bool(cfg.get("real_payments")), "native_payment_ready": bool(cfg.get("native_payment", {}).get("ready")),
        "sessions": [{key: getattr(s, key) for key in ("id", "conversation_id", "status", "owner", "updated_at", "summary", "last_error", "last_inbound_at", "last_reply_at")} for s in sessions],
        "tasks": [{key: getattr(t, key) for key in ("id", "session_id", "kind", "title", "summary", "status", "created_at", "resolution_note")} for t in tasks],
        "recent_runs": [{"id": r.id, "session_id": r.session_id, "status": r.status, "created_at": r.created_at,
            "reply": (r.proposal or {}).get("rendered_reply", (r.proposal or {}).get("reply")), "quote": r.quote,
            "metrics": (r.proposal or {}).get("_runtime"),
            "designs": [assets.get(d, {"id": d}) for d in (r.proposal or {}).get("design_ids", [])],
            "tasks": (r.proposal or {}).get("tasks", []), "error": r.error, "latency_ms": r.latency_ms} for r in runs]}


class Control(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["pause", "resume"]


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=1, max_length=1200)


@router.post("/sessions/{session_id}/control")
async def control(session_id: UUID, body: Control, db=Depends(get_db)):
    conv, session = await pilot.lock_session(db, session_id)
    if body.action == "resume":
        if not await pilot.scoped(db, await pilot.config(db), conv):
            raise HTTPException(409, "Pilot is disabled or its exact sender/recipient binding changed")
        # Only future inbound can start another run; never replay uncertain sends.
        await pilot.cancel_pending(db, session, "admin_resume")
        session.status, session.owner, session.last_error = "active", "pilot", None
    else:
        await pilot.cancel_pending(db, session, "admin_pause")
        session.status, session.owner = "paused", "human"
    await db.commit()
    return {"status": session.status}


@router.post("/tasks/{task_id}/resolve")
async def resolve(task_id: UUID, body: Resolution, db=Depends(get_db)):
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Pilot task not found")
    if not body.note.strip():
        raise HTTPException(422, "A staff outcome is required")
    task.status, task.resolution_note = "resolved", pilot.redact_sensitive_text(body.note.strip())
    await db.commit()
    return {"status": "resolved"}
