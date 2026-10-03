"""Narrow receipt continuation for a staff-approved native advance request.

This authorizes only the verified receipt and secure details form associated
with the persisted task. It never resumes autonomous customer conversation.
"""
from uuid import UUID

from app.models import Agent, Message
from app.models.order import Order
from app.models.payment import Payment, TransactionStatus
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry


def identifier(value):
    try:
        return UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


async def request_entry(db, payment, session):
    metadata = payment.gateway_response or {}
    grant = metadata.get('staff_request') or {}
    eid = identifier(grant.get('entry_id'))
    if not eid or metadata.get('mechanism') != 'native':
        return None
    entry = await db.get(Entry, eid, populate_existing=True)
    if (not entry or entry.session_id != session.id
        or (entry.result or {}).get('action_request', {}).get('kind') != 'send_advance_request'
        or (entry.result or {}).get('executed_by') != grant.get('actor_id')
        or (entry.result or {}).get('payment_id') != str(payment.id)):
        return None
    return entry


async def pending_request(db, payment, session):
    """An early receipt may beat persistence of the outgoing request response."""
    entry = await request_entry(db, payment, session)
    return bool(entry and entry.status == 'executing')


async def authorized_entry(db, conv, session, payment):
    from app.services.customer_pilot_collaboration import can_edit
    metadata = payment.gateway_response or {}
    grant = metadata.get('staff_request') or {}
    binding = metadata.get('pilot') or {}
    if (session.owner != 'human' or session.status != 'paused'
        or payment.status != TransactionStatus.SUCCESS or not payment.verified_at
        or payment.brand_id != conv.brand_id
        or not binding.get('production_order')
        or binding.get('session_id') != str(session.id)
        or binding.get('conversation_id') != str(conv.id)
        or binding.get('customer_id') != str(conv.customer_id)
        or binding.get('channel_id') != str(conv.channel_id)
        or grant.get('revision') != session.revision):
        return None
    entry = await request_entry(db, payment, session)
    if not entry or entry.status != 'completed':
        return None
    result = entry.result or {}
    if (result.get('executed_by') != grant.get('actor_id')
        or result.get('executed_revision') != session.revision):
        return None
    actor_id = identifier(grant.get('actor_id'))
    actor = await db.get(Agent, actor_id) if actor_id else None
    order = await db.get(Order, payment.order_id)
    if (not actor or not can_edit(conv, actor) or not order
        or order.conversation_id != conv.id or order.customer_id != conv.customer_id
        or order.brand_id != conv.brand_id):
        return None
    step = next((s for s in result.get('notifications', [])
        if s.get('kind') == 'payment_request' and s.get('status') == 'sent'), None)
    mid = identifier((step or {}).get('message_id'))
    if not mid or not step.get('provider_id') or step['provider_id'] != metadata.get('whatsapp_message_id'):
        return None
    source = await db.get(Message, mid)
    if (not source or source.conversation_id != conv.id or source.agent_id != actor.id
        or source.whatsapp_message_id != step['provider_id']
        or source.failed_at and not (source.delivered_at or source.read_at)):
        return None
    return entry


async def authorized_run(db, cfg, conv, session, run):
    from app.services import customer_pilot as pilot
    proposal = run.proposal or {}
    pid = identifier(proposal.get('_payment_receipt_id'))
    if (proposal.get('_source') != 'verified_payment_receipt' or not pid
        or run.session_id != session.id or run.revision != session.revision
        or not cfg.get('real_payments') or not await pilot.scoped(db, cfg, conv)):
        return False
    payment = await db.get(Payment, pid, populate_existing=True)
    if not payment:
        return False
    entry = await authorized_entry(db, conv, session, payment)
    notification = (payment.gateway_response or {}).get('receipt_notification') or {}
    if (not entry or proposal.get('_staff_payment_receipt_entry_id') != str(entry.id)
        or notification.get('run_id') != str(run.id)):
        return False
    return any(s.get('kind') == 'payment_request' and s.get('message_id') == str(run.message_id)
        and s.get('status') == 'sent' for s in entry.result.get('notifications', []))
