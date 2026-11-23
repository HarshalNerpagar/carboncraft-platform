"""Conversation-scoped reply graph and bounded visual context for each turn.

Only media already associated with these messages may be read. Customer URLs
never become fetch targets. Raw files, paths and provider IDs do not enter prompts.
"""
import asyncio
import base64
import hashlib
import io
import os
from pathlib import Path
import re
import stat
import warnings

import httpx

from PIL import Image, ImageOps
from sqlalchemy import select, func

from app.models import Message, MessageType, SenderType
from app.models.customer_pilot import PilotRun as Run
from app.services.customer_pilot_media import UPLOADS

MAX_IMAGES = 4
MAX_IMAGE_BYTES = 400_000
MAX_SOURCE_BYTES = 12_000_000
MAX_PIXELS = 24_000_000


def event_time(message):
    return message.provider_sent_at or message.created_at


def image_bytes(reference, *, normalize=True):
    """Read a single local upload, reject traversal/symlinks, decode not extension.

    Documents sent as JPEG/PNG are accepted; PDFs/video/audio are not interpreted
    as images. Re-encoding removes EXIF and bounds the worker payload.
    """
    if not isinstance(reference, str) or not reference.startswith('local:'):
        raise ValueError('image_not_local')
    filename = reference[6:]
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,180}', filename):
        raise ValueError('image_path_invalid')
    fd = os.open(UPLOADS / filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_SOURCE_BYTES:
            raise ValueError('image_size_invalid')
        raw = handle.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError('image_size_invalid')
    return normalize_image(raw) if normalize else raw


def normalize_image(raw):
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in {'JPEG', 'PNG', 'WEBP'} or source.width * source.height > MAX_PIXELS:
                raise ValueError('image_format_invalid')
            if getattr(source, 'n_frames', 1) != 1:
                raise ValueError('image_animation_unavailable')
            source = ImageOps.exif_transpose(source)
            source.thumbnail((1600, 1600))
            frame = Image.new('RGB', source.size, 'white')
            if source.mode in {'RGBA', 'LA'} or 'transparency' in source.info:
                rgba = source.convert('RGBA')
                frame.paste(rgba, mask=rgba.getchannel('A'))
            else:
                frame.paste(source.convert('RGB'))
            for bound in (1600, 1200, 900):
                frame.thumbnail((bound, bound))
                output = io.BytesIO()
                frame.save(output, format='JPEG', quality=82)
                result = output.getvalue()
                if len(result) <= MAX_IMAGE_BYTES:
                    return result
    raise ValueError('image_too_large')


def own_catalogue_images():
    """Every media reference our catalogue and sample photos are sent under, to the design it shows.

    The spellings the asset history recognises (customer_pilot_asset_context.registry): the reviewed image URL,
    its local send cache, and a sample's bundled file in uploads or by its public uploads URL.
    """
    from app.services.customer_pilot import catalogue
    refs = {}
    for item in catalogue():
        ref = {'design_id': item['id'], 'name': item['name']}
        if item.get('image_url'):
            refs[item['image_url']] = ref
            refs['local:pilot-catalogue-v1-' + hashlib.sha256(item['image_url'].encode()).hexdigest() + '.jpg'] = ref
        if item.get('filename'):
            refs['local:' + item['filename']] = ref
            refs['https://api-dashboard.carboncraft.in/uploads/' + item['filename']] = ref
    return refs


async def read_message_image(message):
    reference = message.media_url
    if isinstance(reference, str) and reference.startswith('local:'):
        return await asyncio.to_thread(image_bytes, reference)
    # Our own reviewed sent catalogue pictures can be viewed when quoted too.
    # No arbitrary URL fetching, redirects, customer URLs or auth headers.
    from app.services.customer_pilot import catalogue
    approved = {a.get('image_url') for a in catalogue() if a.get('image_url')}
    approved.add('https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg')
    if message.sender_type == SenderType.CUSTOMER or reference not in approved:
        raise ValueError('image_not_approved')
    filename = 'pilot-context-' + hashlib.sha256(reference.encode()).hexdigest() + '.jpg'
    try:
        return await asyncio.to_thread(image_bytes, 'local:' + filename)
    except FileNotFoundError:
        pass
    from app.integrations.http_pool import pooled_client
    async with asyncio.timeout(3):
        async with pooled_client(timeout=3) as client:
            async with client.stream('GET', reference, timeout=3, follow_redirects=False) as response:
                if response.status_code != 200:
                    raise ValueError('image_download_failed')
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_SOURCE_BYTES:
                        raise ValueError('image_size_invalid')
    content = await asyncio.to_thread(normalize_image, bytes(raw))
    try:
        fd = os.open(UPLOADS / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as handle:
            handle.write(content)
    except FileExistsError:
        pass  # Another concurrent turn cached the same immutable approved asset.
    return content


async def conversation_context(db, session, cutoff, cfg, *, preserve_unanswered=False, limit=24):
    from app.services.customer_pilot import clean_context_text
    rows = list(await db.scalars(select(Message).where(Message.conversation_id == session.conversation_id,
        Message.created_at >= cutoff).order_by(func.coalesce(Message.provider_sent_at, Message.created_at).desc(),
        Message.created_at.desc(), Message.id.desc()).limit(limit)))
    current = await db.scalar(select(Run).where(Run.session_id == session.id, Run.revision == session.revision)
        .order_by(Run.created_at.desc()).limit(1))
    if current and current.message_id not in {m.id for m in rows}:
        source = await db.get(Message, current.message_id)
        if source and source.conversation_id == session.conversation_id and (
            not cfg.get('context_resets', {}).get(str(session.id)) or source.created_at >= cutoff):
            rows.append(source)
    rows.sort(key=lambda m: (event_time(m), m.created_at, str(m.id)))
    # Explicit references may reach outside the recent window, including a
    # pre-reset image deliberately quoted by the customer. Never another chat.
    target_ids = {m.reply_to_message_id for m in rows if m.reply_to_message_id}
    provider_ids = {m.reply_to_whatsapp_id for m in rows if m.reply_to_whatsapp_id}
    targets = list(await db.scalars(select(Message).where(Message.conversation_id == session.conversation_id,
        (Message.id.in_(target_ids)) | (Message.whatsapp_message_id.in_(provider_ids))))) if target_ids or provider_ids else []
    # One additional level resolves replies such as quoting "this one" which
    # itself quoted a picture. Bound traversal rather than pulling full history.
    parent_ids = {m.reply_to_message_id for m in targets if m.reply_to_message_id}
    parent_provider_ids = {m.reply_to_whatsapp_id for m in targets if m.reply_to_whatsapp_id}
    if parent_ids or parent_provider_ids:
        parents = list(await db.scalars(select(Message).where(Message.conversation_id == session.conversation_id,
            (Message.id.in_(parent_ids)) | (Message.whatsapp_message_id.in_(parent_provider_ids)))))
        targets = list({m.id: m for m in targets + parents}.values())
    by_id = {m.id: m for m in targets}
    by_provider = {m.whatsapp_message_id: m for m in targets if m.whatsapp_message_id}
    quoted = {m.id: by_id.get(m.reply_to_message_id) or by_provider.get(m.reply_to_whatsapp_id) for m in rows + targets}
    def describe(m):
        result = {'message_id': str(m.id), 'speaker': m.sender_type.value, 'type': m.message_type.value,
            'sent_at': event_time(m).isoformat(), 'text': clean_context_text(m.content or '')[:1200]}
        if m.sender_type != SenderType.CUSTOMER:
            result['delivery_status'] = ('read' if m.read_at else 'delivered' if m.delivered_at else 'failed' if m.failed_at else 'accepted_unconfirmed')
        if m.message_type != MessageType.TEXT:
            result['media_status'] = 'not_attached'
            if m.message_type in {MessageType.AUDIO, MessageType.VIDEO}:
                result['media_status'] = 'audio_video_not_available_for_analysis'
        return result
    turns = []
    descriptors = {}
    for index, m in enumerate(rows, 1):
        turn = describe(m)
        turn['sequence'] = index
        target = quoted[m.id]
        if target:
            turn['reply_to'] = describe(target)
            descriptors.setdefault(target.id, []).append(turn['reply_to'])
            parent = quoted.get(target.id)
            if parent and parent.id not in {m.id, target.id}:
                turn['reply_to']['reply_to'] = describe(parent)
                descriptors.setdefault(parent.id, []).append(turn['reply_to']['reply_to'])
        elif m.reply_to_message_id or m.reply_to_whatsapp_id:
            turn['reply_to'] = {'status': 'unavailable', 'text': 'Quoted message unavailable; do not guess its content.'}
        descriptors.setdefault(m.id, []).append(turn)
        turns.append(turn)
    from app.services.customer_pilot_image_selection import select_image_candidates
    # An automatic guide does not answer the customer's earlier photo/question.
    # Preserve the entire unanswered burst until Mira's delayed introduction.
    last_answer = None if preserve_unanswered else session.last_reply_at
    from app.services.customer_pilot_prompt import diet
    # diet.skip_own_images: our own catalogue and sample photos travel as a design reference, not as pixels.
    own = own_catalogue_images() if diet(cfg, 'skip_own_images') else {}
    candidates, omitted = select_image_candidates(
        rows, quoted, last_answer, current.message_id if current else None, own_catalogue=frozenset(own))
    for mid in omitted:
        for d in descriptors.get(mid, []):
            d['media_status'] = 'not_attached_not_needed_this_turn'
    for m in {m.id: m for m in rows + targets}.values():
        if m.sender_type != SenderType.CUSTOMER and m.media_url in own:
            for d in descriptors.get(m.id, []):
                d['design_ref'] = own[m.media_url]
    images, seen = [], set()
    for m in candidates:
        if m.id in seen or m.message_type not in {MessageType.IMAGE, MessageType.STICKER, MessageType.DOCUMENT}:
            continue
        seen.add(m.id)
        if len(images) >= MAX_IMAGES:
            for d in descriptors.get(m.id, []):
                d['media_status'] = 'not_attached_this_turn_limit'
            continue
        try:
            content = await read_message_image(m)
        except (OSError, ValueError, SyntaxError, httpx.HTTPError, TimeoutError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            for d in descriptors.get(m.id, []):
                d['media_status'] = 'image_unavailable_or_unsupported'
            continue
        label = f'image_{len(images)+1}'
        images.append({'label': label, 'message_id': str(m.id), 'mime_type': 'image/jpeg',
            'sha256': hashlib.sha256(content).hexdigest(), 'base64': base64.b64encode(content).decode('ascii')})
        for d in descriptors.get(m.id, []):
            d.update(image_label=label, media_status='attached')
    return turns, images, current
