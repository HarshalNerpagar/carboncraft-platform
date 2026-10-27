"""Sales & Support "what needs a human" desk. GET is read-only; writes reuse collaboration resolve."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_admin
from app.core.database import get_db
from app.services import mira_desk as desk

router = APIRouter(prefix="/customer-pilot/desk", tags=["Sales and support desk"], dependencies=[Depends(require_admin)])


class ResolveTasks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_ids: list[UUID] = Field(min_length=1, max_length=50)
    note: str = Field(min_length=5, max_length=500)


class CloseStale(BaseModel):
    model_config = ConfigDict(extra="forbid")
    older_than_days: int = Field(ge=7, le=90)
    note: str = Field(min_length=5, max_length=500)


def outcome(note):
    # Whitespace padding must not satisfy the minimum; staff record what was done.
    if len(note.strip()) < 5:
        raise HTTPException(422, "Record what was actually done")
    return note.strip()


@router.get("")
async def feed(db=Depends(get_db)):
    return await desk.build(db)


@router.post("/tasks/resolve")
async def resolve_tasks(body: ResolveTasks, db=Depends(get_db), admin=Depends(require_admin)):
    return await desk.resolve_tasks(db, admin, body.task_ids, outcome(body.note))


@router.post("/backlog/close-stale")
async def close_stale(body: CloseStale, db=Depends(get_db), admin=Depends(require_admin)):
    return await desk.close_stale(db, admin, body.older_than_days, outcome(body.note))
