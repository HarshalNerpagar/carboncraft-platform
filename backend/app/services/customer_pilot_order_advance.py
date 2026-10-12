"""Reviewed QR requests for an existing order's saved commercial terms.

The order is the price authority. No model amount override and no synthetic
catalogue quote or customer-consent record is manufactured.
"""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
import hashlib
import json
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from app.models import Customer
from app.models.order import Order, OrderStatus, PaymentStatus, CardType, ServiceType
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.services import customer_pilot as pilot
from app.services.customer_pilot_policy import QuoteSpec, compute_quote
from app.utils.phone import to_wa_send_number


def reject(message):
    raise HTTPException(409, message)


def terms(order):
    keys=('id','customer_id','brand_id','conversation_id','amount','advance_amount','subtotal','discount',
          'card_type','service_type','card_design','pickup_requested','currency','market','shipping_country','card_quantity')
    return hashlib.sha256(json.dumps({k:str(getattr(order,k,None)) for k in keys},sort_keys=True).encode()).hexdigest()


async def order_for(db, conv, number=None, *, lock=True):
    query=select(Order).where(Order.customer_id==conv.customer_id,Order.brand_id==conv.brand_id,
        Order.conversation_id==conv.id,Order.status.not_in([OrderStatus.CANCELLED,OrderStatus.REFUNDED,OrderStatus.DELIVERED]))
    if number: query=query.where(Order.order_number==number)
    if lock: query=query.with_for_update()
    rows=list(await db.scalars(query.execution_options(populate_existing=True).limit(2)))
    if len(rows)!=1: reject('Choose the one existing order for this customer before preparing its advance.')
    order=rows[0]
    if (order.status!=OrderStatus.PENDING or order.payment_status!=PaymentStatus.PENDING or order.total_paid
        or order.awaiting_payment_verification or order.flagged_for_review
        or order.currency!='INR' or order.market!='IN' or order.shipping_country!='IN'
        or not order.advance_amount or not 0<order.advance_amount<=order.amount):
        reject('This order is paid, under receipt review, or has no valid unpaid advance. No new QR was created.')
    pending=list(await db.scalars(select(Payment).where(Payment.order_id==order.id,
        Payment.status.in_([TransactionStatus.PENDING,TransactionStatus.SUCCESS]))))
    if pending: reject('This order already has a payment request or receipt. Review its recorded delivery instead of creating another.')
    return order


async def context(db,conv):
    try: order=await order_for(db,conv,lock=False)
    except HTTPException: return None
    return {'allowed':True,'order_number':order.order_number,'order_id':str(order.id),
        'total_inr':str(order.amount),'advance_inr':str(order.advance_amount),
        'remaining_after_advance_inr':str(order.amount-order.advance_amount),
        'design':order.card_design,'source':'saved_order_terms','review_required':True}


async def preview(db,conv,session,cfg,action):
    if action.amount_paise is not None or action.order_terms is not None:
        reject('Use this order’s stored advance and total; do not override them in a payment request.')
    if action.payment_method not in {None,'direct_upi_qr'}:
        reject('This saved-order action prepares the QR. Review a provider alternative separately.')
    if not cfg.get('real_payments') or not cfg.get('direct_qr',{}).get('ready'):
        reject('The receiving QR connection needs a setup check.')
    await db.scalar(select(Customer).where(Customer.id==conv.customer_id).with_for_update())
    order=await order_for(db,conv,action.order_number)
    from app.services.customer_pilot_direct_qr import profile_for
    profile=await profile_for(db,conv)
    customer=await db.get(Customer,conv.customer_id)
    if not customer or not customer.phone: reject('The customer phone is unavailable.')
    deadline=conv.last_customer_message_at+timedelta(hours=23) if conv.last_customer_message_at else pilot.now()
    if deadline<=pilot.now(): reject('The WhatsApp reply window is closed.')
    return {'kind':'send_advance_request','order_number':order.order_number,'order_id':str(order.id),
        'amount_inr':str(order.advance_amount),'total_inr':str(order.amount),
        'balance_after_inr':str(order.amount-order.advance_amount),'paid_before_inr':'0','paid_after_inr':'0',
        'status_before':'pending','status_after':'pending','method':'UPI QR','mechanism':'direct_upi_qr',
        'source':'saved_order_terms','snapshot':terms(order),'receiving_profile':profile,
        'channel_id':str(conv.channel_id),'recipient':to_wa_send_number(customer.phone),
        'authorization_expires_at':deadline.isoformat(),'send_details':False}


async def reserve(db,conv,session,cfg,row):
    await db.scalar(select(Customer).where(Customer.id==conv.customer_id).with_for_update())
    order=await order_for(db,conv,row.result['action_preview']['order_number'])
    if terms(order)!=row.result['action_preview']['snapshot']: reject('The approved order terms changed. Prepare a fresh payment review.')
    spec=QuoteSpec(tier='tapnpay' if order.card_type==CardType.NFC else 'classic',
        service='self' if order.service_type==ServiceType.DIY else 'full',custom=order.card_type==CardType.CUSTOM,
        pickup=bool(order.pickup_requested),discount=0,payment_plan='advance')
    # QR preparation needs a price description; amounts come only from the order,
    # never from the standard tariff. The metadata is explicitly order-bound.
    base=compute_quote(spec)
    quote=replace(base,total_paise=int(order.amount*100),pay_now_paise=int(order.advance_amount*100),
        balance_paise=int((order.amount-order.advance_amount)*100))
    payment=Payment(id=uuid4(),order_id=order.id,brand_id=conv.brand_id,amount=order.advance_amount,
        currency='INR',payment_type=PaymentType.ADVANCE,status=TransactionStatus.PENDING,
        bank_reference='CCA'+uuid4().hex,notes='Reviewed advance from existing saved order terms',
        gateway_response={'mechanism':'direct_upi_qr','dispatch_state':'prepared',
            'pilot':{'session_id':str(session.id),'conversation_id':str(conv.id),'customer_id':str(conv.customer_id),
                'channel_id':str(conv.channel_id),'production_order':True,'fulfilment_hold':False},
            'order_advance':{'entry_id':str(row.id),'terms_snapshot':terms(order)},
            'quote':{'spec':quote.spec.model_dump(),'total_paise':quote.total_paise,
                'pay_now_paise':quote.pay_now_paise,'balance_paise':quote.balance_paise,
                'source':'saved_order_terms'}})
    db.add(payment);await db.flush()
    from app.services.customer_pilot_direct_qr import prepare
    payload,notice=await prepare(db,cfg,conv,session,row,payment,quote)
    if not payload: reject(notice)
    return payload


async def dispatch_blocker(db,conv,session,payment,order):
    from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
    meta=payment.gateway_response['order_advance']
    try: row=await db.get(Entry,UUID(meta['entry_id']),populate_existing=True)
    except (KeyError,ValueError,TypeError): return 'order_advance_binding_invalid'
    if (not row or row.session_id!=session.id or row.status!='executing'
        or row.result.get('payment_id')!=str(payment.id)
        or row.result.get('action_preview',{}).get('source')!='saved_order_terms'
        or terms(order)!=meta.get('terms_snapshot')
        or payment.amount!=order.advance_amount): return 'order_advance_terms_changed'
    return None
