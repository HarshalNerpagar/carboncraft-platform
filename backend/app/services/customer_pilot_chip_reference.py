"""Attach the founder's chip chart only to relevant visual enquiries."""
import base64
import hashlib
from pathlib import Path
import re

from app.services.customer_pilot_context import normalize_image, MAX_IMAGES

REFERENCE = Path(__file__).with_name('customer_pilot_references') / 'chip-compatibility.png'


def attach_reference(turns, images, memory=''):
    # A reference cannot substitute for an actual customer image. Never evict a
    # customer's attachment to make room; absent reference means no visual verdict.
    if not images:
        return None
    recent = ' '.join(t.get('text', '') for t in turns[-6:]) + ' ' + memory[-600:]
    if not re.search(r'\b(?:chip|emv|tap|tapnpay|nfc|compatible|compatibility)\b', recent, re.I):
        return None
    if len(images) >= MAX_IMAGES:
        return {'status': 'unavailable_image_limit', 'label': None}
    try:
        content = normalize_image(REFERENCE.read_bytes())
    except (OSError, ValueError):
        return {'status': 'unavailable', 'label': None}
    label = f'image_{len(images)+1}'
    images.append({'label': label, 'message_id': 'approved-chip-reference-20261001',
        'mime_type': 'image/jpeg', 'sha256': hashlib.sha256(content).hexdigest(),
        'base64': base64.b64encode(content).decode('ascii')})
    return {'status': 'attached', 'label': label,
        'source': 'Founder supplied chart, 1 October 2026',
        'meaning': 'Top row: four TapNpay-compatible chip patterns. Bottom panel: six chip patterns not accepted for transfer. This is a reference chart, not the customer card. Written approved rules override incidental screenshot copy.'}
