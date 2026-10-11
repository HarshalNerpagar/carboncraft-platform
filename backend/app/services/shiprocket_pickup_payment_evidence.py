"""Narrow verified receipt guard for the legacy MetalExpress checkout.

No provider mutations or price changes. CarbonCraft keeps its existing verified
checkout contract; another brand's receipt can never establish this order's funds.
"""
from decimal import Decimal, InvalidOperation
from sqlalchemy import select
from app.models.payment import Payment, PaymentType, TransactionStatus


async def verified_pickup_payment(db, order, brand_slug):
    if brand_slug == 'carboncraft':
        return True
    if brand_slug != 'metalexpress':
        return False
    receipts, conflicting = {}, set()
    manual_paid = Decimal('0')
    rows = await db.scalars(select(Payment).where(Payment.order_id == order.id,
        Payment.brand_id == order.brand_id, Payment.currency == 'INR',
        Payment.status == TransactionStatus.SUCCESS, Payment.verified_at.is_not(None),
        Payment.payment_type.in_([PaymentType.ADVANCE, PaymentType.FULL, PaymentType.BALANCE])))
    for payment in rows:
        provider = payment.gateway_response
        # Explicit bank verification in the order dashboard is trusted receipt
        # evidence too; an image classification or unverified claim is not.
        from app.models.payment import PaymentMethod
        if (isinstance(provider,dict) and provider.get('verification_source') == 'supervisor_bank_receipt'
            and payment.method in {PaymentMethod.UPI,PaymentMethod.BANK_TRANSFER}
            and payment.verified_amount == payment.amount and payment.amount > 0):
            state = provider.get('post_payment_followup') or {}
            if (state.get('actor_id') == provider.get('verified_by')
                and state.get('customer_id') == str(order.customer_id)
                and state.get('brand_id') == str(order.brand_id)):
                if state.get('approved_by_admin') is True:
                    manual_paid += payment.amount
                    continue
        if not payment.razorpay_payment_id or not isinstance(provider, dict):
            continue  # Other payment mechanisms need their own verified contract.
        if (provider.get('status') != 'captured' or provider.get('captured') is not True
            or provider.get('id') != payment.razorpay_payment_id
            or not order.razorpay_order_id or provider.get('order_id') != order.razorpay_order_id
            or payment.razorpay_order_id != order.razorpay_order_id
            or provider.get('currency') != 'INR'):
            continue
        try:
            minor = Decimal(str(provider.get('amount')))
            refunded = Decimal(str(provider.get('amount_refunded', 0)))
            if (not minor.is_finite() or not refunded.is_finite()
                or minor != payment.amount * 100 or minor <= 0 or not 0 <= refunded <= minor):
                continue
            identity = payment.razorpay_payment_id
            if identity in receipts:
                prior_minor, prior_refund = receipts[identity]
                if prior_minor != minor:
                    conflicting.add(identity)
                else:
                    receipts[identity] = (minor, max(prior_refund, refunded))
            else:
                receipts[identity] = (minor, refunded)
        except (InvalidOperation, TypeError, ValueError):
            continue
    paid = manual_paid + sum(((minor - refunded) / 100 for identity, (minor, refunded) in receipts.items()
                if identity not in conflicting), Decimal('0'))
    return paid > 0 and paid >= (order.advance_amount or 0)
