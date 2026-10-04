"""Founder-approved real chips first; older exclusion chart as supplemental context."""
import base64
import hashlib
from pathlib import Path
import re

from app.services.customer_pilot_context import normalize_image, MAX_IMAGES

REFERENCES = Path(__file__).with_name('customer_pilot_references')
REFERENCE = REFERENCES / 'approved-indian-chips-20261005.png'
LEGACY_REFERENCE = REFERENCES / 'chip-compatibility.png'


def append_reference(path, images, identity):
    try:
        content = normalize_image(path.read_bytes())
    except (OSError, ValueError):
        return None
    label = f'image_{len(images)+1}'
    images.append({'label': label, 'message_id': identity,
        'mime_type': 'image/jpeg', 'sha256': hashlib.sha256(content).hexdigest(),
        'base64': base64.b64encode(content).decode('ascii')})
    return label


def attach_reference(turns, images, memory=''):
    # References are never customer evidence. Preserve all customer attachments;
    # a missing reference is not itself a reason to escalate a routine chip.
    if not images:
        return None
    recent = ' '.join(t.get('text', '') + ' ' + (t.get('reply_to') or {}).get('text', '') for t in turns[-6:]) + ' ' + memory[-600:]
    if not re.search(r'\b(?:chip|chips|emv|tap|tapnpay|nfc|compatible|compatibility|contactless)\b|चिप|टैप', recent, re.I):
        return None
    if len(images) >= MAX_IMAGES:
        return {'status': 'unavailable_image_limit', 'label': None}
    label = append_reference(REFERENCE, images, 'approved-chip-reference-20261005')
    if label is None:
        return {'status': 'unavailable', 'label': None}
    legacy_label = None
    if len(images) < MAX_IMAGES:
        legacy_label = append_reference(LEGACY_REFERENCE, images, 'approved-chip-reference-20261001')
    return {'status': 'attached', 'label': label,
        'source': 'Founder-approved real Indian chip examples, 5 October 2026',
        'meaning': 'All four real chips in the primary reference are approved for TapNpay. Recognize the common rectangular chip families across rotation, perspective, wear, gold/silver colour and lighting; exact pixel or line-for-line matching is not required. These latest examples and founder rules supersede conflicting older chart interpretations. References are not customer photos.',
        'legacy_label': legacy_label,
        'legacy_meaning': 'Supplemental 1 October chart: top row previously supported types, bottom panel previously excluded transfer types. Use it only for clearly distinct exceptions, never to veto a chip matching the latest approved examples. Its marketing copy is not policy.' if legacy_label else None}
