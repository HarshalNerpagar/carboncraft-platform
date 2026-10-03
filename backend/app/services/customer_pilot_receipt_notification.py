"""Deterministic payment acknowledgement through the agent's scoped outbox.

Called only AFTER receipt accounting commits. The run's source is the actual
outbound payment-link message, not a fabricated customer inbound; this preserves
PilotRun.message_id uniqueness without extending the customer messaging window.
"""
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select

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
    if metadata.get('receipt_notification'):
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
    source = None
    if not reason:
        source = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
            Message.whatsapp_message_id == metadata.get('whatsapp_message_id')).limit(1))
        if not source or await db.scalar(select(Run.id).where(Run.message_id == source.id)):
            reason = 'payment_message_source_unavailable'
    if reason:
        payment.gateway_response = {**metadata, 'receipt_notification': {'status': 'skipped', 'reason': reason}}
        await db.commit()
        return
    if staff_entry:
        from app.services.customer_pilot_followups import cancel
        await cancel(db, session, 'verified_payment_received')
    else:
        await pilot.cancel_pending(db, session, 'verified_payment_received')
    body = f"✅ *Payment received: {_inr(int(payment.amount * 100))}*"
    if binding.get('receipt_probe'):
        body = ('✅ *₹1 test payment received and verified*\n\nThe payment confirmation is working.'
                + '\nYour card orders and existing advance are unchanged. This test does not start production.')
    elif binding.get('production_order'):
        body += f"\nOrder: *{order.order_number}*"
        if order.card_details_submitted_at:
            body += '\n\nThank you. We have your order details.'
        if order.balance_due > 0:
            timing = 'on delivery' if metadata.get('quote', {}).get('spec', {}).get('payment_plan') == 'cod' else 'once your card is ready, before dispatch'
            body += f"\n\nRemaining {_inr(int(order.balance_due * 100))} {timing}."
    else:
        body += ('\n\nPlease send your name and delivery address, including city, state and PIN code.'
                 if not order.shipping_address else '\n\nThank you. We have your delivery details.')
    run = Run(id=uuid4(), session_id=session.id, message_id=source.id, revision=session.revision,
        status='sending', leased_until=pilot.now() + timedelta(seconds=180),
        proposal={'reply': body, 'rendered_reply': body, 'request_human': False,
                  '_source': 'verified_payment_receipt', '_payment_receipt_id': str(payment.id),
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
            db.add(PilotTask(session_id=session.id, run_id=run.id, kind='payment_review',
                title='Check order-details form delivery', status='open',
                summary='Advance verified. Secure form send guard was already claimed or unavailable. Check delivery before resending the existing form.'))
    payment.gateway_response = {**metadata, 'receipt_notification': {'status': 'queued', 'run_id': str(run.id)}}
    await db.commit()  # Durable trigger/outbox before any provider operation.
    await pilot.dispatch(db, run.id)
    # The outbox remains authoritative if the process stops before this summary.
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id)
        .with_for_update().execution_options(populate_existing=True))
    run = await db.get(Run, run.id, populate_existing=True)
    metadata = dict(payment.gateway_response or {})
    payment.gateway_response = {**metadata, 'receipt_notification': {'status': run.status, 'run_id': str(run.id)}}
    await db.commit()
