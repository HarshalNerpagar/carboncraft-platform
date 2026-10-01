"""Reviewed, conversation-scoped staff commands. Model output is only a proposal.

Ledger writes commit atomically with their audit/entry. Each notification records
its intent before calling Meta; retries never re-credit money or repeat a send.
"""
from decimal import Decimal
from datetime import timedelta
import hashlib
import json
import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from app.models import AgentRole, Channel, Customer, Message, MessageType, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.models.order_audit_log import OrderAuditAction
from app.services import customer_pilot as pilot


class StaffAction(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['record_qr_advance', 'send_order_details']
    order_number: str = Field(min_length=4, max_length=50)
    amount_paise: int | None = Field(ge=1, le=10000000)


async def order_for(db, conv, number, *, lock=False):
    query = select(Order).where(Order.order_number == number, Order.customer_id == conv.customer_id,
        Order.brand_id == conv.brand_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    order = await db.scalar(query)
    if not order:
        raise HTTPException(409, 'This order is not linked to this customer and brand.')
    return order


async def snapshot(db, order):
    payments = (await db.scalars(select(Payment).where(Payment.order_id == order.id).order_by(Payment.id))).all()
    value = {'order_id': str(order.id), 'status': order.status.value, 'amount': str(order.amount),
        'advance_paid': str(order.advance_paid), 'balance_paid': str(order.balance_paid),
        'payment_status': order.payment_status.value, 'review': order.awaiting_payment_verification,
        'flagged': order.flagged_for_review, 'details': str(order.card_details_submitted_at),
        'payments': [(str(p.id), str(p.amount), p.status.value, str(p.verified_at)) for p in payments]}
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


async def preview(db, conv, action):
    order = await order_for(db, conv, action.order_number)
    paid = (order.advance_paid or Decimal(0)) + (order.balance_paid or Decimal(0))
    if order.status not in {OrderStatus.PENDING, OrderStatus.ADVANCE_RECEIVED, OrderStatus.CONFIRMED}:
        raise HTTPException(409, 'This task is only available before production. Review the order in the orders page.')
    if order.currency != 'INR' or order.market != 'IN' or order.flagged_for_review:
        raise HTTPException(409, 'Review this order in the orders page before assigning this task.')
    amount = None
    if action.kind == 'record_qr_advance':
        # First advance only. Never overwrite a paid amount or reinterpret an
        # existing successful gateway transaction as a new manual receipt.
        success = await db.scalar(select(Payment.id).where(Payment.order_id == order.id,
            Payment.status.in_([TransactionStatus.SUCCESS, TransactionStatus.REFUNDED])).limit(1))
        if paid or success or order.payment_status not in {PaymentStatus.PENDING}:
            raise HTTPException(409, 'This order already has a payment. Use the orders page to reconcile additional receipts.')
        if action.amount_paise is None:
            raise HTTPException(409, 'Include the exact amount received in your task instruction.')
        amount = Decimal(action.amount_paise) / 100
        if amount > order.amount:
            raise HTTPException(409, 'The receipt exceeds the order total.')
    else:
        from app.services.customer_pilot_orders import details_allowed
        if action.amount_paise is not None or not details_allowed(order):
            raise HTTPException(409, 'A verified payment is required before sending the details form.')
        if order.card_details_submitted_at:
            raise HTTPException(409, 'The customer has already submitted their details.')
    return {'kind': action.kind, 'order_number': order.order_number, 'order_id': str(order.id),
        'amount_inr': str(amount) if amount is not None else None, 'paid_before_inr': str(paid),
        'paid_after_inr': str(paid + (amount or 0)), 'balance_after_inr': str(order.amount-paid-(amount or 0)),
        'status_before': order.status.value, 'status_after': 'confirmed' if amount else order.status.value,
        'method': 'UPI via QR' if amount else None, 'send_details': not bool(order.card_details_submitted_at),
        'snapshot': await snapshot(db, order)}


async def execute(db, cid, actor, identifier, *, receipt_confirmed=False, reference=None):
    from app.services import customer_pilot_collaboration as staff
    conv, session, cfg = await staff.access(db, cid, actor, write=True)
    row = await db.scalar(select(Entry).where(Entry.id == identifier, Entry.session_id == session.id))
    if not row or not (row.result or {}).get('action_preview'):
        raise HTTPException(404, 'Reviewed task unavailable')
    action = StaffAction.model_validate(row.result['action_request'])
    if action.kind == 'record_qr_advance' and actor.role != AgentRole.ADMIN:
        raise HTTPException(403, 'Only an admin can confirm receipt of a QR payment.')
    if row.status in {'executing', 'completed', 'action_review_needed'}:
        return {'status': row.status}  # At-most-once across retries and concurrent approvals.
    if row.status != 'ready' or not await staff.current(db, row, conv, session, cfg):
        raise HTTPException(409, 'The chat or order changed. Ask Mira for a fresh task review.')
    if not staff.window_open(conv) or conv.status == ConversationStatus.CLOSED or session.status == 'stopped':
        raise HTTPException(409, 'Check the customer messaging window and chat status before executing this task.')
    order = await order_for(db, conv, action.order_number, lock=True)
    fresh = await preview(db, conv, action)
    if fresh != row.result['action_preview']:
        raise HTTPException(409, 'The order or payment ledger changed. Ask for a fresh task review.')
    if action.kind == 'record_qr_advance':
        if receipt_confirmed is not True:
            raise HTTPException(422, 'Confirm that you checked receipt of these funds before recording the payment.')
        reference = (reference or '').strip().upper()
        if not re.fullmatch(r'[A-Z0-9-]{6,64}', reference):
            raise HTTPException(422, 'Enter the bank transaction reference / UTR from the received payment.')
        # Serialise the same receipt across different orders, not just this chat.
        await db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'),
            {'key': 'mira-qr-receipt:' + reference})
        existing = await db.scalar(select(Payment.id).where(
            (Payment.bank_reference == reference) | (Payment.upi_id == reference) | (Payment.razorpay_payment_id == reference)).limit(1))
        if existing:
            raise HTTPException(409, 'This transaction reference is already recorded. Review the existing receipt.')
        payment = Payment(id=uuid4(), order_id=order.id, brand_id=order.brand_id,
            amount=Decimal(fresh['amount_inr']), currency='INR', payment_type=PaymentType.ADVANCE,
            method=PaymentMethod.UPI, status=TransactionStatus.SUCCESS, bank_reference=reference,
            verified_amount=Decimal(fresh['amount_inr']), verified_at=pilot.now(),
            notes='UPI via QR; receipt explicitly confirmed by an admin in Work with Mira.',
            gateway_response={'mechanism': 'manual_upi_qr', 'staff_entry_id': str(row.id),
                'verified_by': str(actor.id), 'verification_source': 'admin_receipt_attestation'})
        db.add(payment)
        order.advance_paid = payment.amount
        order.payment_status = PaymentStatus.FULLY_PAID if payment.amount == order.amount else PaymentStatus.ADVANCE_PAID
        old_status = order.status.value
        order.status, order.confirmed_at = OrderStatus.CONFIRMED, pilot.now()
        order.verified_by_agent_id, order.awaiting_payment_verification = actor.id, False
        pending = (await db.scalars(select(Payment).where(Payment.order_id == order.id,
            Payment.status == TransactionStatus.PENDING).with_for_update())).all()
        for attempt in pending:
            # Preserve the original provider identity. A late success on it must
            # be reconciled, not silently treated as an additional advance.
            attempt.gateway_response = {**(attempt.gateway_response or {}), 'manual_receipt_recorded': str(payment.id)}
        from app.services.order_audit_service import order_audit_service
        await order_audit_service.log_action(db, order.id, OrderAuditAction.PAYMENT_RECEIVED, actor.id,
            'Admin-confirmed UPI QR advance recorded through Mira.',
            {'paid': fresh['paid_before_inr']}, {'paid': fresh['paid_after_inr'], 'payment_id': str(payment.id),
                'entry_id': str(row.id), 'method': 'upi_qr'})
        if old_status != 'confirmed':
            await order_audit_service.log_status_change(db, order.id, actor.id, old_status, 'confirmed')
        from app.services.order_pickup_workflow import sync_order
        await sync_order(db, order)
    await staff.pause(db, conv, session, actor)
    steps = (['confirmation'] if action.kind == 'record_qr_advance' else []) + (['details'] if fresh['send_details'] else [])
    row.status = 'executing'
    row.result = {**row.result, 'executed_by': str(actor.id), 'executed_at': pilot.now().isoformat(),
        'ledger_saved': action.kind == 'record_qr_advance',
        'notifications': [{'kind': kind, 'status': 'pending'} for kind in steps]}
    row.leased_until = pilot.now() + timedelta(seconds=120)
    await db.commit()  # Atomic money + audit + durable action, before notifications.
    return await notify(db, cid, actor, identifier)


async def notify(db, cid, actor, identifier):
    from app.services import customer_pilot_collaboration as staff
    from app.services.customer_pilot_receipt_notification import claim_details_template, details_template
    from app.integrations.whatsapp_client import whatsapp_client_for
    from app.integrations.http_pool import pooled_client
    from app.utils.phone import to_wa_send_number
    from app.services.order_message_templates import card_details_summary
    # Only execute's first caller invokes this dispatcher. There is no public
    # retry endpoint for partial/unknown results.
    for index in range(2):
        details_claim = None
        conv, session, cfg = await staff.access(db, cid, actor, write=True)
        row = await db.get(Entry, identifier, populate_existing=True)
        steps = [dict(s) for s in row.result['notifications']]
        if index >= len(steps):
            break
        step = steps[index]
        if step['status'] != 'pending':
            break
        order = await order_for(db, conv, row.result['action_preview']['order_number'], lock=True)
        from app.services.customer_pilot_orders import details_allowed
        if not staff.window_open(conv) or session.owner != 'human' or session.status == 'stopped' or conv.status == ConversationStatus.CLOSED or not details_allowed(order):
            step['status'] = 'blocked'
        customer = await db.get(Customer, conv.customer_id)
        channel = await db.get(Channel, conv.channel_id)
        if not customer or not customer.phone or not channel or not channel.is_active:
            step['status'] = 'blocked'
        if step['status'] == 'pending' and step['kind'] == 'details':
            if order.card_details_submitted_at:
                step['status'] = 'already_completed'
            else:
                try:
                    details_claim = await claim_details_template(order.id, return_token=True)
                    if not details_claim:
                        step['status'] = 'already_requested'
                except Exception:
                    step['status'] = 'blocked'
        if step['status'] != 'pending':
            row.result = {**row.result, 'notifications': steps}
            await db.commit()
            continue
        if step['kind'] == 'confirmation':
            received = Decimal(row.result['action_preview']['amount_inr'])
            balance = order.amount - (order.advance_paid or 0) - (order.balance_paid or 0)
            def inr(value):
                return f'₹{value:,.0f}' if value == value.to_integral() else f'₹{value:,.2f}'
            content = (f'✅ Your {inr(received)} advance has been received via UPI.\n\n'
                f'Order *{order.order_number}* is confirmed. '
                + (f'The remaining *{inr(balance)}* is payable once your card is ready.' if balance else 'Your payment is complete.'))
            payload = {'type': 'text', 'text': {'body': content, 'preview_url': False}}
        else:
            payload = {k: v for k, v in details_template(order, customer).items() if not k.startswith('_')}
            content = card_details_summary(customer.name or 'there', order.order_number)
        step['status'], step['attempted_at'] = 'sending', pilot.now().isoformat()
        row.result = {**row.result, 'notifications': steps}
        order_stamp = await snapshot(db, order)
        await db.commit()  # Never automatically repeat an attempted send.
        # Reacquire the conversation locks; takeover/opt-out can happen during commit.
        conv, session = await pilot.lock_session(db, session.id)
        row = await db.get(Entry, identifier, populate_existing=True)
        order = await order_for(db, conv, order.order_number, lock=True)
        if (session.owner != 'human' or session.status == 'stopped' or conv.status == ConversationStatus.CLOSED
                or not staff.window_open(conv) or not staff.can_edit(conv, actor)
                or not details_allowed(order) or await snapshot(db, order) != order_stamp):
            step['status'] = 'blocked'
        else:
            client = whatsapp_client_for(channel)
            url = client.base_url.replace('/v18.0/', '/v21.0/') + '/messages'
            try:
                async with pooled_client(timeout=20) as http:
                    response = await http.post(url, headers=client._get_headers(), json={
                        'messaging_product': 'whatsapp', 'recipient_type': 'individual',
                        'to': to_wa_send_number(customer.phone), **payload})
                if response.status_code >= 400:
                    step['status'] = 'rejected'
                else:
                    provider_id = response.json()['messages'][0]['id']
                    if not isinstance(provider_id, str) or not provider_id:
                        raise ValueError('Missing provider identity')
                    message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT,
                        agent_id=actor.id, message_type=MessageType.TEXT, content=content, whatsapp_message_id=provider_id)
                    db.add(message)
                    await db.flush()
                    step.update(status='sent', message_id=str(message.id))
                    conv.last_agent_reply_at = pilot.now()
                    if conv.first_agent_response_at is None:
                        conv.first_agent_response_at = pilot.now()
            except Exception:
                step['status'] = 'unknown'
        row.result = {**row.result, 'notifications': steps}
        await db.commit()
        if isinstance(details_claim, str):
            try:
                if step['status'] in {'rejected', 'blocked'}:
                    from app.services.customer_pilot_receipt_notification import release_details_claim
                    await release_details_claim(order.id, details_claim)
                elif step['status'] == 'sent':
                    from app.services.order_confirmation_delivery import register_card_details_message
                    await register_card_details_message(str(order.id), provider_id, details_claim)
            except Exception:
                pass  # Never retry an accepted or ambiguous customer message.
        if step['status'] == 'sent':
            try:
                await pilot.broadcast(message, conv, staff_name=actor.name)
            except Exception:
                pass
    conv, session = await pilot.lock_session(db, session.id)
    row = await db.get(Entry, identifier, populate_existing=True)
    ok = all(s['status'] in {'sent', 'already_completed', 'already_requested'} for s in row.result['notifications'])
    row.status = 'completed' if ok else 'action_review_needed'
    if not ok:
        conv.needs_attention = True
    row.result = {**row.result, 'answer': ('Task completed.' if ok else 'The saved order change remains in place. Review the notification results before resending anything.'), 'draft': ''}
    await db.commit()
    return {'status': row.status}
