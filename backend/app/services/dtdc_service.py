"""One outward intent per order. Persisted due times are the recoverable job queue.

A cron worker claims rows with SKIP LOCKED. Submission is marked before I/O;
expired submission leases reconcile rather than automatically resubmit.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload, undefer
from app.core.config import settings
from app.models.dtdc import DtdcAwb, DtdcIntent
from app.models.order import Order, OrderStatus
from app.models.shipment import Shipment, ShipmentStatus
from app.integrations.dtdc_client import dtdc_client, DtdcError
from app.integrations.dtdc_references import same_carrier_reference
from app.schemas.dtdc import DeliveryAddress, OutboundParcel


def now():
    return datetime.now(timezone.utc)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def ensure_enabled():
    if not settings.dtdc_enabled or not settings.dtdc_api_key:
        raise HTTPException(503, 'DTDC booking is not enabled')


def validate_order(order):
    if order.status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED, OrderStatus.REFUNDED):
        raise HTTPException(409, 'This order is not eligible for a new shipment')
    if not order.brand or order.brand.slug != settings.dtdc_brand_slug or getattr(order, 'shipping_country', 'IN') != 'IN':
        raise HTTPException(409, 'DTDC outward shipping is enabled for domestic CarbonCraft orders only')


def validate_collection(order, cod_amount):
    if order.is_cod and order.balance_due > 0 and Decimal(cod_amount) <= 0:
        raise HTTPException(409, 'This order requires COD collection. Use Shiprocket until DTDC COD is enabled.')


def origin():
    return dict(name=settings.dtdc_origin_name, phone=settings.dtdc_origin_phone,
        address_line_1=settings.dtdc_origin_address, address_line_2=settings.dtdc_origin_address_2,
        pincode=settings.dtdc_origin_pincode, city=settings.dtdc_origin_city,
        state=settings.dtdc_origin_state, country='India')


class DtdcService:
    def __init__(self, db):
        self.db = db

    async def order(self, order_id):
        order = (await self.db.execute(select(Order).where(Order.id == order_id)
            .options(selectinload(Order.brand), selectinload(Order.customer))
            .with_for_update())).scalar_one_or_none()
        if not order:
            raise HTTPException(404, 'Order not found')
        return order

    async def prepare(self, order_id, parcel: OutboundParcel, agent_id):
        ensure_enabled()
        order = await self.order(order_id)
        validate_order(order)
        validate_collection(order, parcel.cod_amount)
        if parcel.cod_amount and not settings.dtdc_cod_enabled:
            raise HTTPException(409, 'DTDC COD has not been enabled; use Shiprocket for COD')
        if parcel.cod_amount > parcel.declared_value:
            raise HTTPException(422, 'COD cannot exceed declared value')
        intent = (await self.db.execute(select(DtdcIntent).where(DtdcIntent.order_id == order_id)
            .with_for_update())).scalar_one_or_none()
        if intent and intent.state not in ('awaiting_address', 'revoked'):
            raise HTTPException(409, 'This order already has a DTDC booking operation')
        if order.shipment_id and (not intent or intent.shipment_id != order.shipment_id):
            raise HTTPException(409, 'This order already has a shipment')
        cfg = parcel.model_dump(mode='json')
        cfg.update(origin=origin(), customer_code=settings.dtdc_customer_code, service_code='B2C PRIORITY')
        token = secrets.token_urlsafe(32)
        if not intent:
            intent = DtdcIntent(order_id=order_id, created_by=agent_id, config=cfg)
            self.db.add(intent)
        if not order.shipment_id:
            shipment = Shipment(shipment_number='DT-' + uuid4().hex[:20], provider='dtdc',
                brand_id=order.brand_id, payment_method='COD' if parcel.cod_amount else 'Prepaid',
                created_by_agent_id=agent_id, status=ShipmentStatus.DRAFT, courier_name='DTDC B2C Priority')
            self.db.add(shipment)
            await self.db.flush()
            intent.shipment_id = shipment.id
            order.shipment_id = shipment.id
        intent.config = cfg
        intent.token_hash = digest(token)
        intent.expires_at = now() + timedelta(days=7)
        intent.state = 'awaiting_address'
        intent.error = None
        await self.db.commit()
        return intent, settings.dtdc_public_url.rstrip('/') + '/delivery/address/' + token

    async def by_token(self, token, lock=False):
        if len(token) != 43:
            raise HTTPException(404, 'Address link not found')
        q = select(DtdcIntent).where(DtdcIntent.token_hash == digest(token))
        if lock:
            q = q.with_for_update()
        intent = (await self.db.execute(q)).scalar_one_or_none()
        if not intent or intent.state == 'revoked':
            raise HTTPException(404, 'Address link not found')
        if not intent.expires_at or intent.expires_at < now():
            raise HTTPException(410, 'This address link has expired. Please ask CarbonCraft for a new link.')
        return intent

    async def submit(self, intent_id, address: DeliveryAddress, token=None):
        ensure_enabled()
        # Same lock order for CRM and public requests: Order -> intent -> AWB.
        found = await self.db.get(DtdcIntent, intent_id)
        if not found:
            raise HTTPException(404, 'Shipping request not found')
        order = await self.order(found.order_id)
        intent = (await self.db.execute(select(DtdcIntent).where(DtdcIntent.id == intent_id)
            .with_for_update().execution_options(populate_existing=True))).scalar_one()
        if token and (intent.token_hash != digest(token) or not intent.expires_at or intent.expires_at < now()):
            raise HTTPException(410, 'Address link expired or replaced')
        if intent.state == 'revoked':
            raise HTTPException(410, 'Shipping request revoked')
        if intent.state != 'awaiting_address':
            return intent  # replay resolves to the same operation
        validate_order(order)
        validate_collection(order, intent.config['cod_amount'])
        if order.shipment_id != intent.shipment_id:
            raise HTTPException(409, 'Order shipment changed; contact CarbonCraft')
        shipment = await self.db.get(Shipment, intent.shipment_id)
        a = address.model_dump()
        for field in ('name', 'phone', 'address', 'landmark', 'pincode', 'city', 'state'):
            setattr(shipment, 'ship_to_' + field, a[field])
        for field in ('name', 'phone', 'address', 'landmark', 'pincode', 'city', 'state'):
            setattr(order, 'shipping_' + field, a[field])
        # Destination contact is preserved on the shipment; never change customer identity.
        cfg = intent.config
        shipment.total_weight_kg = Decimal(cfg['weight_kg'])
        shipment.length_cm = Decimal(cfg['length_cm'])
        shipment.breadth_cm = Decimal(cfg['width_cm'])
        shipment.height_cm = Decimal(cfg['height_cm'])
        shipment.sub_total = Decimal(cfg['declared_value'])
        shipment.payment_method = 'COD' if Decimal(cfg['cod_amount']) else 'Prepaid'
        shipment.item_count = 1
        intent.payload = dict(action_type='single_pickup', consignment_type='forward', movement_type='forward',
            load_type='NON-DOCUMENT', description='Custom Metal Card', customer_code=cfg['customer_code'],
            service_type_id=cfg['service_code'], dimension_unit='cm', length=cfg['length_cm'],
            width=cfg['width_cm'], height=cfg['height_cm'], weight_unit='kg', weight=cfg['weight_kg'],
            cod_amount=cfg['cod_amount'], declared_value=cfg['declared_value'], num_pieces=1,
            customer_reference_number='CC-' + str(intent.id), origin_details=cfg['origin'],
            destination_details=dict(name=a['name'], phone=a['phone'], address_line_1=a['address'],
                address_line_2=a['landmark'], pincode=a['pincode'], city=a['city'], state=a['state'], country='India'))
        await self.allocate(intent)
        await self.db.commit()
        return intent

    async def allocate(self, intent):
        if intent.config['service_code'] != 'B2C PRIORITY':
            raise HTTPException(409, 'Carbon Craft requires DTDC 7X air service (B2C PRIORITY).')
        awb = (await self.db.execute(select(DtdcAwb).where(DtdcAwb.state == 'available', DtdcAwb.awb.like('7X%'),
            DtdcAwb.customer_code == intent.config['customer_code'],
            DtdcAwb.service_code == intent.config['service_code']).order_by(DtdcAwb.awb)
            .with_for_update(skip_locked=True).limit(1))).scalar_one_or_none()
        if not awb:
            intent.state = 'awaiting_stock'
            intent.error = 'No available DTDC 7X air dockets. Address saved; replenish inventory or review provider.'
            intent.next_run_at = None
            return
        awb.state = 'reserved'
        intent.awb = awb.awb
        intent.payload = {**intent.payload, 'reference_number': awb.awb}
        intent.state = 'queued'
        intent.next_run_at = now()

    async def revoke(self, intent_id):
        found = await self.db.get(DtdcIntent, intent_id)
        if not found:
            raise HTTPException(404, 'Shipping request not found')
        order = await self.order(found.order_id)
        intent = (await self.db.execute(select(DtdcIntent).where(DtdcIntent.id == intent_id)
            .with_for_update().execution_options(populate_existing=True))).scalar_one()
        if intent.state not in ('awaiting_address', 'awaiting_stock'):
            raise HTTPException(409, 'A docket has been reserved/submitted. Resolve this booking before changing provider.')
        intent.state = 'revoked'
        intent.token_hash = None
        intent.next_run_at = None
        shipment = await self.db.get(Shipment, intent.shipment_id)
        shipment.status = ShipmentStatus.CANCELLED
        if order.shipment_id == shipment.id:
            order.shipment_id = None
        await self.db.commit()

    async def summary(self, intent, public=False):
        shipment = await self.db.get(Shipment, intent.shipment_id)
        result = dict(id=str(intent.id), state=intent.state, awb=intent.awb,
            label_ready=intent.label_ready, shipment_id=str(intent.shipment_id),
            cod_amount=intent.config['cod_amount'], tracking_status=shipment.sr_status_label,
            address_received=bool(intent.payload))
        if not public:
            result.update(error=intent.error, expires_at=intent.expires_at,
                config=intent.config, address=(intent.payload or {}).get('destination_details'))
        return result

    async def label_bytes(self, shipment_id):
        row = (await self.db.execute(select(DtdcIntent).where(DtdcIntent.shipment_id == shipment_id)
            .options(undefer(DtdcIntent.label_pdf)))).scalar_one_or_none()
        if not row or not row.label_pdf:
            raise HTTPException(409, 'Label is still being prepared')
        return row.label_pdf

    async def inventory(self):
        rows = (await self.db.execute(select(DtdcAwb.state, func.count()).where(
            DtdcAwb.customer_code == settings.dtdc_customer_code,
            DtdcAwb.awb.like('7X%'), DtdcAwb.service_code == 'B2C PRIORITY').group_by(DtdcAwb.state))).all()
        return dict(rows)


async def process_due(db):
    """One leased operation per tick; multiple workers can safely share the queue."""
    intent = (await db.execute(select(DtdcIntent).where(DtdcIntent.next_run_at <= now())
        .order_by(DtdcIntent.next_run_at).with_for_update(skip_locked=True).limit(1))).scalar_one_or_none()
    if not intent:
        return False
    previous = intent.state
    if previous == 'queued' and not settings.dtdc_enabled:
        intent.next_run_at = now() + timedelta(minutes=5)
        await db.commit()
        return True
    if previous == 'queued':
        intent.state = 'submitting'
        intent.submitted_at = now()
    elif previous == 'submitting':
        intent.state = 'uncertain'
    intent.attempts += 1
    intent.next_run_at = now() + timedelta(minutes=3)  # lease longer than HTTP timeout
    await db.commit()
    shipment = await db.get(Shipment, intent.shipment_id)
    awb = await db.get(DtdcAwb, intent.awb)
    try:
        if previous == 'queued':
            if not intent.awb.startswith('7X') or intent.payload.get('service_type_id') != 'B2C PRIORITY':
                intent.state = 'review'
                intent.error = 'Non-air docket or service blocked for Carbon Craft. Reservation retained.'
                intent.next_run_at = None
                await db.commit()
                return True
            # Eligibility may have changed while queued. Never book a cancelled order.
            order = await db.get(Order, intent.order_id)
            if order.status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.SHIPPED, OrderStatus.DELIVERED) or order.shipment_id != shipment.id:
                intent.state = 'review'
                intent.error = 'Order eligibility changed before booking. Reserved docket retained.'
                intent.next_run_at = None
                await db.commit()
                return True
            try:
                validate_collection(order, intent.config['cod_amount'])
            except HTTPException as exc:
                intent.state = 'review'
                intent.error = str(exc.detail)
                intent.next_run_at = None
                await db.commit()
                return True
            intent.response = await dtdc_client.book(intent.payload)
            intent.state = 'booked'
            awb.state = 'used'
            shipment.awb_code = intent.awb
            shipment.status = ShipmentStatus.AWB_ASSIGNED
            shipment.sr_status_label = 'Booking accepted; preparing label'
            order.tracking_number = intent.awb
            order.courier = 'DTDC B2C Priority'
            await db.commit()  # preserve acceptance before tracking/label I/O
        tracking = await dtdc_client.track(intent.awb)
        # Reconciliation must prove this is OUR booking, not another user's old docket.
        if (not same_carrier_reference(tracking.get('reference_number'), intent.awb)
                or not same_carrier_reference(tracking.get('customer_reference_number'),
                                              intent.payload['customer_reference_number'])):
            intent.state = 'review'
            awb.state = 'uncertain'
            intent.error = 'Docket exists but does not match this booking reference. Manual reconciliation required.'
            intent.next_run_at = None
            await db.commit()
            return True
        intent.state = 'booked'
        awb.state = 'used'
        shipment.awb_code = intent.awb
        native = tracking.get('status', 'unknown')
        shipment.sr_status_label = native.replace('_', ' ').title()
        shipment.tracking_events = tracking.get('events', [])
        shipment.last_tracked_at = now()
        mapped = {'softdata_upload': ShipmentStatus.AWB_ASSIGNED, 'pickup_awaited': ShipmentStatus.AWB_ASSIGNED,
            'pickup_scheduled': ShipmentStatus.PICKUP_SCHEDULED, 'pickup_completed': ShipmentStatus.IN_TRANSIT,
            'booked_at_hub': ShipmentStatus.PICKUP_SCHEDULED, 'in_transit': ShipmentStatus.IN_TRANSIT,
            'out_for_delivery': ShipmentStatus.OUT_FOR_DELIVERY,
            'delivered': ShipmentStatus.DELIVERED, 'rto': ShipmentStatus.RTO}
        # Exact event codes only; preserve unrecognized native states for staff review.
        progression = [ShipmentStatus.DRAFT, ShipmentStatus.AWB_ASSIGNED, ShipmentStatus.LABEL_GENERATED,
            ShipmentStatus.PICKUP_SCHEDULED, ShipmentStatus.IN_TRANSIT, ShipmentStatus.OUT_FOR_DELIVERY,
            ShipmentStatus.RTO, ShipmentStatus.DELIVERED, ShipmentStatus.CANCELLED]
        carrier_states = [event.get('type') for event in tracking.get('events', []) if isinstance(event, dict)]
        carrier_states.append(native)
        recognized = [mapped[state] for state in carrier_states if state in mapped]
        if recognized and shipment.status not in (ShipmentStatus.DELIVERED, ShipmentStatus.CANCELLED):
            most_advanced = max(recognized, key=progression.index)
            if progression.index(most_advanced) >= progression.index(shipment.status):
                shipment.status = most_advanced
        order = await db.get(Order, intent.order_id)
        order.tracking_number = intent.awb
        order.courier = 'DTDC B2C Priority'
        if 'delivered' in carrier_states and order.status != OrderStatus.CANCELLED:
            order.status = OrderStatus.DELIVERED
            if not order.delivered_at:
                order.delivered_at = datetime.utcnow()
        if any(state in ('pickup_completed', 'in_transit', 'out_for_delivery') for state in carrier_states) and order.status not in (OrderStatus.DELIVERED, OrderStatus.CANCELLED):
            order.status = OrderStatus.SHIPPED
            if not order.shipped_at:
                order.shipped_at = datetime.utcnow()
        await db.commit()
        if not intent.label_ready:
            intent.label_pdf = await dtdc_client.label(intent.awb)
            intent.label_ready = True
            # Actual download is an authenticated API call (no public provider URL).
        intent.error = None
        intent.next_run_at = None if native == 'delivered' else now() + timedelta(hours=2)
        shipment.last_error = None
    except DtdcError as e:
        intent.error = str(e)
        shipment.last_error = str(e)
        if previous == 'queued' and intent.state == 'submitting' and not e.uncertain:
            intent.state = 'review'  # explicit rejection, no automatic resubmission
            intent.next_run_at = None
        elif intent.state in ('submitting', 'uncertain'):
            intent.state = 'uncertain'
            awb.state = 'uncertain'
            intent.next_run_at = now() + timedelta(minutes=3) if intent.attempts < 10 else None
        else:
            intent.next_run_at = now() + timedelta(seconds=30 if e.pending else 180)
            if intent.attempts >= 20 and not intent.label_ready:
                intent.next_run_at = now() + timedelta(hours=2)
    await db.commit()
    return True


async def process_dtdc_task(ctx):
    from app.core.database import async_session_maker
    import structlog
    # The table is the outbox: committed jobs survive Redis restarts.
    if not settings.dtdc_api_key:
        return
    for _ in range(2):
        try:
            async with async_session_maker() as db:
                if not await process_due(db):
                    break
        except Exception as exc:
            structlog.get_logger(__name__).error("DTDC worker failed; lease will recover", error_type=type(exc).__name__)
            break
