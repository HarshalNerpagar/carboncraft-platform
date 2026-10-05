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
from app.models.order import Order, OrderStatus, PaymentStatus, ServiceType
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.models.order_audit_log import OrderAuditAction
from app.services import customer_pilot as pilot
from app.services.customer_pilot_operations import OrderTerms, ORDER_OPERATIONS, RECEIPT_OPERATIONS


class StaffAction(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['record_qr_advance', 'send_order_details', 'add_pickup', 'send_advance_request', 'create_order', 'create_paid_order', 'update_order_terms', 'link_order']
    order_number: str | None = Field(min_length=4, max_length=50)
    amount_paise: int | None = Field(ge=1, le=10000000)
    order_terms: OrderTerms | None = None
    payment_method: Literal['direct_upi_qr', 'hosted_link', 'native'] | None = None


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
    from app.services.order_pickup_workflow import address_digest
    money = lambda value: format(Decimal(value or 0), '.2f')
    value = {'customer_id': str(order.customer_id), 'conversation_id': str(order.conversation_id), 'pickup': order.pickup_requested, 'address': address_digest(order),
        'service': order.service_type.value, 'country': order.shipping_country,
        'subtotal': money(order.subtotal), 'discount': money(order.discount),
        'tracking': order.tracking_number, 'shipped': str(order.shipped_at), 'order_id': str(order.id), 'status': order.status.value, 'amount': money(order.amount),
        'advance_paid': money(order.advance_paid), 'balance_paid': money(order.balance_paid),
        'payment_status': order.payment_status.value, 'review': order.awaiting_payment_verification,
        'flagged': order.flagged_for_review, 'details': str(order.card_details_submitted_at),
        'payments': [(str(p.id), money(p.amount), p.status.value, str(p.verified_at)) for p in payments]}
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


async def preview(db, conv, action, *, payment_decision=None):
    if action.kind == 'link_order':
        from app.services.customer_pilot_order_link import prepare
        return await prepare(db, conv, action)
    if action.kind in ORDER_OPERATIONS:
        from app.services.customer_pilot_operations import prepare
        return await prepare(db, conv, action)
    if action.order_terms is not None:
        raise HTTPException(409, 'Order terms belong on an order creation or update operation.')
    if action.kind == 'send_advance_request':
        from app.services.customer_pilot_staff_payments import preview as advance_preview
        return await advance_preview(db, conv, action, payment_decision=payment_decision)
    order = await order_for(db, conv, action.order_number)
    paid = (order.advance_paid or Decimal(0)) + (order.balance_paid or Decimal(0))
    if order.status not in {OrderStatus.PENDING, OrderStatus.ADVANCE_RECEIVED, OrderStatus.CONFIRMED}:
        raise HTTPException(409, 'This task is only available before production. Review the order in the orders page.')
    if order.currency != 'INR' or order.market != 'IN' or order.flagged_for_review:
        raise HTTPException(409, 'Review this order in the orders page before assigning this task.')
    amount = None
    pickup = action.kind == 'add_pickup'
    extra = {}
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
    elif pickup:
        from app.models import Brand
        from app.models.order_item import OrderItem
        from app.models.order_pickup import OrderPickupTask
        from app.services.customer_pilot_orders import details_allowed
        from app.services.order_pickup_workflow import address_digest
        if action.amount_paise not in {None, 40000}:
            raise HTTPException(409, 'The pickup fee is ₹400. Review the requested amount.')
        if order.pickup_requested or await db.scalar(select(OrderPickupTask.id).where(OrderPickupTask.order_id == order.id)):
            raise HTTPException(409, 'Pickup is already recorded for this order. No additional fee was added.')
        if (order.service_type != ServiceType.FULL_SERVICE or order.shipping_country != 'IN'
                or order.tracking_number or order.shipped_at
                or await db.scalar(select(Brand.slug).where(Brand.id == order.brand_id)) != 'carboncraft'):
            raise HTTPException(409, 'Pickup can only be added to a domestic CarbonCraft full-service order before shipping.')
        if not details_allowed(order) or paid < (order.advance_amount or 0) or paid > order.amount:
            raise HTTPException(409, 'Verify the required advance before adding pickup.')
        if order.amount != order.subtotal - order.discount:
            raise HTTPException(409, 'Review this order’s price breakdown before adding pickup.')
        items = list(await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
        if items and (sum(i.total for i in items) != order.amount
                or sum(i.unit_price * i.quantity for i in items) != order.subtotal):
            raise HTTPException(409, 'Review the order items before adding pickup.')
        payments = list(await db.scalars(select(Payment).where(Payment.order_id == order.id)))
        if any(p.status == TransactionStatus.REFUNDED or (p.status == TransactionStatus.PENDING
                and not (p.gateway_response or {}).get('manual_receipt_recorded')) for p in payments):
            raise HTTPException(409, 'Reconcile the outstanding payment request before changing the balance.')
        extra = {'pickup_fee_inr': '400.00', 'total_before_inr': str(order.amount),
            'total_after_inr': str(order.amount + Decimal('400')),
            'pickup_address_available': bool(address_digest(order))}
    else:
        from app.services.customer_pilot_orders import details_allowed
        if action.amount_paise is not None or not details_allowed(order):
            raise HTTPException(409, 'A verified payment is required before sending the details form.')
        if order.card_details_submitted_at:
            raise HTTPException(409, 'The customer has already submitted their details.')
    return {'kind': action.kind, 'order_number': order.order_number, 'order_id': str(order.id),
        'amount_inr': str(amount) if amount is not None else None, 'paid_before_inr': str(paid),
        'paid_after_inr': str(paid + (amount or 0)), 'balance_after_inr': str(order.amount-paid-(amount or 0)+(Decimal('400') if pickup else 0)),
        'status_before': order.status.value, 'status_after': 'confirmed' if amount else order.status.value,
        'method': 'UPI via QR' if amount else None, 'send_details': not pickup and not bool(order.card_details_submitted_at), **extra,
        'snapshot': await snapshot(db, order)}


async def execute(db, cid, actor, identifier, *, receipt_confirmed=False, reference=None, review_token=None):
    from app.services import customer_pilot_collaboration as staff
    conv, session, cfg = await staff.access(db, cid, actor, write=True)
    row = await db.scalar(select(Entry).where(Entry.id == identifier, Entry.session_id == session.id))
    if not row or not (row.result or {}).get('action_preview'):
        raise HTTPException(404, 'Reviewed task unavailable')
    action = StaffAction.model_validate(row.result['action_request'])
    if action.kind in RECEIPT_OPERATIONS | ORDER_OPERATIONS | {'link_order'} and actor.role != AgentRole.ADMIN:
        raise HTTPException(403, 'An admin must approve receipt verification, order changes and customer linking.')
    if row.status in {'executing', 'completed', 'action_review_needed'}:
        return {'status': row.status}  # At-most-once across retries and concurrent approvals.
    # HTTP callers always supply a token (empty if an older client omitted it).
    # Internal callers still use the same current-context and ledger checks.
    if review_token is not None:
        from app.services.customer_pilot_review_contract import review_token as expected_token
        if not review_token or review_token != expected_token(row.id, row.result):
            raise HTTPException(409, 'This task review changed. Reload the panel and review the complete action before executing.')
    if row.status != 'ready' or not await staff.current(db, row, conv, session, cfg):
        raise HTTPException(409, 'The chat or order changed. Ask Mira for a fresh task review.')
    if action.kind == 'link_order':
        from app.services.customer_pilot_order_link import execute as link_execute
        return await link_execute(db, conv, session, row, actor, action)
    if action.kind not in ORDER_OPERATIONS and (not staff.window_open(conv) or conv.status == ConversationStatus.CLOSED or session.status == 'stopped'):
        raise HTTPException(409, 'Check the customer messaging window and chat status before executing this task.')
    if action.kind == 'send_advance_request':
        from app.services.customer_pilot_staff_payments import execute as advance_execute
        return await advance_execute(db, conv, session, cfg, row, actor, action)
    # Validate receipt input before any order insert/update or sequence allocation.
    receipt_evidence = None
    if action.kind in RECEIPT_OPERATIONS:
        if receipt_confirmed is not True:
            raise HTTPException(422, 'Confirm that you checked receipt of these funds before recording the payment.')
        from app.services.customer_pilot_receipt_evidence import execution_evidence, reserve_receipt
        reference, receipt_evidence = await execution_evidence(db, conv, row.result, reference)
        await reserve_receipt(db, reference, receipt_evidence)
    # Serialize operational creation across two conversations for the same customer.
    await db.scalar(select(Customer).where(Customer.id == conv.customer_id).with_for_update())
    order = await order_for(db, conv, action.order_number, lock=True) if action.order_number else None
    fresh = await preview(db, conv, action)
    if fresh != row.result['action_preview']:
        raise HTTPException(409, 'The order or payment ledger changed. Ask for a fresh task review.')
    if action.kind in ORDER_OPERATIONS:
        from app.services.customer_pilot_operations import apply as apply_operation
        order = await apply_operation(db, conv, row, actor, action, fresh)
        fresh = {**fresh, 'order_number': order.order_number, 'order_id': str(order.id)}
        row.result = {**row.result, 'action_preview': fresh, 'order_saved': True}
    if action.kind in RECEIPT_OPERATIONS:
        payment = Payment(id=uuid4(), order_id=order.id, brand_id=order.brand_id,
            amount=Decimal(fresh['amount_inr']), currency='INR', payment_type=PaymentType.ADVANCE,
            method=PaymentMethod.UPI, status=TransactionStatus.SUCCESS, bank_reference=reference,
            verified_amount=Decimal(fresh['amount_inr']), verified_at=pilot.now(),
            notes='UPI via QR; receipt explicitly confirmed by an admin in Work with Mira.',
            gateway_response={'mechanism': 'manual_upi_qr', 'staff_entry_id': str(row.id),
                'receipt_evidence': receipt_evidence,
                'reference_source': ('screenshot' if receipt_evidence and reference == receipt_evidence.get('reference') else 'staff') if reference else 'screenshot_without_visible_reference',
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
    if action.kind == 'add_pickup':
        from app.models.order_item import OrderItem
        from app.services.order_audit_service import order_audit_service
        from app.services.order_pickup_workflow import sync_order
        old = {'pickup_requested': False, 'total': str(order.amount), 'balance': str(order.balance_due)}
        items = list(await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).with_for_update()))
        order.pickup_requested = True
        order.subtotal += Decimal('400')
        order.amount += Decimal('400')
        if order.payment_status == PaymentStatus.FULLY_PAID:
            order.payment_status = PaymentStatus.ADVANCE_PAID
        if items:
            db.add(OrderItem(order_id=order.id, product_name='Doorstep pickup', product_sku='CC-PICKUP',
                quantity=1, unit_price=Decimal('400'), discount=Decimal('0'), total=Decimal('400')))
        task = await sync_order(db, order)
        if not task or task.status not in {'verify_address', 'awaiting_address'}:
            raise HTTPException(409, 'Pickup intake needs review. No change was saved.')
        await order_audit_service.log_action(db, order.id, OrderAuditAction.DETAILS_UPDATED, actor.id,
            'Mira: approved ₹400 pickup add-on charged to remaining balance; existing receipts preserved.',
            old, {'pickup_requested': True, 'total': str(order.amount), 'balance': str(order.balance_due),
                'entry_id': str(row.id), 'pickup_task_id': str(task.id), 'pickup_status': task.status})
        conv.needs_attention = True
    from app.services.customer_pilot_staff_control import begin_action
    await begin_action(db, conv, session, row)
    steps = (['confirmation'] if action.kind in RECEIPT_OPERATIONS else []) + (['details'] if fresh['send_details'] else [])
    if action.kind == 'add_pickup':
        steps = ['pickup']
    row.status = 'executing'
    row.result = {**row.result, 'executed_by': str(actor.id), 'executed_at': pilot.now().isoformat(),
        'ledger_saved': action.kind in RECEIPT_OPERATIONS, 'pickup_saved': action.kind == 'add_pickup',
        'executed_order_snapshot': await snapshot(db, order),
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
    # execute/retry acquire the conversation lock and a durable execution lease.
    from app.services.customer_pilot_staff_control import control_current
    for index in range(2):
        details_claim = None
        conv, session, cfg = await staff.access(db, cid, actor, write=True)
        row = await db.get(Entry, identifier, populate_existing=True)
        steps = [dict(s) for s in row.result['notifications']]
        if index >= len(steps):
            break
        step = steps[index]
        if step['status'] != 'pending':
            continue
        order = await order_for(db, conv, row.result['action_preview']['order_number'], lock=True)
        from app.services.customer_pilot_orders import details_allowed
        if not staff.window_open(conv) or not control_current(row, conv, session) or session.status == 'stopped' or conv.status == ConversationStatus.CLOSED or not details_allowed(order):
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
        pickup_task = None
        if step['kind'] == 'pickup':
            from app.models.order_pickup import OrderPickupTask
            from app.services.order_pickup_workflow import eligible, address_digest
            from app.services.customer_pilot_payments import details_link
            pickup_task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == order.id).with_for_update())
            if not eligible(order) or not pickup_task or pickup_task.notice_state not in {None, 'rejected', 'blocked'} or pickup_task.status not in {'awaiting_address', 'verify_address'}:
                step['status'] = 'blocked'
                row.result = {**row.result, 'notifications': steps}
                await db.commit()
                continue
            content = (f'📦 Doorstep pickup has been added to order *{order.order_number}*.\n\n'
                f'The ₹400 pickup fee is included in your remaining balance of *₹{order.balance_due:,.0f}*, payable once your card is ready.\n\n'
                + ('We have your address. Our team will call you to verify it before arranging collection.' if address_digest(order)
                   else 'Please add your pickup address through your secure order form:\n' + details_link(order)
                   + '\n\nOur team will call you to verify it before arranging collection.'))
            payload = {'type': 'text', 'text': {'body': content, 'preview_url': False}}
            pickup_task.notice_state = 'unknown'
        elif step['kind'] == 'confirmation':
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
        if (not control_current(row, conv, session) or session.status == 'stopped' or conv.status == ConversationStatus.CLOSED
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
                if response.status_code >= 500:
                    step['status'] = 'unknown'
                elif response.status_code >= 400:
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
                    session.last_reply_at = message.created_at
                    conv.last_agent_reply_at = pilot.now()
                    if conv.first_agent_response_at is None:
                        conv.first_agent_response_at = pilot.now()
            except Exception:
                step['status'] = 'unknown'
        row.result = {**row.result, 'notifications': steps}
        if pickup_task:
            pickup_task.notice_state = step['status']
            if step['status'] == 'sent':
                pickup_task.notice_provider_id = provider_id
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
    row.leased_until = None
    if not ok:
        conv.needs_attention = True
    row.result = {**row.result, 'answer': ('Task completed.' if ok else 'The saved order change remains in place. Review the notification results before resending anything.'), 'draft': ''}
    await db.commit()
    return {'status': row.status}


async def retry_notifications(db, cid, actor, identifier):
    """Explicit recovery resumes only proven unsent steps, never financial work."""
    from app.services import customer_pilot_collaboration as staff
    from app.services.customer_pilot_staff_control import begin_action
    conv, session, cfg = await staff.access(db, cid, actor, write=True)
    row = await db.scalar(select(Entry).where(Entry.id == identifier, Entry.session_id == session.id))
    if not row or not (row.result or {}).get('action_preview'):
        raise HTTPException(404, 'Task unavailable')
    if row.status == 'completed':
        return {'status': row.status}
    if row.status == 'executing' and row.leased_until and row.leased_until > pilot.now():
        return {'status': row.status}
    if row.status not in {'action_review_needed', 'executing'}:
        raise HTTPException(409, 'This task has no saved notification work to resume.')
    steps = [dict(s) for s in row.result.get('notifications', [])]
    if not steps or any(s['status'] in {'sending', 'unknown'} for s in steps):
        raise HTTPException(409, 'Delivery is uncertain. Check the provider result before retrying this task.')
    if any(s['kind'] not in {'confirmation', 'details', 'pickup'} for s in steps):
        raise HTTPException(409, 'Use the payment request review to resolve this send.')
    if not staff.window_open(conv) or session.status == 'stopped' or conv.status == ConversationStatus.CLOSED:
        raise HTTPException(409, 'The customer messaging window or chat status does not permit this send.')
    order = await order_for(db, conv, row.result['action_preview']['order_number'], lock=True)
    if row.result.get('executed_order_snapshot') != await snapshot(db, order):
        raise HTTPException(409, 'The order changed. Prepare a fresh customer update; saved receipts will not be repeated.')
    for step in steps:
        if step['status'] in {'pending', 'blocked', 'rejected'}:
            step['previous_status'] = step['status']
            step['status'] = 'pending'
    await begin_action(db, conv, session, row)
    row.result = {**row.result, 'notifications': steps, 'last_retry_by': str(actor.id),
        'last_retry_at': pilot.now().isoformat(), 'retry_count': row.result.get('retry_count', 0) + 1}
    row.status, row.leased_until = 'executing', pilot.now() + timedelta(seconds=120)
    await db.commit()
    return await notify(db, cid, actor, identifier)
