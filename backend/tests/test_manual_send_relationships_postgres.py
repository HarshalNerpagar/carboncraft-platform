"""Exercise real manual reservation and ORM refresh; providers are synthetic."""
from io import BytesIO
from uuid import uuid4
from unittest.mock import AsyncMock
from types import SimpleNamespace as NS
import pytest
from fastapi import FastAPI
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select
from app.core.database import async_session_maker, get_db
from app.models import Agent, AgentRole, Message
from app.api.deps import get_current_agent
from app.api.admin import conversations as api
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database only')]

@pytest.mark.parametrize('kind', ['image', 'document', 'text'])
async def test_send_survives_real_reservation_refresh(pilot, monkeypatch, tmp_path, kind):
    pilot.cfg['auto_handback_enabled'] = True
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Please send the design')
    async with async_session_maker() as db:
        agent = Agent(id=uuid4(), name='Synthetic agent', email=uuid4().hex+'@invalid.test', password_hash='unused', role=AgentRole.ADMIN)
        db.add(agent); await db.commit()
    client = NS(upload_media=AsyncMock(return_value='synthetic-media'),
                send_media_by_id=AsyncMock(return_value={'messages':[{'id':'wamid.test.'+uuid4().hex}]}),
                send_text_message=AsyncMock(return_value={'messages':[{'id':'wamid.test.'+uuid4().hex}]}))
    monkeypatch.setattr(api, 'whatsapp_client_for', lambda _: client)
    monkeypatch.setattr(api, 'UPLOADS_DIR', tmp_path)
    monkeypatch.setattr(api.connection_manager, 'broadcast_new_message', AsyncMock())
    app=FastAPI();app.include_router(api.router, prefix='/admin/conversations')
    async def session():
        async with async_session_maker() as db: yield db
    async def actor(): return agent
    app.dependency_overrides[get_db]=session
    app.dependency_overrides[get_current_agent]=actor
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as http:
        if kind == 'text':
            response=await http.post(f'/admin/conversations/{cid}/messages',json={'content':'Synthetic manual reply'})
            sender=client.send_text_message
        else:
            mime='image/png' if kind=='image' else 'application/pdf'
            response=await http.post(f'/admin/conversations/{cid}/upload',files={'file':('synthetic.png' if kind=='image' else 'synthetic.pdf',BytesIO(b'synthetic file bytes'),mime)},data={'caption':'Synthetic manual reply'})
            sender=client.send_media_by_id
        assert response.status_code == 200, response.text
        sender.assert_awaited_once()
        assert sender.await_args.kwargs['to'] == pilot.cfg['recipient']
        async with async_session_maker() as db:
            messages=(await db.execute(select(Message).where(Message.conversation_id==cid,Message.agent_id==agent.id))).scalars().all()
            assert len(messages)==1
            assert messages[0].whatsapp_message_id.startswith('wamid.test.')
