"""Private design previews. Generation never changes orders or sends messages."""
import hashlib
import hmac
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from app.models import Agent
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as pilot, customer_pilot_collaboration as staff
from app.services.customer_pilot_designs import studio, validated_png, without_unavailable_photo_render
from app.services.customer_pilot_design_context import PrivateDesignRequest, resolve_references
from app.services.message_media import CACHE_ROOT, atomic_write

# This durable volume is not mounted by the public /uploads static handler.
PREVIEWS = CACHE_ROOT / 'mira-private-previews'
CAPTION = '🎨 Here is a preview of your customised design.\n\nOur designer will check the final artwork before production.'


def preview_path(row):
    return PREVIEWS / (row.id.hex + '.png')


def preview_bytes(row):
    path = preview_path(row)
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 5_000_000:
        raise HTTPException(404, 'Private preview unavailable')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != (row.result or {}).get('image_sha256'):
        raise HTTPException(409, 'Preview changed; generate a new one before sending')
    return data


async def claim(db):
    cfg = await pilot.config(db)
    if not cfg.get('enabled') or not cfg.get('design_generation_enabled') or pilot.runtime_blocked(cfg):
        return None
    candidates = (await db.execute(select(Entry.id, Entry.session_id).where(
        Entry.kind == 'design', Entry.status == 'queued').order_by(Entry.created_at).limit(10))).all()
    for identifier, sid in candidates:
        await db.commit()
        conv, session = await pilot.lock_session(db, sid)
        row = await db.get(Entry, identifier, populate_existing=True)
        if row.status != 'queued':
            continue
        actor = await db.get(Agent, row.actor_id)
        if not actor or not staff.can_edit(conv, actor) or not await pilot.scoped(db, cfg, conv):
            row.status = 'stale'
            await db.commit()
            continue
        try:
            request = PrivateDesignRequest.model_validate(row.result['design_request'])
            references = await resolve_references(db, conv, session, request)
            pinned = row.result.get('reference_manifest')
            if pinned is not None and [(r['source_id'], r['sha256']) for r in references] != [(r['source_id'], r['sha256']) for r in pinned]:
                raise ValueError('design_reference_changed')
        except (ValueError, OSError, HTTPException):
            row.status = 'failed'
            row.result = {**row.result, 'error': 'design_reference_unavailable', 'draft': '',
                'answer': 'The selected reference image is unavailable. Select or upload the source again; no replacement design was generated.'}
            await db.commit()
            continue
        row.status, row.lease_token, row.leased_until = 'running', uuid4().hex, pilot.now() + timedelta(seconds=480)
        await db.commit()
        # The effective render rides along; a real-photo render is only honoured while the studio is on.
        request = without_unavailable_photo_render(cfg, request)
        data = request.model_dump(mode='json')
        if not (studio(cfg, 'real_photo') or studio(cfg, 'likeness_fallback')):
            data.pop('render')
        return {'id': str(row.id), 'lease_token': row.lease_token, 'job_kind': 'staff_design',
            'model': cfg['model'], **data, 'references': references}
    await db.commit()
    return None


async def leased(db, identifier, token):
    original = await db.get(Entry, identifier)
    if not original or original.kind != 'design':
        raise HTTPException(404, 'Private design unavailable')
    conv, session = await pilot.lock_session(db, original.session_id)
    row = await db.get(Entry, identifier, populate_existing=True)
    if row.status != 'running' or not row.lease_token or not hmac.compare_digest(row.lease_token, token) or row.leased_until <= pilot.now():
        raise HTTPException(409, 'Private design lease no longer current')
    return conv, session, row


async def complete(db, identifier, token, encoded, *, visual_review=None, render_report=None):
    conv, session, row = await leased(db, identifier, token)
    cfg = await pilot.config(db)
    actor = await db.get(Agent, row.actor_id)
    if not actor or not staff.can_edit(conv, actor) or not await pilot.scoped(db, cfg, conv):
        row.status, row.lease_token = 'stale', None
        await db.commit()
        return {'status': 'stale'}
    # Preserve the original context digest: changes during generation require review.
    try:
        data = validated_png(encoded)
        PREVIEWS.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic_write(preview_path(row), data)
        preview_path(row).chmod(0o600)
    except (ValueError, OSError, HTTPException):
        return await fail(db, identifier, token, 'design_output_invalid')
    artwork = row.result['design_request'].get('output_kind') == 'engraving_artwork'
    row.result = {**row.result, 'has_preview': True, 'image_sha256': hashlib.sha256(data).hexdigest(),
        'visual_review': visual_review,
        **({'render_report': render_report} if render_report else {}),
        'reviewed_at': pilot.now().isoformat(),
        'draft': ('Here is the black-on-white artwork proof for your customised design. Our designer will check it before engraving.' if artwork else CAPTION),
        'answer': ('Your engraving artwork proof' if artwork else 'Your concept') + ' is ready below. Review & send delivers the image with its caption. The order design is unchanged.'}
    if visual_review and visual_review.get('issues'):
        row.result['answer'] += '\n\nVisual check: ' + ' '.join(pilot.redact_sensitive_text(str(issue))[:300] for issue in visual_review['issues'][:5])
    rejected = visual_review and visual_review.get('severity') == 'reject'
    if rejected:
        row.result = {**row.result, 'draft': '', 'error': 'design_visual_review_failed',
            'answer': 'The preview was generated, but needs corrections before sending. It is visible privately below.\n\n' +
                '\n'.join(pilot.redact_sensitive_text(str(issue))[:300] for issue in visual_review['issues'][:5])}
    row.status, row.lease_token = ('needs_changes' if rejected else 'ready'), None
    await db.commit()
    return {'status': row.status}


async def fail(db, identifier, token, code):
    conv, session, row = await leased(db, identifier, token)
    row.status, row.lease_token = 'failed', None
    explanation = ('The generated image did not pass the visual check against your request. Nothing was sent. Please revise the brief or ask for another version.'
        if code == 'design_visual_review_failed' else
        'The image could not be completed and checked. Nothing was sent. You can ask Mira to try again.')
    row.result = {**row.result, 'error': code, 'draft': '', 'answer': explanation}
    await db.commit()
    return {'status': 'failed'}


async def scoped_entry(db, cid, actor, identifier, *, write=False):
    conv, session, cfg = await staff.access(db, cid, actor, write=write)
    row = await db.scalar(select(Entry).where(Entry.id == identifier,
        Entry.session_id == session.id, Entry.kind == 'design'))
    if not row or not (row.result or {}).get('has_preview'):
        raise HTTPException(404, 'Private preview unavailable')
    return conv, session, cfg, row


async def review(db, cid, actor, identifier):
    conv, session, cfg, row = await scoped_entry(db, cid, actor, identifier, write=True)
    if row.status != 'ready':
        raise HTTPException(409, 'This preview cannot be reviewed again')
    preview_bytes(row)
    row.result = {**row.result, 'reviewed_at': pilot.now().isoformat(), 'reviewed_by': str(actor.id)}
    row.context_digest = await staff.digest(db, conv, session, cfg)
    await db.commit()
    return {'status': 'ready'}


async def send_payload(row, client, caption):
    # Called only inside the durable explicit-send transaction, after authorization.
    from app.services.customer_pilot_media import UPLOADS, materialize
    data = preview_bytes(row)
    filename = 'pilot-preview-' + row.id.hex + '.png'
    UPLOADS.mkdir(exist_ok=True)
    target = UPLOADS / filename
    if target.is_symlink():
        raise ValueError('Invalid public preview file')
    atomic_write(target, data)
    payload = await materialize({'type': 'image', '_local_media': filename,
        'image': {'caption': caption}}, client)
    return {'type': 'image', 'image': payload['image']}, 'local:' + filename
