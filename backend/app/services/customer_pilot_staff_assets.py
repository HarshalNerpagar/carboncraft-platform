"""Reuse approved sales assets in the private workspace without new generation.

The model selects an existing registry identity or a same-chat preview identity.
Only the reviewed send path may upload/send the resulting attachment.
"""
import hashlib
import json
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services.message_media import atomic_write


class StaffAttachment(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['gallery', 'private_preview']
    source_id: str = Field(min_length=1, max_length=100)


def gallery_asset(identifier):
    from app.services.customer_pilot import catalogue
    asset = next((a for a in catalogue() if a['id'] == identifier), None)
    if not asset:
        raise HTTPException(422, 'Choose an existing design or sample from the approved gallery.')
    return asset


def fingerprint(asset):
    return hashlib.sha256(json.dumps(asset, sort_keys=True).encode()).hexdigest()


def gallery_context(request):
    """Staff's current instruction also participates in normal library retrieval."""
    from app.services.customer_pilot import context_catalogue
    return context_catalogue([{'speaker': 'customer', 'text': 'sample design ' + request}])


def _sample_preview(asset):
    from app.services import customer_pilot_media as media
    filename = asset['filename']
    if Path(filename).name != filename:
        raise HTTPException(409, 'The approved sample file needs a library check.')
    source = media.SAMPLES / filename
    if source.is_symlink() or not source.is_file() or not 0 < source.stat().st_size <= media.MAX_IMAGE_BYTES:
        raise HTTPException(409, 'The approved sample file is unavailable. No image was sent.')
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != asset['sha256']:
        raise HTTPException(409, 'The approved sample file changed. No image was sent.')
    media.UPLOADS.mkdir(exist_ok=True)
    target = media.UPLOADS / filename
    if target.is_symlink():
        raise HTTPException(409, 'The approved sample preview needs a library check.')
    # Prepare the actual approved preview before review; never a broken URL
    # that becomes available only after the first customer send.
    if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != asset['sha256']:
        atomic_write(target, data)
    return 'https://api-dashboard.carboncraft.in/uploads/' + filename


async def prepare(db, session, row, attachment, caption=''):
    """Return fields to merge into the private result; no upload or customer send.

For an existing private preview the new row becomes a normal design review,
with an immutable copy of the original checked bytes and visible review issues.
The source entry's status, context, and delivery history are never changed.
"""
    if attachment.kind == 'gallery':
        from app.services.customer_pilot_media import design_payload
        asset = gallery_asset(attachment.source_id)
        payload = design_payload(asset)
        preview_url = _sample_preview(asset) if asset.get('filename') else asset['image_url']
        return {'attachment': attachment.model_dump(), '_attachment_fingerprint': fingerprint(asset),
            'resource': {'id': asset['id'], 'type': 'image', 'url': preview_url, 'title': asset['name']},
            'draft': caption.strip() or payload['image']['caption'],
            'answer': 'The existing approved image is ready below. Review & send delivers it to the customer.',
            'next_actions': []}
    try:
        identifier = UUID(attachment.source_id)
    except ValueError:
        raise HTTPException(422, 'Choose an existing private preview from this chat.') from None
    source = await db.scalar(select(Entry).where(Entry.id == identifier,
        Entry.session_id == session.id, Entry.kind == 'design'))
    value = (source.result or {}) if source else {}
    if not source or source.id == row.id or source.status not in {'ready', 'sent', 'stale'} or not value.get('has_preview'):
        raise HTTPException(409, 'That private preview is not ready to attach. Choose a completed preview from this chat.')
    if (value.get('visual_review') or {}).get('severity') == 'reject':
        raise HTTPException(409, 'That preview needs design corrections before sending. Its review notes remain available.')
    from app.services import customer_pilot_staff_designs as designs
    data = designs.preview_bytes(source)
    designs.PREVIEWS.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = designs.preview_path(row)
    if target.is_symlink():
        raise HTTPException(409, 'The private attachment file needs a storage check.')
    atomic_write(target, data)
    target.chmod(0o600)
    row.kind = 'design'
    result = {'attachment': attachment.model_dump(), 'has_preview': True,
        'image_sha256': hashlib.sha256(data).hexdigest(), 'visual_review': value.get('visual_review'),
        'design_request': value.get('design_request'),
        'draft': caption.strip() or value.get('draft') or designs.CAPTION,
        'answer': 'The existing private preview is attached below for review. No new image was generated or sent.',
        'next_actions': []}
    issues = (value.get('visual_review') or {}).get('issues') or []
    if issues:
        from app.services.customer_pilot_policy import redact_sensitive_text
        result['answer'] += '\n\nVisual check: ' + ' '.join(redact_sensitive_text(str(x))[:300] for x in issues[:5])
    return result


async def send_gallery(result, client, caption):
    """Called inside the existing durable, reviewed send reservation only."""
    attachment = StaffAttachment.model_validate(result['attachment'])
    if attachment.kind != 'gallery':
        raise ValueError('Use the existing private-preview transport')
    asset = gallery_asset(attachment.source_id)
    if fingerprint(asset) != result.get('_attachment_fingerprint'):
        raise ValueError('The reviewed gallery asset changed')
    from app.services.customer_pilot_media import design_payload, materialize
    payload = design_payload(asset)
    payload['image']['caption'] = caption
    uploaded = await materialize(payload, client)
    return {'type': 'image', 'image': uploaded['image']}, uploaded.get('_media_log') or asset.get('image_url')
