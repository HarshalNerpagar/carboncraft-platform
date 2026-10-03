"""Outbound transport regression: real WebP bytes must reach Meta as JPEG/id."""
from contextlib import asynccontextmanager
import io
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
from PIL import Image
import pytest

from app.integrations import http_pool
from app.services import customer_pilot_media as media

URL = 'https://carboncraft.in/catalogue-preview-assets/assets/CC-N384/mockup.webp'
CLIENT = SimpleNamespace(base_url='https://graph.facebook.com/v18.0/phone',
    _get_headers=lambda: {'Authorization': 'Bearer test-secret', 'Content-Type': 'application/json'})


def picture(fmt='WEBP', mode='RGB', color='red'):
    output = io.BytesIO()
    Image.new(mode, (80, 50), color).save(output, fmt)
    return output.getvalue()


def transport(monkeypatch, handler):
    @asynccontextmanager
    async def pool(**kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            yield http
    monkeypatch.setattr(http_pool, 'pooled_client', pool)


@pytest.mark.parametrize('fmt', ['WEBP', 'PNG', 'JPEG'])
def test_conversion_is_real_rgb_jpeg(fmt):
    content = media.normalize_outbound_image(picture(fmt))
    with Image.open(io.BytesIO(content)) as result:
        assert result.format == 'JPEG' and result.mode == 'RGB'
        assert result.size == (80, 50)
    assert len(content) <= media.MAX_IMAGE_BYTES


def test_transparent_background_is_white():
    content = media.normalize_outbound_image(picture('PNG', 'RGBA', (0, 0, 0, 0)))
    with Image.open(io.BytesIO(content)) as result:
        assert result.getpixel((20, 20)) == (255, 255, 255)


@pytest.mark.parametrize('raw', [b'', b'<html>Not found</html>', picture('GIF')])
def test_rejects_nonimages_or_unsupported_formats(raw):
    with pytest.raises((ValueError, OSError)):
        media.normalize_outbound_image(raw)


def test_rejects_animated_webp():
    output = io.BytesIO()
    Image.new('RGB', (20, 20), 'red').save(output, 'WEBP', save_all=True,
        append_images=[Image.new('RGB', (20, 20), 'blue')], duration=100, loop=0)
    with pytest.raises(ValueError, match='Animated'):
        media.normalize_outbound_image(output.getvalue())


@pytest.mark.asyncio
async def test_catalogue_payload_uploads_jpeg_and_uses_id_with_local_preview(tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    calls = []
    def handler(request):
        calls.append(request)
        if request.method == 'GET':
            assert str(request.url) == URL
            assert 'authorization' not in request.headers
            return httpx.Response(200, content=picture(), headers={'Content-Type': 'image/webp'})
        assert str(request.url) == 'https://graph.facebook.com/v21.0/phone/media'
        assert request.headers['authorization'] == 'Bearer test-secret'
        assert request.headers['content-type'].startswith('multipart/form-data')
        assert b'Content-Type: image/jpeg' in request.content
        assert b'\xff\xd8\xff' in request.content
        return httpx.Response(200, json={'id': 'uploaded-id'})
    transport(monkeypatch, handler)
    payload = {'type': 'image', 'image': {'link': URL, 'caption': '*The Patron*'}}
    result = await media.materialize(payload, CLIENT)
    assert result['image'] == {'id': 'uploaded-id', 'caption': '*The Patron*'}
    assert result['_media_log'].startswith('local:pilot-catalogue-v1-')
    assert (tmp_path / result['_media_log'][6:]).read_bytes().startswith(b'\xff\xd8\xff')
    assert 'id' not in payload['image']
    # Reuse the normalized local file, but get a fresh channel-scoped media ID.
    await media.materialize(payload, CLIENT)
    assert [r.method for r in calls] == ['GET', 'POST', 'POST']


@pytest.mark.asyncio
@pytest.mark.parametrize('url', ['http://127.0.0.1/private', URL + '?arbitrary=1', 'https://example.com/a.webp'])
async def test_unknown_urls_never_fetched(url, tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    handler = Mock(side_effect=AssertionError('Network forbidden'))
    transport(monkeypatch, handler)
    with pytest.raises(ValueError, match='not approved'):
        await media.catalogue_image(url)
    handler.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('status,content', [(302, b''), (404, b''), (200, b'<html>error</html>')])
async def test_download_errors_do_not_upload_or_cache(status, content, tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    def handler(request):
        assert request.method == 'GET'
        return httpx.Response(status, content=content, headers={'Location': 'http://127.0.0.1/secret'})
    transport(monkeypatch, handler)
    with pytest.raises((ValueError, OSError)):
        await media.materialize({'type': 'image', 'image': {'link': URL}}, CLIENT)
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_download_size_bound(tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    monkeypatch.setattr(media, 'MAX_SOURCE_BYTES', 10)
    transport(monkeypatch, lambda request: httpx.Response(200, content=b'a' * 11))
    with pytest.raises(ValueError, match='size'):
        await media.catalogue_image(URL)
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
@pytest.mark.parametrize('response', [httpx.Response(400), httpx.Response(200, json={})])
async def test_failed_upload_never_returns_sendable_payload(response, tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    transport(monkeypatch, lambda request: httpx.Response(200, content=picture())
        if request.method == 'GET' else response)
    with pytest.raises(ValueError, match='Media upload'):
        await media.materialize({'type': 'image', 'image': {'link': URL}}, CLIENT)


@pytest.mark.asyncio
async def test_existing_preview_and_sample_paths_still_upload(tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    transport(monkeypatch, lambda request: httpx.Response(200, json={'id': 'media-id'}))
    filename = 'pilot-preview-' + 'a' * 32 + '.png'
    (tmp_path / filename).write_bytes(picture('PNG'))
    for payload in [
        {'type': 'image', '_local_media': filename, 'image': {'caption': 'Preview'}},
        media.design_payload(media.samples()[0]),
    ]:
        result = await media.materialize(payload, CLIENT)
        assert result['image']['id'] == 'media-id'
        assert (tmp_path / result['_media_log'][6:]).exists()


@pytest.mark.asyncio
async def test_guide_and_nonimage_messages_unchanged():
    for payload in [
        {'type': 'image', 'image': {'link': media.ORDER_GUIDE_IMAGE}},
        {'type': 'text', 'text': {'body': 'Hello'}},
        {'type': 'video', 'video': {'link': 'https://example.com/guide.mp4'}},
    ]:
        assert await media.materialize(payload, CLIENT) is payload


@pytest.mark.asyncio
async def test_approved_pdf_uploaded_as_document_id(tmp_path, monkeypatch):
    import hashlib
    from app.services import customer_pilot_catalogue_document as document
    raw = b'%PDF-1.7\nsynthetic catalogue'
    info = dict(filename='catalogue.pdf', url='https://approved.invalid/catalogue.pdf',
                sha256=hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(document, 'metadata', lambda: info)
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    (tmp_path / 'catalogue.pdf').write_bytes(raw)
    def handler(request):
        assert request.method == 'POST' and request.url.path.endswith('/media')
        assert b'Content-Type: application/pdf' in request.content and raw in request.content
        return httpx.Response(200, json={'id':'approved-document-id'})
    transport(monkeypatch, handler)
    payload = {'type':'document','document':{'link':info['url'],'caption':'Our designs'}}
    result = await media.materialize(payload, CLIENT)
    assert result['document'] == dict(id='approved-document-id', filename='catalogue.pdf', caption='Our designs')
    assert result['_media_log'] == info['url']
    (tmp_path / 'catalogue.pdf').write_bytes(b'%PDF-1.7\nchanged')
    with pytest.raises(ValueError, match='changed'):
        await media.materialize(payload, CLIENT)
    with pytest.raises(ValueError, match='not approved'):
        await media.materialize({'type':'document','document':{'link':'https://untrusted.invalid/file.pdf'}}, CLIENT)
