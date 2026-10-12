"""Server-owned operations contract. Proposals never execute during inference."""
from decimal import Decimal
import hashlib
import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.models import Agent, AgentRole, Brand
from app.models.customer_pilot import PilotSession
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order import (Order, OrderStatus, CardType, ServiceType, PaymentStatus,
    OrderSource, OrderCreatedByType)
from app.models.order_item import OrderItem
from app.models.payment import Payment, TransactionStatus


CAPABILITIES = {
    'link_order': 'Link one existing same-brand order to this WhatsApp customer after admin ownership review. Preserves payments, addresses and all other orders; sends no message.',
    'send_advance_request': 'Send advance: QR image then separate text. With staff_payment_context.existing_order_advance.allowed, set its order_number, all amount/order_terms/payment_decision fields null; saved order total and advance are authoritative, including custom or website terms. Do not substitute create_order/update_order_terms for a request to send payment. Otherwise use bound quote consent. Provider alternatives require explicit request.',
    'record_qr_advance': 'Record an admin-verified first QR advance on an existing order, confirm it and send its details form.',
    'send_order_details': 'Send the secure card and address form for a verified order.',
    'add_pickup': 'Add one ₹400 pickup to an existing full-service order and notify the customer.',
    'create_order': 'Create an unpaid order from staff-approved terms without requesting or recording payment.',
    'create_paid_order': 'Create or reuse a matching unpaid order, record the admin-verified QR advance, confirm and send the details form.',
    'update_order_terms': 'Update reviewed design, card type, service and total before production, preserving receipts. Does not send a message.',
}
ORDER_OPERATIONS = {'create_order', 'create_paid_order', 'update_order_terms'}
RECEIPT_OPERATIONS = {'record_qr_advance', 'create_paid_order'}
EDITABLE = {OrderStatus.PENDING, OrderStatus.ADVANCE_RECEIVED, OrderStatus.CONFIRMED}


class OrderTerms(BaseModel):
    model_config = ConfigDict(extra='forbid')
    card_type: CardType
    service_type: ServiceType
    design: str = Field(min_length=2, max_length=200)
    total_paise: int = Field(ge=1, le=10000000)
    advance_paise: int = Field(ge=1, le=10000000)
    pickup_requested: bool
    source_entry_ids: list[UUID] = Field(min_length=1, max_length=4)


class OperationIssue(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['needs_information', 'capability_missing']
    summary: str = Field(min_length=5, max_length=600)


async def evidence(db, conv, terms):
    rows = list(await db.scalars(select(Entry).join(PilotSession, Entry.session_id == PilotSession.id)
        .join(Agent, Entry.actor_id == Agent.id).where(Entry.id.in_(terms.source_entry_ids),
            PilotSession.conversation_id == conv.id, Entry.status != 'revoked',
            Entry.kind.in_(['draft', 'guidance']), Agent.role.in_([AgentRole.ADMIN, AgentRole.AGENT]))))
    if len(rows) != len(set(terms.source_entry_ids)):
        raise HTTPException(409, 'Use the staff instructions or sent approval from this chat for these terms.')
    return [{'entry_id': str(r.id), 'instruction': r.content,
        'approved_text': (r.result or {}).get('approved_text', '') if r.sent_message_id else ''}
        for r in sorted(rows, key=lambda r: str(r.id))]


def values(order):
    return {'design': order.card_design, 'card_type': order.card_type.value,
        'service_type': order.service_type.value, 'total_inr': str(order.amount),
        'advance_inr': str(order.advance_amount), 'pickup_requested': bool(order.pickup_requested)}


async def prepare(db, conv, action):
    from app.services.customer_pilot_staff_actions import order_for, snapshot
    terms = action.order_terms
    if terms is None:
        raise HTTPException(409, 'Specify the agreed card, design, service, total and advance for this order.')
    sources = await evidence(db, conv, terms)
    if terms.advance_paise > terms.total_paise:
        raise HTTPException(409, 'The agreed advance exceeds the total. Clarify the order amounts.')
    if terms.card_type == CardType.NFC and terms.service_type != ServiceType.FULL_SERVICE:
        raise HTTPException(409, 'TapNpay requires full service. Confirm the intended card and service.')
    if terms.pickup_requested and terms.service_type != ServiceType.FULL_SERVICE:
        raise HTTPException(409, 'Pickup requires full service.')
    brand = await db.get(Brand, conv.brand_id)
    if not brand or brand.slug != 'carboncraft':
        raise HTTPException(409, 'This order workflow currently supports CarbonCraft India.')
    total, advance = Decimal(terms.total_paise) / 100, Decimal(terms.advance_paise) / 100
    order = await order_for(db, conv, action.order_number) if action.order_number else None
    if action.kind == 'update_order_terms' and not order:
        raise HTTPException(409, 'Choose the existing order to update.')
    candidates = list(await db.scalars(select(Order).where(Order.customer_id == conv.customer_id,
        Order.brand_id == conv.brand_id, Order.status.notin_([OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.DELIVERED]))
        .order_by(Order.id)))
    if not order and candidates:
        raise HTTPException(409, 'An active order already exists: ' + ', '.join(o.order_number or str(o.id) for o in candidates[:3])
            + '. Select it so Mira can reuse or update it instead of creating a duplicate.')
    paid = (order.advance_paid or Decimal(0)) + (order.balance_paid or Decimal(0)) if order else Decimal(0)
    after = {'design': terms.design.strip(), 'card_type': terms.card_type.value, 'service_type': terms.service_type.value,
        'total_inr': str(total), 'advance_inr': str(advance), 'pickup_requested': terms.pickup_requested}
    if order:
        if order.status not in EDITABLE or order.tracking_number or order.shipped_at or order.flagged_for_review or order.awaiting_payment_verification:
            raise HTTPException(409, 'This order needs fulfilment or payment review before changing its terms.')
        if order.currency != 'INR' or order.market != 'IN' or order.shipping_country != 'IN':
            raise HTTPException(409, 'Use the international order workflow for this order.')
        if total < paid:
            raise HTTPException(409, 'The new total is below received payments. Reconcile the difference first.')
        if action.kind != 'update_order_terms':
            same = (order.amount == total and order.advance_amount == advance and order.card_type == terms.card_type
                and order.service_type == terms.service_type and (order.card_design or '').strip() == terms.design.strip()
                and bool(order.pickup_requested) == terms.pickup_requested)
            if not same:
                raise HTTPException(409, 'The existing order has different terms. Prepare an order update first.')
        else:
            if bool(order.pickup_requested) != terms.pickup_requested:
                raise HTTPException(409, 'Use the pickup action to change pickup entitlement and its fee.')
            if await db.scalar(select(OrderItem.id).where(OrderItem.order_id == order.id).limit(1)):
                raise HTTPException(409, 'This order has item-level prices. Review those items before changing its total.')
            payments = list(await db.scalars(select(Payment).where(Payment.order_id == order.id)))
            if any(p.status == TransactionStatus.REFUNDED or (p.status == TransactionStatus.PENDING
                    and not (p.gateway_response or {}).get('manual_receipt_recorded')) for p in payments):
                raise HTTPException(409, 'Reconcile the outstanding payment request before changing the order terms.')
    amount = Decimal(action.amount_paise) / 100 if action.amount_paise is not None else None
    if action.kind == 'create_paid_order':
        if amount is None or amount > total:
            raise HTTPException(409, 'Specify the exact amount received, no greater than the order total.')
        if paid or (order and await db.scalar(select(Payment.id).where(Payment.order_id == order.id,
                Payment.status.in_([TransactionStatus.SUCCESS, TransactionStatus.REFUNDED])).limit(1))):
            raise HTTPException(409, 'This order already has a payment. Do not record the same receipt again.')
    elif amount is not None:
        raise HTTPException(409, 'Use the receipt action to record money; this operation only changes order terms.')
    state = {'orders': [(str(o.id), await snapshot(db, o), values(o)) for o in candidates],
        'selected': await snapshot(db, order) if order else None, 'sources': sources}
    return {'kind': action.kind, 'order_number': order.order_number if order else None,
        'order_id': str(order.id) if order else None, 'new_order': order is None,
        'amount_inr': str(amount) if amount is not None else None, 'paid_before_inr': str(paid),
        'paid_after_inr': str(paid + (amount or 0)), 'balance_after_inr': str(total-paid-(amount or 0)),
        'status_before': order.status.value if order else 'not_created',
        'status_after': 'confirmed' if amount else order.status.value if order else 'pending',
        'method': 'UPI via QR' if amount else None, 'send_details': bool(amount) and not bool(order and order.card_details_submitted_at),
        'order_before': values(order) if order else None, 'order_after': after, 'evidence': sources,
        'receipt_difference_inr': str((amount - advance) if amount is not None else 0),
        'snapshot': hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()}


async def apply(db, conv, row, actor, action, review):
    """Caller holds conversation lock. Never commit or notify inside a handler."""
    from app.services.customer_pilot_staff_actions import order_for
    from app.services.order_service import OrderService
    from app.services.order_audit_service import order_audit_service
    from app.models.order_audit_log import OrderAuditAction
    t = action.order_terms
    order = await order_for(db, conv, action.order_number, lock=True) if action.order_number else None
    if order is None:
        brand = await db.get(Brand, conv.brand_id)
        order = Order(id=uuid4(), order_number=await OrderService(db).generate_order_number(brand.order_prefix),
            customer_id=conv.customer_id, brand_id=conv.brand_id, conversation_id=conv.id,
            source=OrderSource.WHATSAPP, created_by_type=OrderCreatedByType.AGENT, created_by_agent_id=actor.id,
            card_type=t.card_type, card_design=t.design.strip(), service_type=t.service_type,
            amount=Decimal(t.total_paise)/100, subtotal=Decimal(t.total_paise)/100, discount=0,
            original_price=Decimal(t.total_paise)/100, advance_amount=Decimal(t.advance_paise)/100,
            advance_paid=0, balance_paid=0, status=OrderStatus.PENDING, payment_status=PaymentStatus.PENDING,
            currency='INR', market='IN', shipping_country='IN', pickup_requested=t.pickup_requested,
            internal_notes=f'Staff-approved order through Mira. Entry {row.id}. Exact design and secure details required before production.')
        db.add(order)
        await db.flush()
        await order_audit_service.log_order_created(db, order.id, actor.id,
            {**values(order), 'staff_entry_id': str(row.id), 'source_entry_ids': list(map(str, t.source_entry_ids))})
    elif action.kind == 'update_order_terms':
        before = values(order)
        order.card_type, order.card_design, order.service_type = t.card_type, t.design.strip(), t.service_type
        order.amount, order.subtotal, order.discount = Decimal(t.total_paise)/100, Decimal(t.total_paise)/100, Decimal(0)
        order.advance_amount = Decimal(t.advance_paise)/100
        paid = (order.advance_paid or 0) + (order.balance_paid or 0)
        order.payment_status = PaymentStatus.FULLY_PAID if paid == order.amount else PaymentStatus.ADVANCE_PAID if paid else PaymentStatus.PENDING
        await order_audit_service.log_action(db, order.id, OrderAuditAction.DETAILS_UPDATED, actor.id,
            'Staff-approved order terms updated through Mira; existing receipts preserved.', before,
            {**values(order), 'staff_entry_id': str(row.id), 'source_entry_ids': list(map(str, t.source_entry_ids))})
    return order
