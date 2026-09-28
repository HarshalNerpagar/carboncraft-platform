"""Deterministic payment acknowledgement through the agent's scoped outbox.

Called only AFTER receipt accounting commits. The run's source is the actual
outbound payment-link message, not a fabricated customer inbound; this preserves
PilotRun.message_id uniqueness without extending the customer messaging window.
"""
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select

from app.models import Message
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound
from app.models.order import Order
from app.models.payment import Payment, TransactionStatus
from app.services.customer_pilot_policy import _inr


async def notify_verified_payment(db, payment_id):
    from app.services import customer_pilot as pilot

    initial = await db.get(Payment, payment_id)
    binding = ((initial.gateway_response or {}).get('pilot') or {}) if initial else {}
    if not binding.get('session_id'):
        return
    # Accounting locks must already have been released by the caller. Match the
    # established conversation/session -> payment ordering used by dispatch.
    conv, session = await pilot.lock_session(db, UUID(binding['session_id']))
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
    order = await db.get(Order, payment.order_id)
    cfg = await pilot.config(db)
    reason = None
    if (metadata.get('mechanism') != 'hosted_link' or not cfg.get('real_payments')
        or not await pilot.scoped(db, cfg, conv)
        or str(conv.id) != binding.get('conversation_id') or order.conversation_id != conv.id
        or order.brand_id != conv.brand_id or order.customer_id != conv.customer_id):
        reason = 'scope_disabled'
    elif session.owner != 'pilot' or session.status != 'active' or conv.status == ConversationStatus.CLOSED:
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
    await pilot.cancel_pending(db, session, 'verified_payment_received')
    body = f"✅ *Payment received: {_inr(int(payment.amount * 100))}*"
    if binding.get('receipt_probe'):
        body = ('✅ *₹1 test payment received and verified*\n\nThe payment confirmation is working.'
                + '\nYour card orders and existing advance are unchanged. This test does not start production.')
    elif binding.get('production_order'):
        from app.services.customer_pilot_payments import details_link
        body += f"\nOrder: *{order.order_number}*"
        body += ('\n\nPlease add your engraving details and delivery address here:\n' + details_link(order)
                 if not order.card_details_submitted_at else '\n\nThank you. We have your order details.')
        if order.balance_due > 0:
            timing = 'on delivery' if metadata.get('quote', {}).get('spec', {}).get('payment_plan') == 'cod' else 'once your card is ready, before dispatch'
            body += f"\n\nRemaining {_inr(int(order.balance_due * 100))} {timing}."
    else:
        body += ('\n\nPlease send your name and delivery address, including city, state and PIN code.'
                 if not order.shipping_address else '\n\nThank you. We have your delivery details.')
    run = Run(id=uuid4(), session_id=session.id, message_id=source.id, revision=session.revision,
        status='sending', leased_until=pilot.now() + timedelta(seconds=180),
        proposal={'reply': body, 'rendered_reply': body, 'request_human': False,
                  '_source': 'verified_payment_receipt', '_payment_receipt_id': str(payment.id)})
    db.add(run)
    await db.flush()
    db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, status='pending',
        payload={'type': 'text', 'text': {'body': body, 'preview_url': False}}))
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
