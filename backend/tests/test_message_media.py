import asyncio
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock

from PIL import Image
import pytest
from app.services import message_media as media


def image_bytes(size=(900, 600)):
    output = BytesIO()
    Image.new('RGB', size, '#4287ab').save(output, 'PNG')
    return output.getvalue()


@pytest.mark.asyncio
async def test_quotes_share_one_preview_without_copying_local_original(tmp_path, monkeypatch):
    uploads = tmp_path / 'uploads'
    uploads.mkdir()
    original = uploads / 'photo.png'
    original.write_bytes(image_bytes())
    cache = tmp_path / 'private'
    download = AsyncMock()
    calls = []
    generate = media.thumbnail
    def counted(content):
        calls.append(1)
        return generate(content)
    monkeypatch.setattr(media, 'thumbnail', counted)
    replies = await asyncio.gather(*[
        media.image_resource('original-id', 'local:photo.png', uploads, 'preview', download, cache)
        for _ in range(8)
    ])
    assert len(calls) == 1
    assert len(list(cache.glob('*.cache'))) == 1
    assert all(reply == replies[0] for reply in replies)
    with Image.open(BytesIO(replies[0][0])) as preview:
        assert preview.size == (480, 320) and preview.format == 'WEBP'
    path, _, etag = await media.image_resource('original-id', 'local:photo.png', uploads, 'original', download, cache)
    assert path == original
    assert etag != replies[0][2]
    download.assert_not_called()


@pytest.mark.asyncio
async def test_remote_original_download_is_shared_with_preview(tmp_path):
    download = AsyncMock(return_value=image_bytes())
    results = await asyncio.gather(*[
        media.image_resource('same-id', 'https://example.invalid/photo', tmp_path, variant, download, tmp_path / 'cache')
        for variant in ['preview', 'original', 'preview', 'original']
    ])
    download.assert_awaited_once()
    assert results[1][0] == results[3][0] == image_bytes()
    assert results[0][0] == results[2][0]


@pytest.mark.asyncio
async def test_invalid_missing_and_path_traversal_media(tmp_path):
    uploads = tmp_path / 'uploads'
    uploads.mkdir()
    download = AsyncMock()
    for ref in ['local:missing.jpg', 'local:../secret']:
        with pytest.raises(FileNotFoundError):
            await media.image_resource('id', ref, uploads, 'preview', download, tmp_path / 'cache')
    (uploads / 'bad.jpg').write_bytes(b'not an image')
    with pytest.raises(ValueError):
        await media.image_resource('id', 'local:bad.jpg', uploads, 'preview', download, tmp_path / 'cache')
    download.assert_not_called()


def test_cache_budget_and_exif_orientation(tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'MAX_CACHE_BYTES', 20)
    old = tmp_path / ('1' * 64 + '-preview.cache')
    new = tmp_path / ('2' * 64 + '-preview.cache')
    old.write_bytes(b'x' * 15)
    new.write_bytes(b'x' * 15)
    media.prune(tmp_path, {new})
    assert not old.exists() and new.exists()
    photo = Image.new('RGB', (80, 30))
    exif = photo.getexif()
    exif[274] = 6
    output = BytesIO()
    photo.save(output, 'JPEG', exif=exif)
    with Image.open(BytesIO(media.thumbnail(output.getvalue()))) as preview:
        assert preview.size == (30, 80)


def test_websocket_quotes_carry_the_same_media_contract():
    from types import SimpleNamespace as NS
    from app.models import MessageType, SenderType
    from app.websocket.events import NewMessageEvent
    quote = media.quoted_message(NS(id='source', content='[Image]', sender_type=SenderType.CUSTOMER,
                                   message_type=MessageType.IMAGE, media_url='local:photo.png'))
    event = NewMessageEvent.create(message_id='reply', conversation_id='chat', customer_id='person',
        content='this?', message_type='text', direction='inbound', reply_to_message_id='source', reply_to_message=quote)
    assert event.data['reply_to_message']['message_type'] == 'image'
    assert event.data['reply_to_message']['has_media'] is True
    assert 'media_url' not in event.data['reply_to_message']
