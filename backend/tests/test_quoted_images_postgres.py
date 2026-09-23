"""HTTP and pagination checks against the existing isolated test DB only."""
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from fastapi import FastAPI, HTTPException
from httpx import AsyncClient, ASGITransport
from PIL import Image
import pytest

from app.core.database import engine, async_session_maker, get_db
from app.models import Brand, Channel, Customer, Conversation, Message, MessageType, SenderType
from app.models.conversation import ConversationChannel
from app.api.admin import conversations as api
from app.api.deps import get_current_agent, require_agent_or_admin
from app.services import message_media

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(
    not engine.url.database.endswith('_qualification_runtime_test_20260921'),
    reason='Requires isolated PostgreSQL database')]


async def test_reply_history_navigation_cache_and_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(api, 'UPLOADS_DIR', tmp_path)
    monkeypatch.setattr(message_media, 'CACHE_ROOT', tmp_path / 'private')
    image = BytesIO()
    Image.new('RGB', (600, 300), '#4287ab').save(image, 'PNG')
    (tmp_path / 'photo.png').write_bytes(image.getvalue())
    async with async_session_maker() as db:
        brand = Brand(id=uuid4(), slug='test-'+uuid4().hex, name='Synthetic media test')
        channel = Channel(id=uuid4(), brand_id=brand.id, phone_number_id='synthetic-'+uuid4().hex,
                          channel_type=ConversationChannel.WHATSAPP)
        db.add(brand)
        await db.flush()
        db.add(channel)
        customer = Customer(id=uuid4(), phone='+19'+str(uuid4().int)[:10])
        db.add(customer)
        await db.flush()
        conv = Conversation(id=uuid4(), customer_id=customer.id, channel_id=channel.id, brand_id=brand.id)
        other = Conversation(id=uuid4(), customer_id=customer.id, channel_id=channel.id, brand_id=brand.id)
        db.add_all([conv, other])
        await db.flush()
        # Identical timestamps exercise deterministic id tie-breaking.
        ids = sorted([uuid4() for _ in range(12)])
        for i, mid in enumerate(ids):
            db.add(Message(id=mid, conversation_id=conv.id, content='[Image]' if i == 0 else f'Message {i}',
                sender_type=SenderType.CUSTOMER, message_type=MessageType.IMAGE if i == 0 else MessageType.TEXT,
                media_url='local:photo.png' if i == 0 else None,
                created_at=datetime(2026, 9, 23, tzinfo=timezone.utc)))
        await db.flush()
        reply = Message(id=uuid4(), conversation_id=conv.id, content='this?', sender_type=SenderType.CUSTOMER,
                        reply_to_message_id=ids[0], message_type=MessageType.TEXT)
        db.add(reply)
        await db.commit()
        cid, other_id, image_id = conv.id, other.id, ids[0]
    app = FastAPI()
    app.include_router(api.router, prefix='/admin/conversations')
    async def db_dep():
        async with async_session_maker() as db:
            yield db
    allowed = True
    async def agent_dep():
        if not allowed:
            raise HTTPException(401, 'Login required')
        return NS(id=uuid4(), role='admin')
    app.dependency_overrides[get_db] = db_dep
    app.dependency_overrides[get_current_agent] = agent_dep
    app.dependency_overrides[require_agent_or_admin] = agent_dep
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        base = f'/admin/conversations/{cid}/messages'
        recent = (await client.get(base, params={'page_size': 5})).json()
        quote = recent['items'][0]['reply_to_message']
        assert quote['id'] == str(image_id) and quote['message_type'] == 'image'
        assert quote['has_media'] is True
        context = (await client.get(base, params={'around': str(image_id), 'page_size': 5})).json()
        assert context['page'] == 3 and len(context['items']) <= 5
        assert str(image_id) in [m['id'] for m in context['items']]
        assert (await client.get(f'/admin/conversations/{other_id}/messages', params={'around': str(image_id)})).status_code == 404
        url = f'/admin/conversations/media/{image_id}?variant=preview'
        preview = await client.get(url)
        assert preview.status_code == 200 and preview.headers['content-type'] == 'image/webp'
        assert preview.headers['cache-control'].startswith('private')
        cached = await client.get(url, headers={'If-None-Match': preview.headers['etag']})
        assert cached.status_code == 304 and not cached.content
        original = await client.get(f'/admin/conversations/media/{image_id}')
        assert original.content == image.getvalue()
        monkeypatch.setattr(api, 'get_media_security_service', lambda: NS(validate_access=AsyncMock(
            return_value=NS(message_id=uuid4(), media_url='local:photo.png'))))
        assert (await client.get(url+'&token=wrong-message')).status_code == 403
        allowed = False
        assert (await client.get(url, headers={'If-None-Match': preview.headers['etag']})).status_code == 401
    await engine.dispose()
