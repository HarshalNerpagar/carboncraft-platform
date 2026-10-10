"""One outward intent per order. Persisted due times are the recoverable job queue.

A cron worker claims rows with SKIP LOCKED. Submission is marked before I/O;
expired submission leases reconcile rather than automatically resubmit.
"""
import hashlib
import json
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
from app.integrations.dtdc_evidence import classify_preflight, validate_tracking
from app.schemas.dtdc import DeliveryAddress, OutboundParcel


def now():
    return datetime.now(timezone.utc)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def payload_digest(payload):
    return digest(json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str))


def safety(intent):
    value = (intent.config or {}).get('carrier_safety')
    return dict(value) if isinstance(value, dict) else {}


def record_safety(intent, event, **values):
    """Copy JSONB on each write; retain the first conflict and a bounded audit tail."""
    current = safety(intent)
    audit = list(current.get('audit') or [])
    audit.append({'event': event, 'observed_at': now().isoformat(), **values})
    current['audit'] = audit[-64:]
    intent.config = {**intent.config, 'carrier_safety': current}
    return current


def set_safety(intent, **values):
    intent.config = {**intent.config, 'carrier_safety': {**safety(intent), **values}}


def can_use_label(intent):
    proof = safety(intent)
    return (intent.state == 'booked' and not proof.get('blocked')
            and (proof.get('tracking') or {}).get('state') == 'valid')


def preflight_current(intent):
    proof = safety(intent).get('preflight') or {}
    try:
        checked = datetime.fromisoformat(proof['checked_at'])
        age = (now() - checked).total_seconds()
    except (KeyError, TypeError, ValueError):
        return False
    return (0 <= age <= 120 and proof.get('reference_not_found') is True
            and proof.get('awb') == intent.awb
            and proof.get('payload_hash') == payload_digest(intent.payload))


def dispatch_issue(order, shipment, payload, cod_amount):
    if (not order or not shipment or order.status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED,
            OrderStatus.SHIPPED, OrderStatus.DELIVERED) or order.shipment_id != shipment.id):
        return 'Order eligibility changed before booking.'
    destination = dict(name=order.shipping_name, phone=order.shipping_phone,
        address_line_1=order.shipping_address, address_line_2=order.shipping_landmark or '',
        pincode=order.shipping_pincode, city=order.shipping_city, state=order.shipping_state,
        country='India')
    if destination != payload.get('destination_details'):
        return 'Order destination changed before booking.'
    try:
        validate_collection(order, cod_amount)
    except HTTPException as exc:
        return str(exc.detail)
    return None


def docket_issue(intent, awb, docket, payload):
    if (not awb or awb.state != 'reserved' or intent.awb != docket
            or not isinstance(docket, str) or not docket.startswith('7X')
            or not isinstance(payload, dict) or payload.get('reference_number') != docket
            or payload.get('service_type_id') != 'B2C PRIORITY'
            or awb.service_code != 'B2C PRIORITY'
            or awb.customer_code != payload.get('customer_code')):
        return 'Docket ownership or air service changed before submission. Review is required.'
    return None


async def owned_claim(db, intent_id, claim_id):
    """Reacquire in Order -> intent -> AWB order after every carrier I/O.

    A worker that outlived its lease may not project evidence or make a POST.
    The next worker reconciles any recorded submitting phase without resubmission.
    """
    row = await db.get(DtdcIntent, intent_id)
    if not row:
        await db.rollback()
        return None
    order = await db.scalar(select(Order).where(Order.id == row.order_id).with_for_update()
                            .execution_options(populate_existing=True))
    intent = await db.scalar(select(DtdcIntent).where(DtdcIntent.id == intent_id).with_for_update()
                             .execution_options(populate_existing=True))
    if not intent:
        await db.rollback()
        return None
    current = safety(intent)
    try:
        deadline = datetime.fromisoformat(current.get('claim_expires_at', ''))
        valid = (current.get('claim_id') == claim_id and deadline > now()
                 and not current.get('blocked'))
    except (TypeError, ValueError):
        valid = False
    if not valid:
        await db.rollback()
        return None
    awb = await db.scalar(select(DtdcAwb).where(DtdcAwb.awb == intent.awb).with_for_update()
                          .execution_options(populate_existing=True))
    shipment = await db.scalar(select(Shipment).where(Shipment.id == intent.shipment_id)
                               .execution_options(populate_existing=True))
    return intent, order, awb, shipment


def block_booking(intent, awb, shipment, reason, evidence=None, *, quarantine=True):
    """Conflict is latched: later responses cannot silently restore trust."""
    current = safety(intent)
    first = current.get('first_conflict') or {'reason': reason, 'observed_at': now().isoformat(),
                                            'evidence': evidence}
    record_safety(intent, 'blocked', reason=reason, evidence=evidence)
    set_safety(intent, blocked=True, first_conflict=first)
    intent.state = 'review'
    intent.error = reason
    intent.next_run_at = None
    if awb and quarantine:
        awb.state = 'quarantined'
    if shipment:
        shipment.last_error = reason
        shipment.sr_status_label = 'Booking evidence needs review'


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
        proof = safety(intent)
        tracking_proof = proof.get('tracking') or {}
        evidence = dict(booking_identity=tracking_proof.get('state', 'not_checked'),
            blocked=bool(proof.get('blocked')), reason_codes=tracking_proof.get('reason_codes', []),
            route=tracking_proof.get('route', 'unknown'),
            delivery_reported=tracking_proof.get('delivery_reported') is True,
            delivery_otp_verified=tracking_proof.get('otp_verified') is True,
            mandatory_delivery_otp='not_verified')
        result = dict(id=str(intent.id), state=intent.state, awb=intent.awb,
            label_ready=bool(intent.label_ready and can_use_label(intent)), shipment_id=str(intent.shipment_id),
            cod_amount=intent.config['cod_amount'], tracking_status=shipment.sr_status_label,
            address_received=bool(intent.payload), evidence=evidence)
        if not public:
            result.update(error=intent.error, expires_at=intent.expires_at,
                config=intent.config, address=(intent.payload or {}).get('destination_details'))
        return result

    async def label_bytes(self, shipment_id):
        row = (await self.db.execute(select(DtdcIntent).where(DtdcIntent.shipment_id == shipment_id)
            .options(undefer(DtdcIntent.label_pdf)))).scalar_one_or_none()
        if not row or not row.label_pdf:
            raise HTTPException(409, 'Label is still being prepared')
        if not can_use_label(row):
            raise HTTPException(409, 'DTDC booking evidence must be reconciled before using this label')
        return row.label_pdf

    async def inventory(self):
        rows = (await self.db.execute(select(DtdcAwb.state, func.count()).where(
            DtdcAwb.customer_code == settings.dtdc_customer_code,
            DtdcAwb.awb.like('7X%'), DtdcAwb.service_code == 'B2C PRIORITY').group_by(DtdcAwb.state))).all()
        return dict(rows)


async def process_due(db):
    """A durable read-before-write state machine; uncertain writes are never repeated."""
    intent = await db.scalar(select(DtdcIntent).where(DtdcIntent.next_run_at <= now())
        .order_by(DtdcIntent.next_run_at).with_for_update(skip_locked=True).limit(1))
    if not intent:
        return False
    previous = intent.state
    working = {'queued', 'checking_carrier', 'ready_to_submit', 'submitting', 'uncertain', 'booked'}
    if previous not in working or safety(intent).get('blocked'):
        intent.next_run_at = None
        await db.commit()
        return True
    if previous in {'queued', 'checking_carrier', 'ready_to_submit'} and not settings.dtdc_enabled:
        intent.next_run_at = now() + timedelta(minutes=5)
        await db.commit()
        return True
    # An administrative refresh must not supersede an unexpired network lease.
    try:
        active_until = datetime.fromisoformat(safety(intent).get('claim_expires_at', ''))
        if active_until > now():
            intent.next_run_at = active_until
            await db.commit()
            return True
    except (TypeError, ValueError):
        pass
    if previous in {'queued', 'checking_carrier'} or (
            previous == 'ready_to_submit' and not preflight_current(intent)):
        phase = 'checking_carrier'
    elif previous == 'submitting':
        phase = 'uncertain'  # process interruption after the committed write marker
    else:
        phase = previous
    intent.state = phase
    claim_id = uuid4().hex
    deadline = now() + timedelta(minutes=3)
    record_safety(intent, 'claim', phase=phase, claim_id=claim_id)
    set_safety(intent, claim_id=claim_id, claim_expires_at=deadline.isoformat())
    intent.attempts += 1
    intent.next_run_at = deadline
    intent_id, docket, payload = intent.id, intent.awb, intent.payload
    await db.commit()

    if phase == 'checking_carrier':
        # No mutation is made in the tick that checks carrier occupancy.
        result = None
        error = None
        try:
            result = await dtdc_client.track(docket)
        except DtdcError as exc:
            error = exc
        owned = await owned_claim(db, intent_id, claim_id)
        if not owned:
            return True
        intent, order, awb, shipment = owned
        if error and getattr(error, 'reference_not_found', False) is True:
            record_safety(intent, 'preflight_absent', awb=docket, payload_hash=payload_digest(payload))
            set_safety(intent, preflight={'checked_at': now().isoformat(), 'awb': docket,
                'payload_hash': payload_digest(payload), 'reference_not_found': True})
            intent.state = 'ready_to_submit'
            intent.error = None
            intent.next_run_at = now()
            set_safety(intent, claim_expires_at=now().isoformat())
        else:
            verdict = classify_preflight(result) if error is None else {
                'state': 'unknown', 'reason_codes': ['carrier_preflight_unavailable']}
            reason = ('Assigned docket already exists at DTDC. It is quarantined; no booking was submitted.'
                if verdict.get('state') == 'occupied' else
                'DTDC could not prove this docket is unused. Review is required; no booking was submitted.')
            evidence = {**verdict, 'observed_hash': payload_digest(result) if result is not None else None}
            block_booking(intent, awb, shipment, reason, evidence,
                          quarantine=verdict.get('state') == 'occupied')
        await db.commit()
        return True

    dispatched = False
    try:
        if phase == 'ready_to_submit':
            owned = await owned_claim(db, intent_id, claim_id)
            if not owned:
                return True
            intent, order, awb, shipment = owned
            if not preflight_current(intent):
                intent.state = 'checking_carrier'
                intent.next_run_at = now()
                set_safety(intent, claim_expires_at=now().isoformat())
                await db.commit()
                return True
            issue = docket_issue(intent, awb, docket, payload)
            if issue:
                block_booking(intent, awb, shipment, issue, quarantine=False)
                await db.commit()
                return True
            issue = dispatch_issue(order, shipment, payload, intent.config['cod_amount'])
            if issue:
                block_booking(intent, awb, shipment, issue, quarantine=False)
                await db.commit()
                return True
            await db.commit()
            # Other account users may have booked stock after the first read.
            # A second read immediately before dispatch narrows that external
            # race; it is not an atomic reservation in the carrier's system.
            final_record = None
            final_error = None
            try:
                final_record = await dtdc_client.track(docket)
            except DtdcError as exc:
                final_error = exc
            owned = await owned_claim(db, intent_id, claim_id)
            if not owned:
                return True
            intent, order, awb, shipment = owned
            if not final_error or getattr(final_error, 'reference_not_found', False) is not True:
                verdict = classify_preflight(final_record) if final_error is None else {
                    'state': 'unknown', 'reason_codes': ['dispatch_preflight_unavailable']}
                reason = ('Docket was already booked at DTDC before dispatch. No booking was sent.'
                    if verdict.get('state') == 'occupied' else
                    'DTDC could not confirm unused stock immediately before dispatch. No booking was sent.')
                block_booking(intent, awb, shipment, reason, verdict,
                              quarantine=verdict.get('state') == 'occupied')
                await db.commit()
                return True
            record_safety(intent, 'dispatch_preflight_absent', awb=docket,
                          payload_hash=payload_digest(payload))
            set_safety(intent, preflight={'checked_at': now().isoformat(), 'awb': docket,
                'payload_hash': payload_digest(payload), 'reference_not_found': True})
            issue = (docket_issue(intent, awb, docket, payload)
                     or dispatch_issue(order, shipment, payload, intent.config['cod_amount']))
            if issue:
                block_booking(intent, awb, shipment, issue, quarantine=False)
                await db.commit()
                return True
            intent.state = 'submitting'
            intent.submitted_at = now()
            record_safety(intent, 'submission_started', awb=docket, payload_hash=payload_digest(payload))
            await db.commit()  # a restart from here is GET-only, even if POST was never sent
            owned = await owned_claim(db, intent_id, claim_id)
            if not owned:
                return True
            intent, order, awb, shipment = owned
            if intent.state != 'submitting' or safety(intent).get('blocked'):
                await db.rollback()
                return True
            if not preflight_current(intent):
                record_safety(intent, 'dispatch_aborted', reason='carrier_preflight_expired')
                block_booking(intent, awb, shipment,
                    'Carrier preflight expired before dispatch. No booking was sent by this worker.',
                    quarantine=False)
                await db.commit()
                return True
            issue = (docket_issue(intent, awb, docket, payload)
                     or dispatch_issue(order, shipment, payload, intent.config['cod_amount']))
            if issue:
                record_safety(intent, 'dispatch_aborted', reason=issue)
                block_booking(intent, awb, shipment, issue, quarantine=False)
                await db.commit()
                return True
            await db.commit()
            response = await dtdc_client.book(payload)
            owned = await owned_claim(db, intent_id, claim_id)
            if not owned:
                return True
            intent, order, awb, shipment = owned
            intent.response = response
            dispatched = True
            record_safety(intent, 'submission_accepted', response_hash=payload_digest(response))
            intent.state = 'booked'
            awb.state = 'used'
            shipment.awb_code = docket
            shipment.status = ShipmentStatus.AWB_ASSIGNED
            shipment.sr_status_label = 'Booking accepted; checking identity'
            order.tracking_number = docket
            order.courier = 'DTDC B2C Priority'
            await db.commit()  # preserve acceptance before further reads

        tracking = await dtdc_client.track(docket)
        owned = await owned_claim(db, intent_id, claim_id)
        if not owned:
            return True
        intent, order, awb, shipment = owned
        if safety(intent).get('blocked'):
            intent.next_run_at = None
            await db.commit()
            return True
        verdict = validate_tracking(tracking, awb=docket, payload=payload,
                                    submitted_at=intent.submitted_at)
        record_safety(intent, 'tracking_observed', evidence=verdict,
                      response_hash=payload_digest(tracking))
        set_safety(intent, tracking=verdict)
        if verdict.get('state') != 'valid':
            block_booking(intent, awb, shipment,
                'DTDC booking identity or history is conflicting or incomplete. The docket needs reconciliation.',
                verdict)
            await db.commit()
            return True
        intent.state = 'booked'
        awb.state = 'used'
        shipment.awb_code = docket
        native = tracking.get('status', 'unknown').strip().casefold()
        shipment.sr_status_label = native.replace('_', ' ').title()
        shipment.tracking_events = tracking.get('events', [])
        shipment.last_tracked_at = now()
        mapped = {'softdata_upload': ShipmentStatus.AWB_ASSIGNED, 'pickup_awaited': ShipmentStatus.AWB_ASSIGNED,
            'pickup_scheduled': ShipmentStatus.PICKUP_SCHEDULED, 'pickup_completed': ShipmentStatus.IN_TRANSIT,
            'booked_at_hub': ShipmentStatus.PICKUP_SCHEDULED, 'in_transit': ShipmentStatus.IN_TRANSIT,
            'out_for_delivery': ShipmentStatus.OUT_FOR_DELIVERY, 'rto': ShipmentStatus.RTO}
        # Only the current delivery event's literal OTP proof advances final receipt.
        verified_delivery = (verdict.get('delivery_reported') is True
                             and verdict.get('otp_verified') is True
                             and verdict.get('route') == 'matched')
        if verified_delivery:
            mapped['delivered'] = ShipmentStatus.DELIVERED
        elif verdict.get('delivery_reported') is True:
            shipment.sr_status_label = 'Carrier reports delivered; receipt unverified'
        progression = [ShipmentStatus.DRAFT, ShipmentStatus.AWB_ASSIGNED, ShipmentStatus.LABEL_GENERATED,
            ShipmentStatus.PICKUP_SCHEDULED, ShipmentStatus.IN_TRANSIT, ShipmentStatus.OUT_FOR_DELIVERY,
            ShipmentStatus.RTO, ShipmentStatus.DELIVERED, ShipmentStatus.CANCELLED]
        carrier_states = [str(event.get('type') or '').strip().casefold()
                          for event in tracking.get('events', []) if isinstance(event, dict)]
        carrier_states.append(native)
        recognized = [mapped[state] for state in carrier_states if state in mapped]
        if recognized and shipment.status not in (ShipmentStatus.DELIVERED, ShipmentStatus.CANCELLED):
            most_advanced = max(recognized, key=progression.index)
            if progression.index(most_advanced) >= progression.index(shipment.status):
                shipment.status = most_advanced
        order.tracking_number = docket
        order.courier = 'DTDC B2C Priority'
        if verified_delivery and order.status not in (OrderStatus.CANCELLED, OrderStatus.REFUNDED):
            order.status = OrderStatus.DELIVERED
            if not order.delivered_at:
                order.delivered_at = datetime.utcnow()
        if any(state in ('pickup_completed', 'in_transit', 'out_for_delivery') for state in carrier_states) and order.status not in (OrderStatus.DELIVERED, OrderStatus.CANCELLED, OrderStatus.REFUNDED):
            order.status = OrderStatus.SHIPPED
            if not order.shipped_at:
                order.shipped_at = datetime.utcnow()
        await db.commit()
        if dispatched and not intent.label_ready:
            # Final GET + POST + reconciliation GET fit within this lease.
            # The PDF uses a separately claimed tick, rather than extending
            # a network lease with a fourth potentially slow carrier call.
            intent.error = None
            shipment.last_error = None
            intent.next_run_at = now()
            set_safety(intent, claim_expires_at=now().isoformat())
            await db.commit()
            return True
        if not intent.label_ready:
            label = await dtdc_client.label(docket)
            owned = await owned_claim(db, intent_id, claim_id)
            if not owned:
                return True
            intent, order, awb, shipment = owned
            if not can_use_label(intent):
                await db.rollback()
                return True
            intent.label_pdf = label
            intent.label_ready = True
        intent.error = None
        intent.next_run_at = None if verified_delivery else now() + timedelta(hours=2)
        shipment.last_error = None
        set_safety(intent, claim_expires_at=now().isoformat())
    except DtdcError as exc:
        owned = await owned_claim(db, intent_id, claim_id)
        if not owned:
            return True
        intent, order, awb, shipment = owned
        intent.error = str(exc)
        shipment.last_error = str(exc)
        record_safety(intent, 'carrier_error', phase=intent.state, uncertain=bool(exc.uncertain))
        if intent.state == 'submitting' and not exc.uncertain:
            block_booking(intent, awb, shipment, str(exc), quarantine=False)
        elif intent.state in ('submitting', 'uncertain'):
            intent.state = 'uncertain'
            awb.state = 'uncertain'
            intent.next_run_at = now() + timedelta(minutes=3) if intent.attempts < 10 else None
        else:
            intent.next_run_at = now() + timedelta(seconds=30 if exc.pending else 180)
            if intent.attempts >= 20 and not intent.label_ready:
                intent.next_run_at = now() + timedelta(hours=2)
        set_safety(intent, claim_expires_at=now().isoformat())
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
