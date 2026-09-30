"""Private conversation collaboration for authenticated staff."""
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from app.api.deps import require_agent_or_admin
from app.core.database import get_db
from app.services import customer_pilot_collaboration as collaboration

router = APIRouter(prefix='/conversations/{conversation_id}/mira', tags=['Mira collaboration'])


class StaffRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_key: str = Field(min_length=16, max_length=64, pattern=r'^[a-zA-Z0-9_-]+$')


class Create(StaffRequest):
    kind: Literal['guidance', 'draft']
    text: str = Field(min_length=1, max_length=2000)


class Control(StaffRequest):
    action: Literal['pause', 'continue']


class Outcome(StaffRequest):
    text: str = Field(min_length=5, max_length=1000)


class Send(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=1600)


@router.get('')
async def overview(conversation_id: UUID, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.overview(db, conversation_id, actor)


@router.post('/entries')
async def create(conversation_id: UUID, body: Create, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.create(db, conversation_id, actor, body.kind, body.text, body.request_key)


@router.post('/control')
async def control(conversation_id: UUID, body: Control, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.control(db, conversation_id, actor, body.action, body.request_key)


@router.post('/entries/{entry_id}/revoke')
async def revoke(conversation_id: UUID, entry_id: UUID, body: StaffRequest, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.revoke(db, conversation_id, actor, entry_id, body.request_key)


@router.post('/tasks/{task_id}/resolve')
async def resolve(conversation_id: UUID, task_id: UUID, body: Outcome, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.resolve(db, conversation_id, actor, task_id, body.text, body.request_key)


@router.post('/entries/{entry_id}/send')
async def send(conversation_id: UUID, entry_id: UUID, body: Send, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.send(db, conversation_id, actor, entry_id, body.text)
