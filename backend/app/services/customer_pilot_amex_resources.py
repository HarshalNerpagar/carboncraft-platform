"""Founder-selected original AMEX samples, shared by customer and staff sends."""
import hashlib
import json
from pathlib import Path
from typing import Literal

ApprovedResource = Literal[
    'order_guide', 'self_transfer', 'design_catalogue',
    'amex_centurion_sample', 'amex_forest_sample',
    'amex_platinum_sample', 'amex_satellite_sample',
    'amex_gold_sample', 'amex_gold_video', 'amex_platinum_video',
]

SAMPLE_RESOURCES = {
    'amex_gold_sample': 'sample-amex-gold-front-back',
    'amex_centurion_sample': 'sample-amex-centurion-front-back',
    'amex_forest_sample': 'sample-amex-forest-front-back',
    'amex_platinum_sample': 'sample-amex-platinum-front-back',
    'amex_satellite_sample': 'sample-amex-satellite-front-back',
}

VIDEO_MANIFEST = Path(__file__).with_name('customer_pilot_amex_videos.json')
MAX_VIDEO_BYTES = 16_000_000


def video_resources():
    return json.loads(VIDEO_MANIFEST.read_text())


def video_resource(key):
    asset = video_resources()[key]
    return {'_resource': key, '_video_resource': key, '_title': asset['name'],
        'type': 'video', 'video': {'link': asset['url'], 'caption': asset['caption']}}


def read_video(uploads, key, reference):
    """Only explicitly reviewed MP4 bytes; no URL fetch or arbitrary path."""
    asset = video_resources()[key]
    filename = asset['filename']
    if reference != asset['url'] or Path(filename).name != filename:
        raise ValueError('Video not approved')
    path = uploads / filename
    if path.is_symlink() or not 0 < path.stat().st_size <= MAX_VIDEO_BYTES:
        raise ValueError('Invalid showcase video')
    content = path.read_bytes()
    if len(content) != asset['bytes'] or content[4:8] != b'ftyp' or hashlib.sha256(content).hexdigest() != asset['sha256']:
        raise ValueError('Reviewed showcase video changed')
    return filename, content


def sample_resource(key):
    from app.services.customer_pilot_media import samples, design_payload
    sample_id = SAMPLE_RESOURCES[key]
    asset = next(a for a in samples() if a['id'] == sample_id)
    payload = design_payload(asset)
    # Public preview only; materialize uploads hash-verified original bytes.
    payload['image']['link'] = 'https://api-dashboard.carboncraft.in/uploads/' + asset['filename']
    return {**payload, '_resource': key, '_title': asset['name']}
