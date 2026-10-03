"""Pinned original video delivery, without remote downloads or real sends."""
import hashlib
import json

import pytest

from app.services import customer_pilot_amex_resources as resources
from app.services import customer_pilot_media as media


@pytest.fixture
def approved_video(tmp_path, monkeypatch):
    content = b'\x00\x00\x00\x20ftypisom' + b'synthetic-video-bytes'
    key = 'amex_gold_video'
    filename = 'pilot-amex-gold-test.mp4'
    asset = {'filename': filename, 'name': 'AMEX Gold video', 'caption': 'Original sample',
        'url': 'https://api-dashboard.carboncraft.in/uploads/' + filename,
        'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest()}
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps({key: asset}))
    monkeypatch.setattr(resources, 'VIDEO_MANIFEST', manifest)
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    (tmp_path / filename).write_bytes(content)
    return key, asset, content


@pytest.mark.asyncio
async def test_approved_video_uploads_original_bytes_with_native_id(approved_video, monkeypatch):
    key, asset, content = approved_video
    calls = []
    async def upload(client, filename, raw, mime):
        calls.append((filename, raw, mime))
        return 'channel-media-id'
    monkeypatch.setattr(media, 'upload_media', upload)
    result = await media.materialize(resources.video_resource(key), object())
    assert calls == [(asset['filename'], content, 'video/mp4')]
    assert result['video'] == {'id': 'channel-media-id', 'caption': asset['caption']}
    assert result['_media_log'] == 'local:' + asset['filename']


@pytest.mark.parametrize('damage', ['changed', 'missing', 'symlink', 'oversize', 'wrong_url', 'unknown_key'])
@pytest.mark.asyncio
async def test_invalid_video_never_reaches_upload(approved_video, tmp_path, monkeypatch, damage):
    key, asset, content = approved_video
    target = tmp_path / asset['filename']
    payload = resources.video_resource(key)
    if damage == 'changed': target.write_bytes(content[:-1] + b'x')
    if damage == 'missing': target.unlink()
    if damage == 'symlink':
        target.unlink()
        (tmp_path / 'other.mp4').write_bytes(content)
        target.symlink_to(tmp_path / 'other.mp4')
    if damage == 'oversize': monkeypatch.setattr(resources, 'MAX_VIDEO_BYTES', 1)
    if damage == 'wrong_url': payload['video']['link'] = 'https://untrusted.invalid/video.mp4'
    if damage == 'unknown_key': payload['_video_resource'] = '../arbitrary'
    async def forbidden(*args): raise AssertionError('Must not upload unreviewed bytes')
    monkeypatch.setattr(media, 'upload_media', forbidden)
    with pytest.raises((ValueError, OSError, KeyError)):
        await media.materialize(payload, object())
