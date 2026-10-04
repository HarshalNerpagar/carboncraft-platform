"""Authenticated catalogue reads, without any live database/provider traffic."""
import hashlib
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from app.api.admin import conversations as api
from app.api.deps import require_agent_or_admin
from app.core.database import get_db
from app.models import MessageType
from app.services import customer_pilot_catalogue_document as catalogue


@pytest.mark.asyncio
@pytest.mark.parametrize('variant', ['valid', 'missing', 'changed', 'unauthenticated'])
async def test_catalogue_open_uses_verified_local_pdf(tmp_path, monkeypatch, variant):
    raw = b'%PDF-1.7\nSynthetic catalogue\n%%EOF'
    info = {'url': 'https://approved.invalid/catalogue.pdf', 'filename': 'catalogue.pdf',
            'sha256': hashlib.sha256(raw).hexdigest()}
    monkeypatch.setattr(catalogue, 'metadata', lambda: info)
    monkeypatch.setattr(api, 'UPLOADS_DIR', tmp_path)
    if variant != 'missing':
        (tmp_path / 'catalogue.pdf').write_bytes(raw if variant != 'changed' else b'%PDF-changed')
    mid = uuid4()
    msg = NS(id=mid, message_type=MessageType.DOCUMENT, media_url=info['url'])
    db = NS(execute=AsyncMock(return_value=NS(scalar_one_or_none=lambda: msg)))
    download = AsyncMock(side_effect=AssertionError('Catalogue must not use provider download'))
    monkeypatch.setattr(api.whatsapp_client, 'download_media', download)
    read = Mock(wraps=catalogue.read_document)
    monkeypatch.setattr(catalogue, 'read_document', read)
    async def agent():
        if variant == 'unauthenticated':
            raise HTTPException(401, 'Login required')
        return NS(id=uuid4())
    async def database(): return db
    app = FastAPI()
    app.include_router(api.router, prefix='/conversations')
    app.dependency_overrides[require_agent_or_admin] = agent
    app.dependency_overrides[get_db] = database
    async with AsyncClient(transport=ASGITransport(app), base_url='http://test') as client:
        response = await client.get(f'/conversations/media/{mid}')
    download.assert_not_awaited()
    if variant == 'unauthenticated':
        assert response.status_code == 401
        read.assert_not_called()
        db.execute.assert_not_awaited()
    elif variant in {'missing', 'changed'}:
        assert response.status_code == 404
        assert response.json()['detail'] == 'Catalogue unavailable'
    else:
        assert response.status_code == 200
        assert response.content == raw
        assert response.headers['content-type'] == 'application/pdf'
        assert response.headers['content-disposition'] == "inline; filename*=UTF-8''catalogue.pdf"
        assert response.headers['cache-control'].startswith('private')
        assert response.headers['vary'] == 'Cookie, Authorization'
        assert response.headers['x-content-type-options'] == 'nosniff'
