"""Private, reviewed correction of an order's customer/contact association.

Ordinary order tools keep their customer scope. Only this admin-approved operation
can move one same-brand order; it never merges customers or verifies funds.
"""
import hashlib
import json
from datetime import datetime, timezone
from sqlalchemy import select
from fastapi import HTTPException

from app.models import Customer
from app.models.order import Order
from app.models.customer_pilot import PilotTask as Task
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order_audit_log import OrderAuditAction
from app.services.customer_pilot_orders import REFERENCE


def contact(customer):
    return {'customer_id': str(customer.id), 'name': customer.name, 'phone': customer.phone}


async def order_for_link(db, conv, number, *, lock=False):
    query = select(Order).where(Order.order_number == number, Order.brand_id == conv.brand_id)
    if lock:
        query = query.with_for_update()
    order = await db.scalar(query.execution_options(populate_existing=True))
    if not order:
        raise HTTPException(409, 'No order with that reference was found in this brand. Check the order number.')
    return order


async def context(db, conv, instruction, history, references):
    # Exact references only; this is private staff context, never public lookup.
    texts = [instruction, *references, *(r.content for r in history)]
    numbers = list(dict.fromkeys(m.group().upper() for t in texts for m in REFERENCE.finditer(t or '')))[:3]
    result = []
    for number in numbers:
        order = await db.scalar(select(Order).where(Order.order_number == number, Order.brand_id == conv.brand_id))
        if order:
            customer = await db.get(Customer, order.customer_id)
            result.append({'order_number': number, 'current_contact': contact(customer),
                'belongs_to_current_customer': order.customer_id == conv.customer_id,
                'linked_to_current_chat': order.conversation_id == conv.id})
    target = await db.get(Customer, conv.customer_id)
    return {'destination': contact(target), 'orders': result,
        'approval': 'An admin reviews the old/new contact and confirms ownership once. No payment or customer message is part of linking.'}


async def prepare(db, conv, action):
    from app.services.customer_pilot_staff_actions import snapshot
    if not action.order_number:
        raise HTTPException(409, 'Which existing order should be linked to this WhatsApp customer?')
    if action.amount_paise is not None or action.order_terms is not None or action.payment_method is not None:
        raise HTTPException(409, 'Linking changes only the order contact. Prepare payment or commercial changes separately.')
    order = await order_for_link(db, conv, action.order_number)
    customer = await db.get(Customer, order.customer_id, populate_existing=True)
    target = await db.get(Customer, conv.customer_id, populate_existing=True)
    if not target or not target.phone:
        raise HTTPException(409, 'This conversation needs a WhatsApp phone number before linking an order.')
    before, after = contact(customer), contact(target)
    state = {'order': await snapshot(db, order), 'before': before, 'after': after,
        'conversation_before': str(order.conversation_id), 'conversation_after': str(conv.id)}
    return {'kind': 'link_order', 'order_number': order.order_number, 'order_id': str(order.id),
        'amount_inr': None, 'paid_before_inr': str(order.total_paid), 'paid_after_inr': str(order.total_paid),
        'balance_after_inr': str(order.balance_due), 'status_before': order.status.value, 'status_after': order.status.value,
        'method': None, 'send_details': False, 'customer_before': before, 'customer_after': after,
        'conversation_before': str(order.conversation_id) if order.conversation_id else None,
        'conversation_after': str(conv.id), 'already_linked': order.customer_id == conv.customer_id and order.conversation_id == conv.id,
        'snapshot': hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()}


async def execute(db, conv, session, row, actor, action):
    # Caller checks admin role, exact rendered review, same conversation and freshness.
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_staff_control import dispatch_pending, refresh_context
    from app.services.order_audit_service import order_audit_service
    if await dispatch_pending(db, session, excluding=row.id):
        raise HTTPException(409, 'Another customer action is still sending or needs delivery review. Finish it before changing the order contact.')
    await db.scalar(select(Customer).where(Customer.id == conv.customer_id).with_for_update())
    order = await order_for_link(db, conv, action.order_number, lock=True)
    previous_actions = list(await db.scalars(select(Entry).where(Entry.id != row.id,
        Entry.result['action_preview']['order_id'].astext == str(order.id),
        Entry.status.in_(['executing', 'sending', 'unknown', 'action_review_needed']))))
    if any(e.status in {'executing', 'sending', 'unknown'} or any(n.get('status') in {'sending', 'unknown'}
            for n in (e.result or {}).get('notifications', [])) for e in previous_actions):
        raise HTTPException(409, 'An earlier action for this order is still sending or has uncertain delivery. Resolve it before changing the order contact.')
    fresh = await prepare(db, conv, action)
    if fresh != row.result['action_preview']:
        raise HTTPException(409, 'The order or contact changed. Ask Mira for a fresh linking review.')
    before = {'customer_id': str(order.customer_id), 'conversation_id': str(order.conversation_id) if order.conversation_id else None,
        'contact': fresh['customer_before']}
    order.customer_id, order.conversation_id = conv.customer_id, conv.id
    if not fresh['already_linked']:
        await order_audit_service.log_action(db, order.id, OrderAuditAction.DETAILS_UPDATED, actor.id,
            'Mira: admin verified ownership and linked this order to the reviewed WhatsApp contact. Payments and delivery details preserved.',
            before, {'customer_id': str(conv.customer_id), 'conversation_id': str(conv.id), 'contact': fresh['customer_after'],
                'staff_entry_id': str(row.id), 'ownership_verified_by': str(actor.id)})
    tasks = list(await db.scalars(select(Task).where(Task.session_id == session.id,
        Task.title == 'Verify order ownership: ' + order.order_number, Task.status.in_(['open', 'in_progress'])).with_for_update()))
    for task in tasks:
        task.closed_at, task.closed_by = datetime.now(timezone.utc), 'staff'
        task.status, task.resolution_note = 'resolved', f'Admin verified ownership and linked order through Mira. Staff entry {row.id}; approved by {actor.id}.'
    row.status, row.leased_until, row.lease_token = 'completed', None, None
    row.result = {**row.result, 'order_linked': True, 'executed_by': str(actor.id), 'executed_at': pilot.now().isoformat(),
        'notifications': [], 'answer': f'Order {order.order_number} is linked to this WhatsApp customer. Existing payment and order details are unchanged.'}
    await db.flush()
    await refresh_context(db, conv, session)
    await db.commit()
    return {'status': 'completed'}
