"""Shared, delivery-aware memory for approved sales assets.

Only fixed library identities enter model context. Manual and Mira sends use the
same recipient/channel history; a file's delivery never implies it was viewed.
"""
from sqlalchemy import select, or_, and_
from app.models import Conversation, Message, SenderType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound


def registry():
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_catalogue_document import metadata
    from app.services.customer_pilot_amex_resources import SAMPLE_RESOURCES, video_resources
    assets = {a['id']: a for a in pilot.catalogue()}
    aliases, resources = {}, {}
    for key in ['design_catalogue', 'order_guide', 'self_transfer', *SAMPLE_RESOURCES, *video_resources()]:
        payload = pilot.resource_payload(key)
        media = payload.get(payload['type'], {})
        resources[key] = {'id': key, 'type': payload['type']}
        if media.get('link'):
            aliases[media['link']] = key
    # Chapter cards are sent by Mira's owner brain only, but a sent one must count as already sent.
    from app.services.customer_pilot_guide import CHAPTER_KEYS
    resources.update({key: {'id': key, 'type': 'interactive'} for key in CHAPTER_KEYS})
    sample_resource = {v: k for k, v in SAMPLE_RESOURCES.items()}
    for aid, item in assets.items():
        key = sample_resource.get(aid, aid)
        for ref in [item.get('image_url'), 'local:' + item['filename'] if item.get('filename') else None]:
            if ref:
                aliases[ref] = key
        if item.get('filename'):
            aliases['https://api-dashboard.carboncraft.in/uploads/' + item['filename']] = key
    info = metadata()
    aliases['local:' + info['filename']] = 'design_catalogue'
    for key, item in video_resources().items():
        aliases['local:' + item['filename']] = key
    return assets, aliases, resources, sample_resource


def delivery_status(message):
    if message.read_at:
        return 'read'
    if message.delivered_at:
        return 'delivered'
    if message.failed_at:
        return 'failed'
    return 'sent' if message.whatsapp_message_id else 'unknown'


async def history(db, conv, *, excluding_run=None, cutoff=None):
    assets, aliases, resources, sample_resource = registry()
    from app.services.customer_pilot_catalogue_document import metadata
    edition = metadata()
    conversations = select(Conversation.id).where(Conversation.customer_id == conv.customer_id,
        Conversation.channel_id == conv.channel_id)
    result = {}
    rank = {'failed': 0, 'pending': 1, 'unknown': 2, 'sent': 3, 'delivered': 4, 'read': 5}
    def retain(key, status, message_id=None):
        if key and (key not in result or rank[status] >= rank[result[key]['status']]):
            result[key] = {'id': key, 'status': status, 'message_id': str(message_id) if message_id else None}
    # Includes direct human uploads that have no PilotRun / private entry.
    message_query = select(Message).where(Message.conversation_id.in_(conversations),
        Message.sender_type != SenderType.CUSTOMER, Message.media_url.in_(list(aliases)))
    if cutoff:
        message_query = message_query.where(Message.created_at >= cutoff)
    if excluding_run:
        own = select(Outbound.provider_id).where(Outbound.run_id == excluding_run, Outbound.provider_id.is_not(None))
        message_query = message_query.where(or_(Message.whatsapp_message_id.is_(None), Message.whatsapp_message_id.not_in(own)))
    messages = await db.scalars(message_query)
    for m in messages:
        retain(aliases[m.media_url], delivery_status(m), m.id)
    query = select(Outbound, Message).join(Run, Run.id == Outbound.run_id).join(Session, Session.id == Run.session_id).outerjoin(
        Message, and_(Message.whatsapp_message_id == Outbound.provider_id, Message.conversation_id == Session.conversation_id)).where(Session.conversation_id.in_(conversations),
        Outbound.status.in_(['pending', 'attempting', 'unknown', 'sent', 'rejected']),
        or_(Outbound.payload['_resource'].astext.is_not(None), Outbound.payload['_sample_id'].astext.is_not(None),
            Outbound.payload['_design_id'].astext.is_not(None), Outbound.payload['type'].astext.in_(['image', 'video', 'document'])))
    if cutoff:
        query = query.where(Run.created_at >= cutoff)
    if excluding_run:
        query = query.where(Run.id != excluding_run)
    for row, m in await db.execute(query):
        p = row.payload or {}
        key = p.get('_resource') or p.get('_sample_id') or p.get('_design_id')
        key = sample_resource.get(key, key)
        media = p.get(p.get('type'), {}) or {}
        key = key or aliases.get(p.get('_media_log')) or aliases.get(media.get('link'))
        if key == 'design_catalogue' and not (
            p.get('_resource_version') == edition['sha256'] or media.get('filename') == edition['filename']
            or p.get('_media_log') == edition['url'] or media.get('link') == edition['url']):
            continue  # Different catalogue edition, not a duplicate of this file.
        if key not in resources and key not in assets:
            continue
        status = delivery_status(m) if m else {'attempting': 'unknown', 'rejected': 'failed'}.get(row.status, row.status)
        retain(key, status, m.id if m else None)
    # Private sends have no PilotOutbound. Include unresolved attempts even
    # before a Message exists, without treating an unapproved draft as sent.
    from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
    entries = await db.scalars(select(Entry).join(Session, Session.id == Entry.session_id).where(
        Session.conversation_id.in_(conversations), Entry.status.in_(['sending', 'unknown']),
        or_(Entry.result['resource_id'].astext.is_not(None),
            Entry.result['attachment']['kind'].astext == 'gallery')))
    for entry in entries:
        value = entry.result or {}
        attachment = value.get('attachment') or {}
        key = value.get('resource_id') or (attachment.get('source_id') if attachment.get('kind') == 'gallery' else None)
        key = sample_resource.get(key, key)
        if (key in resources or key in assets) and (not cutoff or entry.created_at >= cutoff):
            retain(key, 'unknown')
    return result


async def followup_assets(db, conv, run, turns, purpose, cfg):
    if not cfg.get('followups_v2_assets') or purpose == 'payment_help':
        return {'resources': [], 'designs': [], 'history': []}
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_catalogue_document import metadata
    _, _, _, sample_resource = registry()
    from app.models.customer_pilot import PilotSession
    session = await db.get(PilotSession, run.session_id)
    cutoff = pilot.context_start(cfg, session) if str(session.id) in cfg.get('context_resets', {}) else None
    previous = await history(db, conv, excluding_run=run.id, cutoff=cutoff)
    used = {k for k, v in previous.items() if v['status'] != 'failed'}
    # Retrieval uses customer text only; our own sales wording is not interest.
    choices = pilot.context_catalogue(turns)
    designs = [a for a in choices if sample_resource.get(a['id'], a['id']) not in used][:12]
    descriptions = {
        'design_catalogue': 'Our design collection, the complete PDF. Use for design discovery; invite them to choose from our designs or something unique.',
        'self_transfer': 'Approved native self-transfer demonstration. Use only for a relevant unresolved DIY/process question.',
    }
    resources = [{'id': k, 'description': v} for k, v in descriptions.items() if k not in used]
    return {'resources': resources, 'designs': designs,
        'catalogue_edition': metadata()['filename'], 'history': list(previous.values())[-24:]}


def validate_followup_assets(proposal, available):
    if proposal.resource_id and proposal.resource_id not in {r['id'] for r in available['resources']}:
        raise ValueError('Follow-up resource unavailable or already sent')
    if any(d not in {a['id'] for a in available['designs']} for d in proposal.design_ids):
        raise ValueError('Follow-up design unavailable or already sent')


def outreach_payloads(proposal, body, assets):
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_media import design_payload
    if proposal.resource_ids:
        p = pilot.resource_payload(proposal.resource_ids[0])
        # Caption and attachment are ONE message. Never claim a PDF was sent
        # with a preceding text that could survive an upload failure.
        return [{**p, p['type']: {**p[p['type']], 'caption': body}}]
    if proposal.design_ids:
        return [design_payload(assets[aid]) for aid in proposal.design_ids] + [pilot.reply_payload(body, [])]
    return [pilot.reply_payload(body, [])]


async def dispatch_assets_current(db, cfg, conv, run):
    value = run.proposal or {}
    keys = list(value.get('resource_ids') or []) + list(value.get('design_ids') or [])
    if not keys:
        return True
    if not cfg.get('followups_v2_assets'):
        return False
    _, _, _, sample_resource = registry()
    from app.services import customer_pilot as pilot
    session = await db.get(Session, run.session_id)
    cutoff = pilot.context_start(cfg, session) if str(session.id) in cfg.get('context_resets', {}) else None
    previous = await history(db, conv, excluding_run=run.id, cutoff=cutoff)
    return all(previous.get(sample_resource.get(k, k), {}).get('status', 'failed') == 'failed' for k in keys)
