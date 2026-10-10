"""Paid pickup intake and staff address verification, never outbound shipping."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.models import Brand, Channel, Conversation, Customer
from app.models.order import Order, OrderStatus, PaymentStatus, ServiceType
from app.models.order_pickup import OrderPickupTask


def address_digest(order):
    fields = [order.shipping_name, order.shipping_phone, order.shipping_address,
              order.shipping_city, order.shipping_state, order.shipping_pincode]
    if any(not str(v or '').strip() or str(v).strip().lower() in {'to be collected', 'unknown', 'pending'} for v in fields):
        return None
    if not re.fullmatch(r'[1-9][0-9]{5}', order.shipping_pincode or ''):
        return None
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def eligible(order):
    return (order.pickup_requested and order.service_type == ServiceType.FULL_SERVICE
        and order.market == 'IN' and order.currency == 'INR'
        and order.status not in {OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.DELIVERED}
        and order.payment_status in {PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID, PaymentStatus.COD}
        and not order.awaiting_payment_verification and not order.flagged_for_review and order.total_paid > 0
        and order.total_paid >= (order.advance_amount or 0))


async def sync_order(db, order):
    """Idempotent callback; caller owns the transaction. Recheck before acting."""
    if not getattr(order, 'pickup_requested', False):
        return None
    # Flush the order before locking its work item: keep Order -> Task lock order
    # for payment callbacks, address saves and the reconciliation worker.
    await db.flush()
    brand_slug = await db.scalar(select(Brand.slug).where(Brand.id == order.brand_id, Brand.is_active.is_(True)))
    from app.services.shiprocket_pickup_service import order_enabled, SUPPORTED_BRANDS
    if brand_slug not in SUPPORTED_BRANDS or brand_slug == 'metalexpress' and not order_enabled(order, brand_slug):
        return None
    task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == order.id).with_for_update())
    if task and task.status in {'completed', 'cancelled'}:
        return task
    if not eligible(order):
        if task and task.status != 'completed':
            task.status = 'cancelled' if order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED} or order.payment_status == PaymentStatus.REFUNDED else 'on_hold'
        return task
    digest = address_digest(order)
    status = 'verify_address' if digest else 'awaiting_address'
    if task is None:
        await db.execute(insert(OrderPickupTask).values(order_id=order.id, status=status,
            address_digest=digest).on_conflict_do_nothing(index_elements=['order_id']))
        task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == order.id).with_for_update())
    if task.status != 'completed' and (task.address_digest != digest or task.status in {'on_hold', 'cancelled'}):
        task.address_digest, task.status = digest, status
        task.resolution_note = None
        # A saved address changing after verification requires another call.
        # Never automatically retry a send whose provider outcome was uncertain.
        if task.notice_state != 'unknown':
            task.notice_state, task.notice_provider_id = None, None
    # Feature-gated prospective enrolment; never books or sends an OTP here.
    from app.services.shiprocket_pickup_service import ensure_order_intent
    await ensure_order_intent(db, order)
    return task


async def notify(db, order, task):
    """One durable service-window notice to the stored buyer, respecting takeover.

    Outside the window the existing paid-order utility template carries the secure
    details form. Keep this task visible for staff; never send free text out of window.
    """
    from app.models.customer_pilot import PilotSession
    from app.integrations.whatsapp_client import whatsapp_client_for
    from app.services.whatsapp_service import WhatsAppService
    from app.services.customer_pilot_payments import details_link
    from app.utils.phone import to_wa_send_number
    from app.models.conversation import ConversationChannel
    if await db.scalar(select(Brand.slug).where(Brand.id == order.brand_id)) != 'carboncraft':
        return  # Other brands use their own automated form/label identity.
    if task.notice_state or task.status not in {'awaiting_address', 'verify_address'} or not eligible(order):
        return
    from app.models.shiprocket_pickup import ShiprocketPickupIntent
    if await db.scalar(select(ShiprocketPickupIntent.id).where(ShiprocketPickupIntent.order_id == order.id)):
        # The existing secure order form contains the self-service pickup phase.
        # Do not tell an automatically enrolled customer to wait for a staff call.
        return
    conv = await db.scalar(select(Conversation).join(Channel, Channel.id == Conversation.channel_id).where(
        Conversation.customer_id == order.customer_id, Conversation.brand_id == order.brand_id,
        Channel.brand_id == order.brand_id, Channel.is_active.is_(True),
        Conversation.channel == ConversationChannel.WHATSAPP,
        Conversation.last_customer_message_at > datetime.now(timezone.utc) - timedelta(hours=23, minutes=50)
    ).order_by(Conversation.last_customer_message_at.desc()).limit(1))
    if not conv:
        return
    if conv.assigned_to_id:
        return
    from app.models.qualification import QualificationSession
    legacy = await db.scalar(select(QualificationSession).where(QualificationSession.conversation_id == conv.id))
    if legacy and legacy.status == 'stopped':
        return
    session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == conv.id))
    if session and (session.owner == 'human' or session.status != 'active'):
        return
    customer, channel = await db.get(Customer, order.customer_id), await db.get(Channel, conv.channel_id)
    if not customer.phone:
        return
    body = (f'📦 Pickup for order *{order.order_number}*\n\n'
        + ('We have your address. Our team will call you to verify it before arranging collection.'
           if task.status == 'verify_address' else
           'Please add your address through your secure order form:\n' + details_link(order)
           + '\n\nOur team will call to verify it before arranging collection.'))
    task.notice_state = 'unknown'  # Ambiguous results require review, never blind retry.
    await db.commit()
    try:
        result = await whatsapp_client_for(channel).send_text_message(to_wa_send_number(customer.phone), body)
        provider_id = ((result or {}).get('messages') or [{}])[0].get('id')
        if not provider_id:
            return
        task.notice_state, task.notice_provider_id = 'sent', provider_id
        await WhatsAppService().log_outbound_message(db, customer_id=order.customer_id,
            brand_id=order.brand_id, content=body, whatsapp_message_id=provider_id, commit=False)
        await db.commit()
    except Exception:
        await db.rollback()
        # The durable unknown state is intentionally retained for staff review.


async def reconcile():
    from app.core.database import async_session_maker
    async with async_session_maker() as db:
        ids = list(await db.scalars(select(Order.id).join(Brand, Brand.id == Order.brand_id).where(
            Order.pickup_requested.is_(True), Brand.slug.in_(['carboncraft', 'metalexpress'])).order_by(Order.created_at.desc()).limit(500)))
        for oid in ids:
            order = await db.scalar(select(Order).where(Order.id == oid).with_for_update())
            task = await sync_order(db, order)
            await db.commit()
            if task:
                # Serialize independent scheduler/callback workers before sending.
                task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.id == task.id).with_for_update().execution_options(populate_existing=True))
                await notify(db, order, task)
                await db.commit()
