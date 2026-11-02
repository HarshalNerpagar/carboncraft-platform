"""Deterministic payment acknowledgement through the agent's scoped outbox.

Called only AFTER receipt accounting commits. The run's source is the actual
outbound payment-link message, not a fabricated customer inbound; this preserves
PilotRun.message_id uniqueness without extending the customer messaging window.
"""
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import DateTime, cast, select, update

from app.models import Customer, Message
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound
from app.models.order import Order
from app.models.payment import Payment, TransactionStatus
from app.services.customer_pilot_policy import _inr


async def claim_details_template(order_id, *, return_token=False):
    """Share the existing website reminder's once-per-order send guard."""
    import redis.asyncio as aioredis
    from app.core.config import settings
    redis = aioredis.from_url(settings.redis_url)
    try:
        token = str(uuid4())
        fresh = bool(await redis.set(f'cc:cardreq:sent:{order_id}', token, nx=True, ex=86400))
        return token if fresh and return_token else fresh
    finally:
        await redis.aclose()


async def release_details_claim(order_id, token):
    """Only release our own claim after a definitive non-send / rejection."""
    import redis.asyncio as aioredis
    from app.core.config import settings
    redis = aioredis.from_url(settings.redis_url)
    try:
        await redis.eval("if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
            1, f'cc:cardreq:sent:{order_id}', token)
    finally:
        await redis.aclose()


def receipt_control(conv, session):
    """Ordinary receipts survive context refresh, never an ownership change."""
    return {'owner': session.owner, 'status': session.status, 'assigned_to': str(conv.assigned_to_id)}


def deferred_state(pilot, conv, session, previous=None, *, run_id=None):
    return {**(previous or {}), 'status': 'deferred', 'reason': 'private_action_pending',
            'control': (previous or {}).get('control') or receipt_control(conv, session),
            'deferred_at': (previous or {}).get('deferred_at') or pilot.now().isoformat(),
            'retry_after': (pilot.now() + timedelta(seconds=30)).isoformat(),
            **({'run_id': str(run_id)} if run_id else {})}


async def defer_run(db, conv, session, run, *, known_unsent_row_id=None):
    """Caller holds conversation lock and commits. Never replay uncertain I/O.

    known_unsent_row_id is only for the dispatcher's final check before calling
    the provider; it cannot be inferred by a background recovery process.
    """
    from app.services import customer_pilot as pilot
    proposal = run.proposal or {}
    if (proposal.get('_source') != 'verified_payment_receipt'
        or proposal.get('_staff_payment_receipt_entry_id')
        or run.status not in {'sending', 'receipt_waiting'}
        or session.owner != 'pilot' or session.status != 'active'
        or conv.status == ConversationStatus.CLOSED
        or (proposal.get('_receipt_control') and proposal['_receipt_control'] != receipt_control(conv, session))):
        return False
    rows = (await db.scalars(select(Outbound).where(Outbound.run_id == run.id))).all()
    if not rows or not any(r.status == 'pending' or r.id == known_unsent_row_id for r in rows):
        return False
    if any(r.status not in {'sent', 'pending'} and not
           (r.id == known_unsent_row_id and r.status == 'attempting') for r in rows):
        return False
    payment = await db.scalar(select(Payment).where(Payment.id == UUID(proposal['_payment_receipt_id']))
                              .with_for_update().execution_options(populate_existing=True))
    metadata = dict(payment.gateway_response or {}) if payment else {}
    notification = metadata.get('receipt_notification') or {}
    if (not payment or payment.status != TransactionStatus.SUCCESS or not payment.verified_at
        or notification.get('run_id') != str(run.id)):
        return False
    for row in rows:
        if row.id == known_unsent_row_id:
            row.status = 'pending'
    run.status, run.leased_until, run.lease_token = 'receipt_waiting', None, None
    run.proposal = {**proposal, '_receipt_deferred': True,
                    '_receipt_control': proposal.get('_receipt_control') or receipt_control(conv, session)}
    notification = deferred_state(pilot, conv, session, notification, run_id=run.id)
    payment.gateway_response = {**metadata, 'receipt_notification': notification}
    return True


async def resume_deferred(db, cfg, *, limit=10):
    """Poll durable receipt work, not customer/inference history."""
    from app.models import Conversation
    from app.services import customer_pilot as pilot
    if not cfg.get('brand_id') or not cfg.get('channel_id'):
        return 0
    ids = (await db.scalars(select(Payment.id).join(Order, Order.id == Payment.order_id)
        .join(Conversation, Conversation.id == Order.conversation_id)
        .where(Conversation.brand_id == cfg['brand_id'], Conversation.channel_id == cfg['channel_id'],
               Payment.gateway_response['receipt_notification']['status'].astext == 'deferred',
               Payment.gateway_response['receipt_notification']['retry_after'].astext.is_(None)
               | (cast(Payment.gateway_response['receipt_notification']['retry_after'].astext,
                       DateTime(timezone=True)) <= pilot.now()))
        .order_by(Payment.verified_at, Payment.id).limit(min(max(limit, 1), 20)))).all()
    await db.commit()
    for pid in ids:
        await notify_verified_payment(db, pid)
    return len(ids)


async def finish_dispatch(db, pilot, payment_id, run):
    run_id = run.id
    await pilot.dispatch(db, run_id)
    # An action may have deferred this receipt between preparation and send.
    # Preserve that durable state instead of replacing it with receipt_waiting.
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id)
        .with_for_update().execution_options(populate_existing=True))
    run = await db.get(Run, run_id, populate_existing=True)
    metadata = dict(payment.gateway_response or {})
    if run.status != 'receipt_waiting':
        payment.gateway_response = {**metadata, 'receipt_notification': {'status': run.status, 'run_id': str(run.id)}}
    await db.commit()


def details_template(order, customer):
    from app.api.website.orders import _make_card_link_token
    from app.services.order_message_templates import CARD_DETAILS_TEMPLATE_NAME, CARD_DETAILS_TEMPLATE_LANGUAGE
    name = (customer.name or '').strip() if customer else ''
    if not name or name.lower() == 'customer':
        name = 'there'
    return {'type': 'template', 'template': {'name': CARD_DETAILS_TEMPLATE_NAME,
        'language': {'code': CARD_DETAILS_TEMPLATE_LANGUAGE}, 'components': [
            {'type': 'body', 'parameters': [{'type': 'text', 'text': name}, {'type': 'text', 'text': order.order_number}]},
            {'type': 'button', 'sub_type': 'url', 'index': '0',
             'parameters': [{'type': 'text', 'text': _make_card_link_token(order.id)}]}]},
        '_template_summary': f'Card engraving and delivery details form sent for order {order.order_number}.',
        '_card_details_order_id': str(order.id)}


def receipt_body(payment, binding, order, metadata):
    body = f"✅ *Payment received: {_inr(int(payment.amount * 100))}*"
    if binding.get('receipt_probe'):
        body = ('✅ *₹1 test payment received and verified*\n\nThe payment confirmation is working.'
                + '\nYour card orders and existing advance are unchanged. This test does not start production.')
    elif binding.get('production_order'):
        body += f"\nOrder: *{order.order_number}*"
        cards = int(((metadata.get('quote') or {}).get('quantity')) or 1)
        if cards > 1:
            body += (f"\n{cards} cards in this order. The details form takes your first card; "
                "our team will take the details of the other card(s) separately.")
        if order.card_details_submitted_at:
            body += '\n\nThank you. We have your order details.'
        if order.balance_due > 0:
            timing = 'on delivery' if metadata.get('quote', {}).get('spec', {}).get('payment_plan') == 'cod' else 'once your card is ready, before dispatch'
            body += f"\n\nRemaining {_inr(int(order.balance_due * 100))} {timing}."
    else:
        body += ('\n\nPlease send your name and delivery address, including city, state and PIN code.'
                 if not order.shipping_address else '\n\nThank you. We have your delivery details.')
    return body


async def notify_verified_payment(db, payment_id):
    from app.services import customer_pilot as pilot

    initial = await db.get(Payment, payment_id)
    binding = ((initial.gateway_response or {}).get('pilot') or {}) if initial else {}
    if not binding.get('session_id'):
        return
    # Accounting locks must already have been released by the caller. Match the
    # established conversation/session -> order -> payment ordering used by
    # reviewed requests. Keep the receipt balance stable while it is prepared.
    conv, session = await pilot.lock_session(db, UUID(binding['session_id']))
    order = await db.scalar(select(Order).where(Order.id == initial.order_id)
        .with_for_update().execution_options(populate_existing=True))
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id)
        .with_for_update().execution_options(populate_existing=True))
    metadata = dict(payment.gateway_response or {})
    notification = metadata.get('receipt_notification') or {}
    if notification and notification.get('status') != 'deferred':
        # One invocation owns the durable attempt. Concurrent duplicate webhooks
        # must not race the dispatcher or retry an ambiguous Meta send.
        await db.commit()
        return
    if payment.status != TransactionStatus.SUCCESS or not payment.verified_at:
        await db.commit()
        return
    cfg = await pilot.config(db)
    staff_entry = None
    if metadata.get('staff_request'):
        from app.services.customer_pilot_staff_payment_receipt import authorized_entry, pending_request
        staff_entry = await authorized_entry(db, conv, session, payment)
        if not staff_entry and await pending_request(db, payment, session):
            # The staff sender calls this again after persisting its accepted
            # Message. Do not permanently suppress an early verified webhook.
            await db.commit()
            return
    reason = None
    if (metadata.get('mechanism') not in {'hosted_link', 'native'} or not cfg.get('real_payments')
        or not await pilot.scoped(db, cfg, conv)
        or str(conv.id) != binding.get('conversation_id') or order.conversation_id != conv.id
        or order.brand_id != conv.brand_id or order.customer_id != conv.customer_id):
        reason = 'scope_disabled'
    elif ((session.owner != 'pilot' or session.status != 'active') and not staff_entry) or conv.status == ConversationStatus.CLOSED:
        reason = 'human_or_stopped'
    elif not session.last_inbound_at or session.last_inbound_at < pilot.now() - timedelta(hours=23):
        reason = 'customer_window_closed'
    elif notification.get('control') and notification['control'] != receipt_control(conv, session):
        reason = 'receipt_control_changed'
    deferred_run = None
    if notification.get('run_id'):
        deferred_run = await db.get(Run, UUID(notification['run_id']), populate_existing=True)
        if (not deferred_run or deferred_run.session_id != session.id
            or (deferred_run.proposal or {}).get('_payment_receipt_id') != str(payment.id)
            or deferred_run.status != 'receipt_waiting'):
            payment.gateway_response = {**metadata, 'receipt_notification': {
                'status': deferred_run.status if deferred_run else 'skipped',
                'reason': 'deferred_run_not_resumable', 'run_id': notification['run_id']}}
            await db.commit()
            return
    source = None
    if not reason:
        source = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
            Message.whatsapp_message_id == metadata.get('whatsapp_message_id')).limit(1))
        existing = await db.scalar(select(Run.id).where(Run.message_id == source.id)) if source else None
        if not source or (existing and (not deferred_run or existing != deferred_run.id)):
            reason = 'payment_message_source_unavailable'
    if reason:
        payment.gateway_response = {**metadata, 'receipt_notification': {'status': 'skipped', 'reason': reason}}
        if deferred_run:
            deferred_run.status, deferred_run.error = 'cancelled', reason
            await db.execute(update(Outbound).where(Outbound.run_id == deferred_run.id,
                                                   Outbound.status == 'pending').values(status='cancelled'))
        await db.commit()
        return
    from app.services.customer_pilot_staff_control import dispatch_pending
    if await dispatch_pending(db, session):
        payment.gateway_response = {**metadata, 'receipt_notification': deferred_state(
            pilot, conv, session, notification, run_id=deferred_run.id if deferred_run else None)}
        await db.commit()
        return
    if deferred_run:
        states = (await db.scalars(select(Outbound.status).where(Outbound.run_id == deferred_run.id))).all()
        if not states or any(status not in {'pending', 'sent'} for status in states):
            payment.gateway_response = {**metadata, 'receipt_notification': {
                'status': 'skipped', 'reason': 'deferred_outbox_not_resumable', 'run_id': str(deferred_run.id)}}
            await db.commit()
            return
        deferred_run.status, deferred_run.revision = 'sending', session.revision
        deferred_run.leased_until = pilot.now() + timedelta(seconds=180)
        deferred_run.proposal = {k: v for k, v in deferred_run.proposal.items() if k != '_receipt_deferred'}
        body_row = await db.scalar(select(Outbound).where(Outbound.run_id == deferred_run.id,
                                                        Outbound.ordinal == 0, Outbound.status == 'pending'))
        if body_row:
            body = receipt_body(payment, binding, order, metadata)
            body_row.payload = {'type': 'text', 'text': {'body': body, 'preview_url': False}}
            deferred_run.proposal = {**deferred_run.proposal, 'reply': body, 'rendered_reply': body}
        payment.gateway_response = {**metadata, 'receipt_notification': {'status': 'queued', 'run_id': str(deferred_run.id)}}
        await db.commit()
        await finish_dispatch(db, pilot, payment_id, deferred_run)
        return
    if staff_entry:
        from app.services.customer_pilot_followups import cancel
        await cancel(db, session, 'verified_payment_received')
    else:
        await pilot.cancel_pending(db, session, 'verified_payment_received')
    body = receipt_body(payment, binding, order, metadata)
    run = Run(id=uuid4(), session_id=session.id, message_id=source.id, revision=session.revision,
        status='sending', leased_until=pilot.now() + timedelta(seconds=180),
        proposal={'reply': body, 'rendered_reply': body, 'request_human': False,
                  '_source': 'verified_payment_receipt', '_payment_receipt_id': str(payment.id),
                  '_receipt_control': receipt_control(conv, session),
                  **({'_staff_payment_receipt_entry_id': str(staff_entry.id)} if staff_entry else {})})
    db.add(run)
    await db.flush()
    db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, status='pending',
        payload={'type': 'text', 'text': {'body': body, 'preview_url': False}}))
    if binding.get('production_order') and not order.card_details_submitted_at:
        try:
            claimed = await claim_details_template(order.id)
        except Exception:
            claimed = False
        if claimed:
            customer = await db.get(Customer, order.customer_id)
            db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=1, status='pending', payload=details_template(order, customer)))
        else:
            from app.models.customer_pilot import PilotTask
            conv.needs_attention = True
            from app.services.customer_pilot_tasks import record_task
            await record_task(db, session, run, kind='payment_review', title='Check order-details form delivery',
                summary='Advance verified. Secure form send guard was already claimed or unavailable. Check delivery before resending the existing form.')
    payment.gateway_response = {**metadata, 'receipt_notification': {'status': 'queued', 'run_id': str(run.id)}}
    await db.commit()  # Durable trigger/outbox before any provider operation.
    await finish_dispatch(db, pilot, payment_id, run)
