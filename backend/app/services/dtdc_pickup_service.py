"""Explicit operator trial only. Address swap is not verified reverse collection.

One durable attempt per order; commit submitting before carrier I/O. Retrying the
command reconciles, never books again. No automatic messages or order delivery edits.
"""
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from fastapi import HTTPException
from app.core.config import settings
from app.models.order import Order
from app.models.order_pickup import OrderPickupTask
from app.models.dtdc import DtdcAwb
from app.models.dtdc_pickup import DtdcPickupAttempt
from app.schemas.dtdc import DeliveryAddress, OutboundParcel
from app.services.dtdc_service import ensure_enabled, origin
from app.services.order_pickup_workflow import eligible
from app.integrations.dtdc_client import dtdc_client, DtdcError
from app.integrations.dtdc_references import same_carrier_reference


def customer_origin(order):
    a = DeliveryAddress(name=order.shipping_name or '', phone=order.shipping_phone or '',
        address=order.shipping_address or '', landmark=order.shipping_landmark or '',
        pincode=order.shipping_pincode or '', city=order.shipping_city or '', state=order.shipping_state or '')
    return dict(name=a.name, phone=a.phone, address_line_1=a.address, address_line_2=a.landmark,
        pincode=a.pincode, city=a.city, state=a.state, country='India')


def make_payload(order, awb, attempt_id, parcel, origin_hub):
    if parcel.cod_amount:
        raise HTTPException(422, 'Inbound trials cannot collect COD or the finished-card balance')
    customer = customer_origin(order)
    customer['address_hub_code'] = origin_hub
    return dict(consignment_type='Forward', hub_code=origin_hub,
        load_type='NON-DOCUMENT', description='Plastic card for workshop service',
        customer_code=settings.dtdc_customer_code, reference_number=awb, service_type_id='B2C PRIORITY',
        dimension_unit='cm', length=str(parcel.length_cm), width=str(parcel.width_cm), height=str(parcel.height_cm),
        weight_unit='kg', weight=str(parcel.weight_kg), declared_value=str(parcel.declared_value),
        num_pieces=1, customer_reference_number='CC-IN-' + str(attempt_id),
        origin_details=customer, destination_details=origin())


async def prepare(db, order_number, parcel, approval_note):
    ensure_enabled()
    if len(approval_note.strip()) < 10:
        raise HTTPException(422, 'Record the explicit operator/founder authorization for this trial')
    order = await db.scalar(select(Order).where(Order.order_number == order_number)
        .options(selectinload(Order.brand)).with_for_update())
    if not order or not order.brand or order.brand.slug != settings.dtdc_brand_slug or not eligible(order):
        raise HTTPException(409, 'Order is not eligible for paid inbound pickup')
    previous = await db.scalar(select(DtdcPickupAttempt).where(DtdcPickupAttempt.order_id == order.id))
    if previous:
        return previous
    task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == order.id).with_for_update())
    if not task or task.status not in ('verify_address', 'ready_for_booking'):
        raise HTTPException(409, 'Existing pickup may already be booked or requires review')
    attempt_id = uuid4()
    # Validate before touching inventory. Shared Remora/CarbonCraft pool, same row locks.
    customer = customer_origin(order)
    origin_hub = await dtdc_client.pickup_origin_hub(customer['pincode'], origin()['pincode'])
    payload = make_payload(order, '', attempt_id, parcel, origin_hub)
    awb = await db.scalar(select(DtdcAwb).where(DtdcAwb.state == 'available',
        DtdcAwb.customer_code == settings.dtdc_customer_code,
        DtdcAwb.service_code == 'B2C PRIORITY', DtdcAwb.awb.like('7X%'))
        .order_by(DtdcAwb.awb).with_for_update(skip_locked=True).limit(1))
    if not awb:
        raise HTTPException(409, 'No available DTDC air docket')
    payload['reference_number'] = awb.awb
    awb.state = 'pickup_reserved'
    attempt = DtdcPickupAttempt(id=attempt_id, order_id=order.id, awb=awb.awb,
        state='prepared', approval_note=approval_note.strip(), payload=payload)
    db.add(attempt)
    # Hold the existing manual queue against a second carrier booking. Do not claim collection.
    task.status = 'dtdc_trial'
    task.resolution_note = f'DTDC inbound trial {awb.awb}: prepared; physical collection unconfirmed.'
    await db.commit()
    return attempt


async def submit(db, attempt_id):
    ensure_enabled()
    found = await db.get(DtdcPickupAttempt, attempt_id)
    if not found:
        raise HTTPException(404, 'Inbound trial not found')
    order = await db.scalar(select(Order).where(Order.id == found.order_id).with_for_update())
    attempt = await db.scalar(select(DtdcPickupAttempt).where(DtdcPickupAttempt.id == attempt_id)
        .with_for_update().execution_options(populate_existing=True))
    if attempt.state != 'prepared':
        return attempt  # never replay mutations, including after process interruption
    if not eligible(order) or customer_origin(order) != {k:v for k,v in attempt.payload['origin_details'].items() if k != 'address_hub_code'}:
        raise HTTPException(409, 'Order or pickup address changed; review the reserved trial')
    task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == order.id).with_for_update())
    if not task or task.status != 'dtdc_trial':
        raise HTTPException(409, 'Pickup task changed; review before submitting')
    attempt.state = 'submitting'
    await db.commit()
    try:
        attempt.response = await dtdc_client.book_pickup(attempt.payload)
        attempt.state = 'accepted'
        (await db.get(DtdcAwb, attempt.awb)).state = 'pickup_used'
        attempt.error = None
    except DtdcError as e:
        attempt.state = 'uncertain' if e.uncertain else 'rejected'
        attempt.error = str(e)
        # Even rejected trials stay reserved until carrier/manual review.
    task.resolution_note = (f'DTDC inbound trial {attempt.awb}: {attempt.state}; physical collection unconfirmed.'
        + (f' Carrier response: {attempt.error}' if attempt.error else ''))
    await db.commit()
    return attempt


async def refresh(db, attempt_id):
    attempt = await db.get(DtdcPickupAttempt, attempt_id)
    if not attempt:
        raise HTTPException(404, 'Inbound trial not found')
    if attempt.state in ('prepared', 'rejected'):
        return attempt
    try:
        tracking = await dtdc_client.track(attempt.awb)
        if (not same_carrier_reference(tracking.get('reference_number'), attempt.awb)
                or not same_carrier_reference(tracking.get('customer_reference_number'),
                                              attempt.payload['customer_reference_number'])):
            raise DtdcError('Tracking does not match the inbound trial reference; manual review required', uncertain=True)
        attempt.tracking = tracking
        attempt.state = 'accepted'
        (await db.get(DtdcAwb, attempt.awb)).state = 'pickup_used'
        await db.commit()
        attempt.label_pdf = await dtdc_client.label(attempt.awb)
        attempt.error = None
    except DtdcError as e:
        attempt.error = str(e)
    # Tracking is evidence only: never set the outbound order shipped/delivered.
    task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == attempt.order_id))
    if task and task.status == 'dtdc_trial':
        native = (attempt.tracking or {}).get('status', 'awaiting sync')
        task.resolution_note = (f'DTDC inbound {attempt.awb}: {attempt.state}; carrier status: {native}. '
            + (f'{attempt.error}. ' if attempt.error else '')
            + 'Review physical collection and workshop receipt separately from finished-card delivery.')
    await db.commit()
    return attempt
