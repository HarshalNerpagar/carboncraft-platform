"""Private conversation collaboration for authenticated staff."""
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import Response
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
    action: Literal['pause', 'continue', 'hold']
    reason: str | None = Field(default=None, max_length=240)


class Outcome(StaffRequest):
    text: str = Field(min_length=5, max_length=1000)


class Send(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=1600)


class Execute(BaseModel):
    model_config = ConfigDict(extra='forbid')
    receipt_confirmed: bool = False
    reference: str | None = Field(default=None, max_length=64)
    review_token: str | None = Field(default=None, max_length=64)


class EngineeringDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['release', 'cancel']
    package_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')


@router.post('/entries/{entry_id}/engineering')
async def engineering_decision(conversation_id: UUID, entry_id: UUID, body: EngineeringDecision, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    from app.services.customer_pilot_engineering import decision
    return await decision(db, conversation_id, actor, entry_id, body.action, body.package_id)


@router.get('')
async def overview(conversation_id: UUID, db=Depends(get_db), actor=Depends(require_agent_or_admin),
                   x_mira_review_version: str = Header(default='')):
    from app.services.customer_pilot_review_contract import present, VERSION
    return present(await collaboration.overview(db, conversation_id, actor),
        VERSION if x_mira_review_version == str(VERSION) else 0)


@router.get('/handler')
async def handler(conversation_id: UUID, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    from app.services.customer_pilot_handler import handler as current_handler
    return await current_handler(db, conversation_id, actor)


@router.post('/entries')
async def create(conversation_id: UUID, body: Create, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.create(db, conversation_id, actor, body.kind, body.text, body.request_key)


@router.post('/control')
async def control(conversation_id: UUID, body: Control, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.control(db, conversation_id, actor, body.action, body.request_key, reason=body.reason)


class Activity(BaseModel):
    model_config = ConfigDict(extra='forbid')


@router.post('/activity')
async def activity(conversation_id: UUID, body: Activity, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    from app.services import customer_pilot_handback as handback
    conv, session, cfg = await collaboration.access(db, conversation_id, actor, write=True)
    await handback.activity(db, conv, session, cfg, actor_id=actor.id)
    await db.commit()
    return {'handling': {**handback.view(session), 'enabled': handback.enabled(cfg)}}


@router.post('/entries/{entry_id}/revoke')
async def revoke(conversation_id: UUID, entry_id: UUID, body: StaffRequest, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.revoke(db, conversation_id, actor, entry_id, body.request_key)


@router.post('/tasks/{task_id}/resolve')
async def resolve(conversation_id: UUID, task_id: UUID, body: Outcome, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.resolve(db, conversation_id, actor, task_id, body.text, body.request_key)


@router.post('/entries/{entry_id}/send')
async def send(conversation_id: UUID, entry_id: UUID, body: Send, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.send(db, conversation_id, actor, entry_id, body.text)


@router.get('/entries/{entry_id}/preview')
async def preview(conversation_id: UUID, entry_id: UUID, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    from app.services import customer_pilot_staff_designs as designs
    _, _, _, row = await designs.scoped_entry(db, conversation_id, actor, entry_id)
    return Response(designs.preview_bytes(row), media_type='image/png', headers={
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.post('/entries/{entry_id}/execute')
async def execute(conversation_id: UUID, entry_id: UUID, body: Execute, db=Depends(get_db), actor=Depends(require_agent_or_admin),
                  x_mira_review_version: str = Header(default='')):
    from app.services.customer_pilot_staff_actions import execute as execute_action
    from app.services.customer_pilot_review_contract import VERSION, UPDATE_MESSAGE
    if x_mira_review_version != str(VERSION):
        raise HTTPException(409, UPDATE_MESSAGE)
    return await execute_action(db, conversation_id, actor, entry_id,
        receipt_confirmed=body.receipt_confirmed, reference=body.reference,
        review_token=body.review_token or '')


@router.post('/entries/{entry_id}/read-receipt')
async def read_receipt(conversation_id: UUID, entry_id: UUID, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    from app.services.customer_pilot_receipt_evidence import queue
    return await queue(db, conversation_id, actor, entry_id)


@router.get('/entries/{entry_id}/receipt-image')
async def receipt_image(conversation_id: UUID, entry_id: UUID, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    from app.models import Message
    from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
    from app.services.customer_pilot_context import read_message_image
    from app.services.customer_pilot_receipt_evidence import execution_evidence
    conv, session, _ = await collaboration.access(db, conversation_id, actor)
    row = await db.get(Entry, entry_id)
    if not row or row.session_id != session.id or ((row.result or {}).get('receipt_evidence') or {}).get('status') != 'matched':
        raise HTTPException(404, 'Receipt image unavailable')
    _, evidence = await execution_evidence(db, conv, row.result, None)
    message = await db.get(Message, UUID(evidence['source_message_id']))
    return Response(await read_message_image(message), media_type='image/jpeg', headers={'Cache-Control': 'private, no-store'})


class Review(BaseModel):
    model_config = ConfigDict(extra='forbid')
    context_token: str = Field(min_length=64, max_length=64)


@router.post('/entries/{entry_id}/review')
async def review(conversation_id: UUID, entry_id: UUID, body: Review, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    return await collaboration.review(db, conversation_id, actor, entry_id, body.context_token)


@router.post('/entries/{entry_id}/retry-notifications')
async def retry_notifications(conversation_id: UUID, entry_id: UUID, db=Depends(get_db), actor=Depends(require_agent_or_admin)):
    from app.services.customer_pilot_staff_actions import retry_notifications as retry
    return await retry(db, conversation_id, actor, entry_id)
