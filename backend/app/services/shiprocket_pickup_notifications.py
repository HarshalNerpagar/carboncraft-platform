"""Durable, single-attempt pickup PDF delivery. Never books a courier.

The order's buyer receives the document, even when collection uses another phone.
Unknown message outcomes require review. Media-upload retries cannot send a message.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.core.database import async_session_maker
from app.models import Brand, Channel, Conversation, Customer, Message
from app.models.conversation import ConversationChannel, ConversationStatus
from app.models.customer_pilot import PilotSession
from app.models.message import MessageType, SenderType
from app.models.order import Order, OrderStatus
from app.models.qualification import QualificationSession
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.services import shiprocket_pickup_templates as template
from app.services import shiprocket_pickup_form_templates as form_template
from app.services import shiprocket_pickup_metalexpress_templates as me_template
from app.services import shiprocket_pickup_metalexpress_form_templates as me_form_template
from app.utils.phone import to_wa_send_number

STEP = 'whatsapp:scheduled:v1'
FORM_STEP = 'whatsapp:form:v1'
FINISHED = {'accepted', 'rejected', 'unknown'}
READY_STATES = {'pickup_scheduled'}
BRANDS = {'carboncraft': (form_template, template, 'CarbonCraft'),
    'metalexpress': (me_form_template, me_template, 'MetalExpress')}


def now():
    return datetime.now(timezone.utc)


def enabled(brand_slug='carboncraft'):
    key = {'carboncraft': 'SR_FORWARD_PICKUP_NOTIFICATIONS_ENABLED',
        'metalexpress': 'SR_ME_FORWARD_PICKUP_NOTIFICATIONS_ENABLED'}.get(brand_slug)
    return bool(key and os.getenv(key, 'false').lower() == 'true')


def recipient_fingerprint(phone):
    from app.core.config import settings
    return hmac.new(settings.secret_key.encode(),
        ('pickup-notification-recipient.v1:' + to_wa_send_number(phone)).encode(), hashlib.sha256).hexdigest()


def prospective(intent, brand_slug='carboncraft'):
    from app.services.shiprocket_pickup_service import production_since
    cutoff = production_since(brand_slug)
    return bool(brand_slug in BRANDS and enabled(brand_slug) and cutoff and intent.created_at >= cutoff and intent.order_id
        and intent.purpose == 'order')


def ready(intent):
    return bool(intent.state in READY_STATES and intent.awb and intent.pickup_date
        and intent.courier and intent.label_url)


def blocked(reason, **values):
    return {'reason': reason, 'retry_at': (now() + timedelta(minutes=2)).isoformat(), **values}


async def routed_waba(client, brand_slug):
    """The actual routed sender must belong to this brand's configured account."""
    from app.core.config import settings
    from app.integrations.http_pool import pooled_client
    waba = {'carboncraft': settings.whatsapp_business_account_id,
        'metalexpress': settings.whatsapp_business_account_id_metalexpress}.get(brand_slug)
    if not waba or not str(waba).isdigit() or not getattr(client, 'phone_number_id', None):
        return None
    async with pooled_client(timeout=15) as http:
        response = await http.get('https://graph.facebook.com/v21.0/' + str(waba) + '/phone_numbers',
            headers=client._get_headers(), params={'fields': 'id', 'limit': 100})
    if response.status_code != 200:
        return None
    rows = response.json().get('data') or []
    return str(waba) if any(str(row.get('id')) == str(client.phone_number_id) for row in rows) else None


async def approved_template(client, definition=template):
    """Read-only account evidence, not a local assumption of Meta approval."""
    from app.integrations.http_pool import pooled_client
    brand_slug = next((slug for slug, definitions in BRANDS.items() if definition in definitions[:2]), None)
    waba = await routed_waba(client, brand_slug)
    if not waba:
        return False
    async with pooled_client(timeout=15) as http:
        response = await http.get('https://graph.facebook.com/v21.0/'
            + waba + '/message_templates',
            headers=client._get_headers(), params={'name': definition.NAME,
                'fields': 'name,status,category,language,components', 'limit': 100})
    if response.status_code != 200:
        return False
    return any(definition.matches(row) for row in response.json().get('data', []))


async def context(db, intent):
    from app.services.order_pickup_workflow import eligible
    from app.services.shiprocket_pickup_service import production_since, order_enabled
    order = await db.get(Order, intent.order_id, populate_existing=True) if intent.order_id else None
    brand_slug = await db.scalar(select(Brand.slug).where(Brand.id == intent.brand_id))
    cutoff = production_since(brand_slug)
    if (not order or not cutoff or not order_enabled(order, brand_slug) or not eligible(order)
        or order.brand_id != intent.brand_id or order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}):
        return None, 'order_unavailable'
    if brand_slug not in BRANDS:
        return None, 'identity_mismatch'
    from app.services.shiprocket_pickup_payment_evidence import verified_pickup_payment
    if not await verified_pickup_payment(db, order, brand_slug):
        return None, 'payment_not_verified'
    customer = await db.get(Customer, order.customer_id, populate_existing=True)
    if not customer or not customer.phone:
        return None, 'no_recipient'
    query = select(Conversation).join(Channel, Channel.id == Conversation.channel_id).where(
        Conversation.customer_id == order.customer_id, Conversation.brand_id == intent.brand_id,
        Conversation.channel == ConversationChannel.WHATSAPP,
        Channel.brand_id == intent.brand_id, Channel.channel_type == ConversationChannel.WHATSAPP,
        Channel.is_active.is_(True))
    if order.conversation_id:
        query = query.where(Conversation.id == order.conversation_id)
    conv = await db.scalar(query.order_by(Conversation.started_at.desc()).limit(1)
        .with_for_update(of=Conversation).execution_options(populate_existing=True))
    if not conv:
        return None, 'no_conversation'
    session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == conv.id)
        .with_for_update().execution_options(populate_existing=True))
    if conv.status == ConversationStatus.CLOSED:
        return None, 'conversation_closed'
    if session and (session.status == 'stopped' or (session.handback_state or {}).get('reason') == 'customer_stop'):
        return None, 'stopped'
    if ((session and (session.owner not in {'pilot', 'legacy'} or session.status != 'active'))
        or (not session and conv.assigned_to_id)):
        from app.services.order_payment_continuation import pickup_transaction_authorized
        if not await pickup_transaction_authorized(db,order,conv,session):
            return None, 'human_owned'
    legacy = await db.scalar(select(QualificationSession).where(QualificationSession.conversation_id == conv.id))
    if legacy and (legacy.status == 'stopped' or (legacy.state or {}).get('human_requested')):
        return None, 'stopped'
    if session:
        from app.services.customer_pilot_staff_control import dispatch_pending
        if await dispatch_pending(db, session):
            return None, 'another_send_pending'
    channel = await db.get(Channel, conv.channel_id)
    # The legacy conversation field stores webhook receipt time. A delayed
    # callback must not open a fresh service window. Use validated provider time.
    received = await db.scalar(select(func.max(Message.provider_sent_at)).where(
        Message.conversation_id == conv.id, Message.sender_type == SenderType.CUSTOMER,
        Message.provider_sent_at <= now()))
    if session and session.last_inbound_at and session.last_inbound_at <= now():
        received = max(received, session.last_inbound_at) if received else session.last_inbound_at
    window = bool(received and now() - timedelta(hours=23) < received <= now())
    return (order, customer, conv, channel, window), None


async def send_once(client, payload):
    from app.integrations.http_pool import pooled_client
    url = client.base_url.replace('/v18.0/', '/v21.0/') + '/messages'
    async with pooled_client(timeout=20) as http:
        response = await http.post(url, headers=client._get_headers(), json=payload)
    try:
        data = response.json()
    except ValueError:
        return 'unknown', None
    if response.status_code >= 400:
        # A server error may follow provider acceptance. Only explicit 4xx
        # responses are a proved rejection, never an automatic resend trigger.
        return ('rejected' if 400 <= response.status_code < 500 else 'unknown'), None
    rows = data.get('messages') or []
    identity = rows[0].get('id') if rows and isinstance(rows[0], dict) else None
    return ('accepted', identity) if isinstance(identity, str) and identity else ('unknown', None)


def form_ready(intent):
    from app.services.shiprocket_pickup_service import digest
    return bool(intent.state == 'awaiting_confirmation' and not intent.confirmed_at
        and isinstance(intent.address, dict) and intent.address_digest
        and all(intent.address.get(field) for field in ['name', 'phone', 'address', 'city', 'state', 'pincode'])
        and digest(intent.address) == intent.address_digest)


async def notify_form(db, intent_id):
    """Invite the paid buyer to confirm an existing address. No OTP or booking."""
    from app.integrations.whatsapp_client import whatsapp_client_for
    from app.services.shiprocket_pickup_service import token_for
    intent = await db.get(Intent, intent_id, populate_existing=True)
    brand_slug = await db.scalar(select(Brand.slug).where(Brand.id == intent.brand_id)) if intent else None
    if not intent or not prospective(intent, brand_slug) or not form_ready(intent):
        return
    form_definition, _, brand_name = BRANDS[brand_slug]
    original_brand_id = intent.brand_id
    await db.execute(insert(Step).values(intent_id=intent.id, step=FORM_STEP, state='pending', result={})
        .on_conflict_do_nothing(constraint='uq_shiprocket_pickup_step'))
    await db.commit()
    ctx, reason = await context(db, intent)
    row = await db.scalar(select(Step).where(Step.intent_id == intent.id, Step.step == FORM_STEP)
        .with_for_update().execution_options(populate_existing=True))
    if row.state in FINISHED or row.state == 'cancelled':
        await db.commit()
        return
    data = row.result or {}
    if row.state == 'attempting':
        if datetime.fromisoformat(data['lease_until']) <= now():
            row.state, row.result = 'unknown', {**data, 'reason': 'interrupted_send'}
        await db.commit()
        return
    if reason:
        row.state, row.result = 'blocked', blocked(reason)
        await db.commit()
        return
    await db.refresh(intent)
    if not form_ready(intent):
        row.state, row.result = 'cancelled', {'reason': 'customer_already_proceeded'}
        await db.commit()
        return
    order, customer, conv, channel, window = ctx
    sender_id, recipient, buyer_id = channel.id, customer.phone, order.customer_id
    client = whatsapp_client_for(channel)
    if brand_slug == 'metalexpress':
        try:
            bound = await routed_waba(client, brand_slug)
        except Exception:
            bound = None
        if not bound:
            row.state, row.result = 'blocked', blocked('brand_channel_unverified')
            await db.commit()
            return
    if not window:
        try:
            approved = await approved_template(client, form_definition)
        except Exception:
            approved = False
        if not approved:
            row.state, row.result = 'blocked', blocked('form_template_required')
            await db.commit()
            return
    claim = str(uuid4())
    row.state, row.result = 'attempting', {'claim': claim, 'attempted_at': now().isoformat(),
        'lease_until': (now() + timedelta(minutes=2)).isoformat(),
        'conversation_id': str(conv.id), 'channel_id': str(channel.id),
        'buyer_id': str(buyer_id), 'recipient_hash': recipient_fingerprint(recipient),
        'mode': 'text' if window else 'template', 'brand_slug': brand_slug}
    await db.commit()  # Committed before the only customer-message mutation.
    ctx, reason = await context(db, intent)
    row = await db.scalar(select(Step).where(Step.id == row.id).with_for_update()
        .execution_options(populate_existing=True))
    if row.state != 'attempting' or (row.result or {}).get('claim') != claim:
        await db.commit()
        return
    if reason:
        row.state, row.result = 'blocked', blocked(reason)
        await db.commit()
        return
    current_order, current_customer, current_conv, current_channel, current_window = ctx
    if (current_channel.id != sender_id or current_customer.phone != recipient
        or current_order.customer_id != buyer_id or current_order.brand_id != original_brand_id
        or (window and not current_window)):
        row.state, row.result = 'blocked', blocked('identity_or_window_changed')
        await db.commit()
        return
    # Serialize the final phase check with the customer's confirmation. Once it
    # advances, no invitation is sent. This never acquires an Order mutation lock.
    intent = await db.scalar(select(Intent).where(Intent.id == intent_id).with_for_update()
        .execution_options(populate_existing=True))
    if intent.brand_id != original_brand_id:
        row.state, row.result = 'blocked', blocked('identity_or_window_changed')
        await db.commit()
        return
    if not prospective(intent, brand_slug) or not form_ready(intent):
        row.state, row.result = 'cancelled', {'reason': 'customer_already_proceeded'}
        await db.commit()
        return
    token = token_for(intent)
    caption = form_definition.summary(customer.name or 'there', order.order_number, mode='text' if window else 'template')
    payload = {'messaging_product': 'whatsapp', 'recipient_type': 'individual',
        'to': to_wa_send_number(recipient), 'biz_opaque_callback_data': 'cc-pickup-form-v1:' + str(row.id)}
    if window:
        payload.update(type='text', text={'body': form_definition.text_body(customer.name or 'there', order.order_number)
            + '\n\n' + form_definition.BUTTON_URL.replace('{{1}}', token), 'preview_url': False})
    else:
        payload.update(type='template', template={'name': form_definition.NAME,
            'language': {'code': form_definition.LANGUAGE},
            'components': form_definition.components(customer.name or 'there', order.order_number, token)})
    try:
        state, provider_id = await send_once(client, payload)
    except Exception:
        state, provider_id = 'unknown', None
    row.state, row.result = state, {**(row.result or {}), 'provider_id': provider_id,
        'reason': None if state == 'accepted' else 'provider_' + state,
        'delivery_status': 'accepted' if state == 'accepted' else None}
    if state == 'accepted':
        message = Message(conversation_id=conv.id, sender_type=SenderType.AGENT,
            message_type=MessageType.TEXT, content=caption, whatsapp_message_id=provider_id)
        db.add(message)
        await db.flush()
        row.result = {**row.result, 'message_id': str(message.id)}
    elif state in {'unknown', 'rejected'}:
        conv.needs_attention = True
    await db.commit()


async def notify(db, intent_id):
    from app.integrations.whatsapp_client import whatsapp_client_for
    from app.services.customer_pilot_media import upload_media
    from app.services.shiprocket_pickup_service import label_bytes
    intent = await db.get(Intent, intent_id)
    brand_slug = await db.scalar(select(Brand.slug).where(Brand.id == intent.brand_id)) if intent else None
    if not intent or not prospective(intent, brand_slug) or not ready(intent):
        return
    _, label_definition, brand_name = BRANDS[brand_slug]
    original_brand_id = intent.brand_id
    schedule = await db.scalar(select(Step).where(Step.intent_id == intent.id,
        Step.step == 'pickup', Step.state == 'succeeded'))
    if not schedule or not (schedule.result or {}).get('pickup_date'):
        return  # An AWB/label alone never establishes courier collection.
    await db.execute(insert(Step).values(intent_id=intent.id, step=STEP, state='pending', result={})
        .on_conflict_do_nothing(constraint='uq_shiprocket_pickup_step'))
    await db.commit()
    # Conversation -> outbox lock order matches takeover. Courier intent is never
    # held while acquiring a conversation lock, preserving existing payment locks.
    ctx, reason = await context(db, intent)
    row = await db.scalar(select(Step).where(Step.intent_id == intent.id, Step.step == STEP)
        .with_for_update().execution_options(populate_existing=True))
    if row.state in FINISHED:
        await db.commit()
        return
    data = row.result or {}
    if row.state in {'preparing', 'attempting'}:
        expires = datetime.fromisoformat(data['lease_until'])
        if expires > now():
            await db.commit()
            return
        if row.state == 'attempting':
            row.state, row.result = 'unknown', {**data, 'reason': 'interrupted_send'}
            await db.commit()
            return
    if reason:
        row.state, row.result = 'blocked', blocked(reason)
        await db.commit()
        return
    order, customer, conv, channel, window = ctx
    sender_id, recipient, buyer_id = channel.id, customer.phone, order.customer_id
    client = whatsapp_client_for(channel)
    if brand_slug == 'metalexpress':
        try:
            bound = await routed_waba(client, brand_slug)
        except Exception:
            bound = None
        if not bound:
            row.state, row.result = 'blocked', blocked('brand_channel_unverified')
            await db.commit()
            return
    if not window:
        try:
            approved = await approved_template(client, label_definition)
        except Exception:
            approved = False
        if not approved:
            row.state, row.result = 'blocked', blocked('template_required')
            await db.commit()
            return
    claim = str(uuid4())
    row.state, row.result = 'preparing', {'claim': claim, 'lease_until': (now() + timedelta(minutes=2)).isoformat()}
    await db.commit()
    filename = brand_name + '-collection-' + intent.id.hex[:12] + '.pdf'
    try:
        content = await label_bytes(db, intent)
        media_id = await upload_media(client, filename, content, 'application/pdf')
    except Exception:
        row = await db.scalar(select(Step).where(Step.id == row.id).with_for_update()
            .execution_options(populate_existing=True))
        if row.state == 'preparing' and (row.result or {}).get('claim') == claim:
            row.state, row.result = 'blocked', blocked('media_preparation_failed')
        await db.commit()
        return
    # Recheck ownership and recipient after the bounded media-only operation.
    ctx, reason = await context(db, intent)
    row = await db.scalar(select(Step).where(Step.id == row.id).with_for_update()
        .execution_options(populate_existing=True))
    if row.state != 'preparing' or (row.result or {}).get('claim') != claim:
        await db.commit()
        return
    if reason:
        row.state, row.result = 'blocked', blocked(reason)
        await db.commit()
        return
    order, customer, conv, channel, window_now = ctx
    if not window_now and window:
        row.state, row.result = 'blocked', blocked('window_closed')
        await db.commit()
        return
    values = [customer.name or 'there', order.order_number, intent.pickup_date, intent.courier, intent.awb]
    caption = label_definition.body(*values)
    payload = {'messaging_product': 'whatsapp', 'recipient_type': 'individual',
        'to': to_wa_send_number(customer.phone), 'biz_opaque_callback_data': 'cc-pickup-v1:' + str(row.id)}
    if window:
        payload.update(type='document', document={'id': media_id, 'filename': filename, 'caption': caption})
    else:
        payload.update(type='template', template={'name': label_definition.NAME,
            'language': {'code': label_definition.LANGUAGE},
            'components': label_definition.components(*values, media_id, filename)})
    row.state, row.result = 'attempting', {'attempted_at': now().isoformat(),
        'lease_until': (now() + timedelta(minutes=2)).isoformat(),
        'conversation_id': str(conv.id), 'channel_id': str(channel.id), 'mode': payload['type'],
        'buyer_id': str(buyer_id), 'recipient_hash': recipient_fingerprint(recipient), 'claim': claim,
        'brand_slug': brand_slug}
    await db.commit()  # Durable before the only message mutation.
    ctx, reason = await context(db, intent)
    row = await db.scalar(select(Step).where(Step.id == row.id).with_for_update()
        .execution_options(populate_existing=True))
    if row.state != 'attempting' or (row.result or {}).get('claim') != claim:
        await db.commit()
        return
    if reason:
        row.state, row.result = 'blocked', blocked(reason)
        await db.commit()
        return
    current_order, current_customer, current_conv, current_channel, current_window = ctx
    if (current_channel.id != sender_id or current_customer.phone != recipient
        or current_order.customer_id != buyer_id or current_order.brand_id != original_brand_id
        or (window and not current_window)):
        row.state, row.result = 'blocked', blocked('identity_or_window_changed')
        await db.commit()
        return
    try:
        state, provider_id = await send_once(client, payload)
    except Exception:
        state, provider_id = 'unknown', None
    # A genuine correlated callback can beat the POST result. Preserve receipt
    # proof even when the response is lost; never turn delivered into unknown.
    await db.refresh(row)
    proven_id = (row.result or {}).get('provider_id')
    if proven_id:
        if not provider_id or provider_id == proven_id:
            state, provider_id = 'accepted', proven_id
        else:
            state, provider_id = 'unknown', proven_id
    row.state, row.result = state, {**(row.result or {}), 'provider_id': provider_id,
        'reason': None if state == 'accepted' else 'provider_' + state,
        'delivery_status': (row.result or {}).get('delivery_status') or ('accepted' if state == 'accepted' else None)}
    if state == 'accepted':
        message = Message(conversation_id=conv.id, sender_type=SenderType.AGENT,
            message_type=MessageType.DOCUMENT, content=caption,
            media_url='pickup-label:' + str(intent.id), whatsapp_message_id=provider_id)
        db.add(message)
        await db.flush()
        row.result = {**row.result, 'message_id': str(message.id)}
    elif state in {'unknown', 'rejected'}:
        conv.needs_attention = True
    await db.commit()


async def process_due():
    for brand_slug in BRANDS:
        if enabled(brand_slug):
            await _process_due_brand(brand_slug)


async def _process_due_brand(brand_slug):
    from app.services.shiprocket_pickup_service import production_since
    cutoff = production_since(brand_slug)
    if not cutoff:
        return
    async with async_session_maker() as db:
        brand_id = await db.scalar(select(Brand.id).where(Brand.slug == brand_slug))
        if not brand_id:
            return
        # Interrupted message attempts remain uncertain even when courier
        # tracking has progressed; never replay them to clear a stale state.
        stale = list(await db.scalars(select(Step).join(Intent, Intent.id == Step.intent_id).where(
            Step.step.in_([STEP, FORM_STEP]), Step.state == 'attempting', Intent.order_id.is_not(None),
            Intent.purpose == 'order', Intent.brand_id == brand_id, Intent.created_at >= cutoff,
            Step.updated_at <= now() - timedelta(minutes=2))
            .with_for_update(of=Step, skip_locked=True).limit(20)))
        for row in stale:
            row.state, row.result = 'unknown', {**(row.result or {}), 'reason': 'interrupted_send'}
        await db.commit()
        obsolete = list(await db.scalars(select(Step).join(Intent, Intent.id == Step.intent_id).where(
            Step.step == FORM_STEP, Step.state.in_(['pending', 'blocked']),
            Intent.purpose == 'order', Intent.brand_id == brand_id, Intent.created_at >= cutoff,
            Intent.state != 'awaiting_confirmation')
            .with_for_update(of=Step, skip_locked=True).limit(20)))
        for row in obsolete:
            row.state, row.result = 'cancelled', {'reason': 'customer_already_proceeded'}
        await db.commit()
        form_ids = list(await db.scalars(select(Intent.id).outerjoin(Step,
            (Step.intent_id == Intent.id) & (Step.step == FORM_STEP)).where(
                Intent.order_id.is_not(None), Intent.purpose == 'order', Intent.brand_id == brand_id, Intent.created_at >= cutoff,
                Intent.state == 'awaiting_confirmation', Intent.confirmed_at.is_(None),
                Intent.address.is_not(None), Intent.address_digest.is_not(None),
                (Step.id.is_(None)) | (Step.state.in_(['pending', 'blocked', 'attempting'])
                    & (Step.updated_at <= now() - timedelta(minutes=2))))
            .order_by(Step.updated_at.asc().nullsfirst(), Intent.created_at).limit(20)))
        await db.commit()
        for identity in form_ids:
            try:
                row = await db.scalar(select(Step).where(Step.intent_id == identity, Step.step == FORM_STEP))
                if row and (row.result or {}).get('retry_at') and datetime.fromisoformat(row.result['retry_at']) > now():
                    continue
                await notify_form(db, identity)
            except Exception:
                await db.rollback()
        ids = list(await db.scalars(select(Intent.id).outerjoin(Step,
            (Step.intent_id == Intent.id) & (Step.step == STEP)).where(
                Intent.order_id.is_not(None), Intent.purpose == 'order', Intent.brand_id == brand_id, Intent.created_at >= cutoff,
                Intent.state.in_(READY_STATES),
                (Step.id.is_(None)) | (Step.state.in_(['pending', 'blocked', 'preparing', 'attempting'])
                    & (Step.updated_at <= now() - timedelta(minutes=2))))
            .order_by(Step.updated_at.asc().nullsfirst(), Intent.created_at).limit(20)))
        await db.commit()
        for identity in ids:
            try:
                row = await db.scalar(select(Step).where(Step.intent_id == identity, Step.step == STEP))
                if row and (row.result or {}).get('retry_at') and datetime.fromisoformat(row.result['retry_at']) > now():
                    continue
                await notify(db, identity)
            except Exception:
                await db.rollback()


async def record_receipt(db, provider_id, status, *, opaque=None, channel_id=None):
    if status not in {'sent', 'delivered', 'read', 'failed'}:
        return
    query = select(Step).where(Step.step.in_([STEP, FORM_STEP]))
    prefix = next((value for value in ['cc-pickup-v1:', 'cc-pickup-form-v1:']
        if opaque and opaque.startswith(value)), None)
    if prefix:
        try:
            query = query.where(Step.id == UUID(opaque.removeprefix(prefix)),
                Step.step == (FORM_STEP if prefix == 'cc-pickup-form-v1:' else STEP))
        except ValueError:
            return
    else:
        query = query.where(Step.result['provider_id'].astext == provider_id)
    row = await db.scalar(query.with_for_update())
    if not row:
        return  # Standard Message receipt fields also reconcile early callbacks.
    if channel_id is None or (row.result or {}).get('channel_id') != str(channel_id):
        return  # A receipt from another number must never reconcile this send.
    if row.state not in {'attempting', 'unknown', 'accepted'}:
        return
    existing = (row.result or {}).get('provider_id')
    if existing and existing != provider_id:
        return
    intent = await db.get(Intent, row.intent_id)
    brand_slug = await db.scalar(select(Brand.slug).where(Brand.id == intent.brand_id)) if intent else None
    if brand_slug not in BRANDS or (row.result or {}).get('brand_slug', 'carboncraft') != brand_slug:
        return
    previous = (row.result or {}).get('delivery_status', 'accepted')
    rank = {'accepted': 0, 'sent': 1, 'failed': 2, 'delivered': 3, 'read': 4}
    if rank.get(status, 0) >= rank.get(previous, 0):
        row.state = 'accepted'
        row.result = {**row.result, 'provider_id': provider_id, 'delivery_status': status,
            'receipt_at': now().isoformat(), 'reason': None}
    if not (row.result or {}).get('message_id'):
        # The POST may have timed out after Meta accepted it. A verified receipt
        # is sufficient to restore its inbox document without another send.
        order = await db.get(Order, intent.order_id) if intent and intent.order_id else None
        conv_id = (row.result or {}).get('conversation_id')
        conv = await db.get(Conversation, UUID(conv_id)) if conv_id else None
        customer = await db.get(Customer, order.customer_id) if order else None
        if (order and customer and conv and order.brand_id == intent.brand_id == conv.brand_id
            and order.customer_id == conv.customer_id and str(conv.channel_id) == str(channel_id)
            and (row.result or {}).get('buyer_id') == str(order.customer_id)
            and (row.result or {}).get('recipient_hash') == recipient_fingerprint(customer.phone)
            and brand_slug in BRANDS
            and (row.result or {}).get('brand_slug', 'carboncraft') == brand_slug):
            form_definition, label_definition, _ = BRANDS[brand_slug]
            message = Message(conversation_id=conv.id, sender_type=SenderType.AGENT,
                message_type=MessageType.TEXT if row.step == FORM_STEP else MessageType.DOCUMENT,
                content=form_definition.summary(customer.name or 'there', order.order_number,
                    mode=(row.result or {}).get('mode', 'template')) if row.step == FORM_STEP
                    else label_definition.body(customer.name or 'there', order.order_number,
                        intent.pickup_date, intent.courier, intent.awb),
                media_url=None if row.step == FORM_STEP else 'pickup-label:' + str(intent.id),
                whatsapp_message_id=provider_id)
            db.add(message)
            await db.flush()
            row.result = {**row.result, 'message_id': str(message.id)}
    await db.commit()


async def summary(db, intent_id, *, step=STEP):
    row = await db.scalar(select(Step).where(Step.intent_id == intent_id, Step.step == step))
    kind = 'confirm_collection_address' if step == FORM_STEP else 'collection_label'
    if not row:
        return {'kind': kind, 'state': 'pending', 'reason': None, 'delivery_status': None}
    data = row.result or {}
    # Message receipts cover callbacks that beat the send's outbox commit.
    status = data.get('delivery_status')
    if data.get('message_id'):
        message = await db.get(Message, UUID(data['message_id']))
        if message:
            status = 'read' if message.read_at else 'delivered' if message.delivered_at else 'failed' if message.failed_at else status
    return {'kind': kind, 'state': row.state, 'reason': data.get('reason'),
        'delivery_status': status, 'updated_at': row.updated_at}


async def message_label_bytes(db, message):
    """Called only after existing inbox authorization, with exact order binding."""
    from app.services.shiprocket_pickup_service import label_bytes
    try:
        if not message.media_url.startswith('pickup-label:'):
            raise ValueError('Not a pickup label')
        identity = UUID(message.media_url.removeprefix('pickup-label:'))
    except (ValueError, AttributeError):
        raise HTTPException(404, 'Collection label unavailable') from None
    intent = await db.get(Intent, identity)
    order = await db.get(Order, intent.order_id) if intent and intent.order_id else None
    conv = await db.get(Conversation, message.conversation_id)
    if (not order or not conv or intent.brand_id != order.brand_id
        or order.brand_id != conv.brand_id or order.customer_id != conv.customer_id):
        raise HTTPException(404, 'Collection label unavailable')
    return await label_bytes(db, intent)
