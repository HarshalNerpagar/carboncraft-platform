"""Confirmed customer collection using forward shipping, with durable effect steps.

An uncertain provider mutation is reconciled by reference; it is never replayed.
Customer OTPs exist only in the in-memory call to the isolated seller broker.
"""
import hashlib
import hmac
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4

import structlog
from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.core.database import async_session_maker
from app.integrations.shiprocket_pickup_client import PickupProviderError, pickup_client
from app.models import Brand, Customer
from app.models.order import Order
from app.models.order_pickup import OrderPickupTask
from app.models.shiprocket_pickup import ShiprocketOtpReservation as Reservation, ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.services.order_pickup_workflow import address_digest as order_digest, eligible
from app.services.shipping_service import WAREHOUSE
from app.services.shiprocket_pickup_payment_evidence import verified_pickup_payment

DEFAULT_PARCEL = dict(weight_kg=.3, length_cm=15, breadth_cm=10, height_cm=5, declared_value=100, max_rate=400)
TERMINAL = {'completed', 'cancelled'}
TRIAL_FORM_FINISHED = TERMINAL | {'pickup_scheduled', 'collected', 'in_transit'}
BOOKING_STATES = {'queued', 'booking', 'review_unknown'}
# The broker's single account slot is held by an earlier verification whose outcome is unknown. Retrying cannot clear
# it (an operator reconciles the broker), and a queue left waiting would fire stale codes the moment it clears.
BROKER_BLOCKED = 'Courier verification is paused on our side. Your address is saved; the team will ask you to request a new code.'

log = structlog.get_logger(__name__)


def now():
    return datetime.now(timezone.utc)


def enabled(name):
    return os.getenv(name, 'false').lower() in {'true', '1', 'yes'}


SUPPORTED_BRANDS = {'carboncraft', 'metalexpress'}


def production_since(brand_slug='carboncraft'):
    if brand_slug not in SUPPORTED_BRANDS:
        return None
    prefix = 'SR_ME_FORWARD_PICKUP' if brand_slug == 'metalexpress' else 'SR_FORWARD_PICKUP'
    try:
        value = datetime.fromisoformat(os.getenv(prefix + '_PRODUCTION_SINCE', '').replace('Z', '+00:00'))
        return value if value.tzinfo else None
    except ValueError:
        return None


def order_enabled(order, brand_slug='carboncraft'):
    since = production_since(brand_slug)
    if since is None:
        return False
    prefix = 'SR_ME_FORWARD_PICKUP' if brand_slug == 'metalexpress' else 'SR_FORWARD_PICKUP'
    if enabled(prefix + '_ENABLED'):
        try:
            included_id = UUID(os.getenv(prefix + '_EXISTING_ORDER_ID', ''))
        except ValueError:
            included_id = None
        if included_id is not None and order.id == included_id:
            return True
    try:
        pilot_id = UUID(os.getenv('SR_FORWARD_PICKUP_PILOT_ORDER_ID', '')) if brand_slug == 'carboncraft' else None
    except ValueError:
        pilot_id = None
    allowed = enabled(prefix + '_ENABLED') or pilot_id is not None and order.id == pilot_id
    return allowed and order.created_at >= since


def clean_address(address):
    result = {k: ' '.join(str(address.get(k) or '').split()) for k in
        ('name', 'phone', 'email', 'address', 'landmark', 'city', 'state', 'pincode')}
    phone = re.sub(r'\D', '', result['phone'])
    if len(phone) == 12 and phone.startswith('91'):
        phone = phone[2:]
    result['phone'] = phone
    if not re.fullmatch(r'[6-9][0-9]{9}', phone):
        raise HTTPException(422, 'Enter a valid Indian collection phone number.')
    if not re.fullmatch(r'[1-9][0-9]{5}', result['pincode']):
        raise HTTPException(422, 'Enter a valid collection PIN code.')
    if any(not result[k] for k in ('name', 'address', 'city', 'state')) or len(result['address']) < 8:
        raise HTTPException(422, 'Complete the collection name and address.')
    if result['email'] and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', result['email']):
        raise HTTPException(422, 'Enter a valid email address.')
    limits = dict(name=100, phone=10, email=254, address=500, landmark=200, city=100, state=100, pincode=6)
    if any(len(v) > limits[k] for k, v in result.items()):
        raise HTTPException(422, 'One of the address fields is too long.')
    return result


def digest(address):
    return hashlib.sha256(json.dumps(address, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def token_for(intent):
    identity = f'{intent.id}.{intent.brand_id}'
    signature = hmac.new(settings.secret_key.encode(), ('pickup.v1.' + identity).encode(), hashlib.sha256).hexdigest()
    return f'{intent.id}.{signature}'


async def resolve_token(db, token):
    try:
        raw, signature = token.split('.', 1)
        identity = UUID(raw)
    except (ValueError, AttributeError):
        raise HTTPException(404, 'Pickup form not found.') from None
    if not re.fullmatch(r'[0-9a-f]{64}', signature):
        raise HTTPException(404, 'Pickup form not found.')
    intent = await db.get(Intent, identity)
    if not intent or not hmac.compare_digest(token_for(intent).split('.', 1)[1], signature):
        raise HTTPException(404, 'Pickup form not found.')
    return intent


def parcel_value(parcel):
    result = DEFAULT_PARCEL | (parcel or {})
    if set(result) != set(DEFAULT_PARCEL):
        raise HTTPException(422, 'Unknown parcel setting.')
    try:
        result = {k: float(v) for k, v in result.items()}
        if any(not math.isfinite(v) or v <= 0 for v in result.values()):
            raise ValueError()
        if result['weight_kg'] > 5 or max(result[k] for k in ('length_cm', 'breadth_cm', 'height_cm')) > 60 or result['max_rate'] > 400:
            raise ValueError()
    except (ValueError, TypeError):
        raise HTTPException(422, 'Parcel settings are outside the allowed pickup limits.') from None
    return result


async def create_trial(db, brand_id, parcel=None):
    if not enabled('SR_FORWARD_PICKUP_TRIAL_ENABLED'):
        raise HTTPException(409, 'Pickup trial is disabled.')
    if await db.scalar(select(Brand.slug).where(Brand.id == brand_id)) != 'carboncraft':
        raise HTTPException(409, 'Pickup trial is available for CarbonCraft only.')
    # Reuse an unfinished test form on double clicks. A booked pickup retains
    # its tracking/history while the founder can start a fresh address trial.
    from sqlalchemy import text
    await db.execute(text('SELECT pg_advisory_xact_lock(716937044)'))
    intent = await db.scalar(select(Intent).where(Intent.purpose == 'founder_trial', Intent.state.not_in(TRIAL_FORM_FINISHED)))
    if intent:
        return intent
    identity = uuid4()
    intent = Intent(id=identity, brand_id=brand_id, purpose='founder_trial', state='awaiting_confirmation',
        parcel=parcel_value(parcel), provider_reference='CCP-' + identity.hex)
    db.add(intent)
    await db.flush()
    return intent


async def ensure_order_intent(db, order):
    brand_slug = await db.scalar(select(Brand.slug).where(Brand.id == order.brand_id, Brand.is_active.is_(True)))
    if brand_slug not in SUPPORTED_BRANDS or not order_enabled(order, brand_slug) or not eligible(order):
        return None
    if not await verified_pickup_payment(db, order, brand_slug):
        return None
    identity = uuid4()
    await db.execute(insert(Intent).values(id=identity, brand_id=order.brand_id, order_id=order.id,
        purpose='order', state='awaiting_confirmation', parcel=DEFAULT_PARCEL,
        phone_verified=False, provider_reference=('MEP-' if brand_slug == 'metalexpress' else 'CCP-') + identity.hex).on_conflict_do_nothing(index_elements=['order_id']))
    intent = await db.scalar(select(Intent).where(Intent.order_id == order.id).with_for_update())
    if not intent.address and order_digest(order):
        customer = await db.get(Customer, order.customer_id)
        try:
            intent.address = clean_address(dict(name=order.shipping_name, phone=order.shipping_phone,
                address=order.shipping_address, landmark=order.shipping_landmark, city=order.shipping_city,
                state=order.shipping_state, pincode=order.shipping_pincode, email=customer.email if customer else ''))
            intent.address_digest = digest(intent.address)
        except HTTPException:
            pass
    return intent


async def locked(db, intent):
    if intent.order_id:
        await db.execute(select(Order.id).where(Order.id == intent.order_id).with_for_update())
    return await db.scalar(select(Intent).where(Intent.id == intent.id).with_for_update().execution_options(populate_existing=True))


async def permitted(db, intent):
    if intent.purpose == 'founder_trial':
        if not enabled('SR_FORWARD_PICKUP_TRIAL_ENABLED'):
            raise HTTPException(409, 'Pickup trial is paused.')
        return
    order = await db.scalar(select(Order).where(Order.id == intent.order_id).with_for_update().execution_options(populate_existing=True))
    brand_slug = await db.scalar(select(Brand.slug).where(Brand.id == intent.brand_id, Brand.is_active.is_(True)))
    if not order or order.brand_id != intent.brand_id or brand_slug not in SUPPORTED_BRANDS or not order_enabled(order, brand_slug) or not eligible(order):
        raise HTTPException(409, 'This order is not ready for automatic pickup.')
    if not await verified_pickup_payment(db, order, brand_slug):
        raise HTTPException(409, 'This order needs verified pickup payment evidence.')
    if intent.confirmed_at and intent.order_address_digest != order_digest(order):
        raise HTTPException(409, 'The order address changed. Team review is required before collection.')
    task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == order.id))
    if task and task.status in {'completed', 'cancelled', 'dtdc_trial'}:
        raise HTTPException(409, 'An existing collection must be reviewed first.')


async def confirm(db, intent, address, ready, expected_digest=None):
    intent = await locked(db, intent)
    await permitted(db, intent)
    if not ready:
        raise HTTPException(422, 'Confirm this collection address and that you will prepare your card before the courier arrives.')
    cleaned = clean_address(address)
    new_digest = digest(cleaned)
    if expected_digest is not None and expected_digest != intent.address_digest:
        raise HTTPException(409, 'The address changed. Review it again before confirming.')
    if intent.confirmed_at and new_digest == intent.address_digest:
        return intent
    if intent.state not in {'awaiting_confirmation', 'awaiting_otp', 'login_required', 'verification_queue', 'verification_rejected'} or intent.provider_order_id or intent.lease_until and intent.lease_until > now():
        raise HTTPException(409, 'Collection is already being arranged. Contact the team to change this address.')
    reservation = await db.scalar(select(Reservation).where(Reservation.account == 'shiprocket').with_for_update())
    if reservation and reservation.intent_id == intent.id and reservation.expires_at and reservation.expires_at > now():
        raise HTTPException(409, 'Finish or wait for the active courier verification before editing this address.')
    intent.address, intent.address_digest = cleaned, new_digest
    brand_slug = await db.scalar(select(Brand.slug).where(Brand.id == intent.brand_id))
    prefix = 'MEP' if brand_slug == 'metalexpress' else 'CCP'
    intent.location_name = f'{prefix}-{intent.id.hex[:8]}-{new_digest[:20]}'
    intent.location_id, intent.phone_verified = None, False
    if intent.order_id:
        order = await db.get(Order, intent.order_id)
        intent.order_address_digest = order_digest(order)
    intent.confirmed_at, intent.state, intent.error = now(), 'queued', None
    # Address confirmation and the commitment to prepare before collection
    # authorise one courier code; this is not evidence of an already packed card.
    # Resends still require the customer's explicit action.
    intent.otp_requested, intent.otp_expires_at, intent.otp_next_send_at = True, None, None
    intent.next_run_at = now()
    await db.commit()
    return intent


MESSAGES = {
    'awaiting_confirmation': 'Confirm your collection address and that your parcel is ready.',
    'queued': 'Preparing your courier address.', 'booking': 'Arranging your courier.',
    'awaiting_otp': 'Enter the Shiprocket courier verification code sent to your collection phone.',
    'verification_queue': 'Another address is being verified. Please try again shortly.',
    'verification_rejected': 'The courier verification code was not accepted. Please check it and try again.',
    'verification_unknown': 'We are checking the verification result. Please do not request another code yet.',
    'login_required': 'Courier verification is temporarily unavailable. Your address is saved for the team.',
    'pickup_scheduled': 'Your courier pickup is scheduled.', 'collected': 'The courier has collected your parcel.',
    'in_transit': 'Your parcel is on its way to our workshop.', 'completed': 'The courier reports delivery to our workshop.',
    'review_unknown': 'We are checking the courier response. Your request is saved; please do not book again.',
    'review_required': 'The team needs to review this courier request.', 'cancelled': 'This collection request is closed.'}
MESSAGES['pickup_exception'] = 'The courier reported a collection or delivery issue. Our team is checking it.'


def view(intent):
    retry_after = max(0, math.ceil((intent.otp_next_send_at - now()).total_seconds())) if intent.otp_next_send_at else 0
    message = MESSAGES.get(intent.state, MESSAGES['review_required'])
    if intent.state == 'awaiting_otp' and not (intent.otp_requested and intent.otp_expires_at and intent.otp_expires_at > now()):
        message = ('Preparing your courier address verification.' if intent.lease_until and intent.lease_until > now()
            else 'Request a Shiprocket courier verification code for your collection phone.')
    return dict(id=str(intent.id), order_id=str(intent.order_id) if intent.order_id else None,
        purpose=intent.purpose, state=intent.state, address=intent.address, address_digest=intent.address_digest,
        phone_verified=bool(intent.phone_verified),
        can_confirm=intent.state == 'awaiting_confirmation', confirmed=bool(intent.confirmed_at),
        can_request_otp=not intent.phone_verified and bool(intent.location_id) and intent.state in {'awaiting_otp', 'verification_queue', 'verification_rejected', 'login_required'} and retry_after == 0
            and not (intent.lease_until and intent.lease_until > now()),
        can_verify_otp=intent.state in {'awaiting_otp', 'verification_rejected'} and intent.otp_requested and (intent.otp_guesses or 0) < 5
            and bool(intent.otp_expires_at and intent.otp_expires_at > now()), retry_after=retry_after,
        awb=intent.awb, courier=intent.courier, pickup_date=intent.pickup_date,
        label_ready=bool(intent.label_url), tracking_status=intent.tracking_status,
        tracking_checked_at=intent.tracking_at.isoformat() if intent.tracking_at else None,
        message=('Too many unsuccessful courier codes. Wait for this verification to expire before requesting another.'
            if intent.state == 'verification_rejected' and (intent.otp_guesses or 0) >= 5 else message), error=intent.error,
        created_at=intent.created_at.isoformat() if intent.created_at else None)


async def reservation_locked(db):
    await db.execute(insert(Reservation).values(account='shiprocket', state='idle', guesses=0, sends=0)
        .on_conflict_do_nothing(index_elements=['account']))
    return await db.scalar(select(Reservation).where(Reservation.account == 'shiprocket').with_for_update().execution_options(populate_existing=True))


async def verified_location(intent, db=None):
    fallback_email = WAREHOUSE['email']
    if db is not None:
        from app.services.shiprocket_pickup_workshop import destination
        _, workshop = await destination(db, intent)
        fallback_email = workshop['email']
    rows = await pickup_client.locations()
    found = [r for r in rows if int(r.get('id') or 0) == intent.location_id]
    return len(found) == 1 and location_matches(found[0], intent, fallback_email=fallback_email) and str(found[0].get('phone_verified')) == '1'


async def accept_phone_proof(db, intent, reservation):
    """Remember genuine broker completion while the external API synchronises."""
    name = 'otp_verified:' + intent.address_digest
    proof = await db.scalar(select(Step).where(Step.intent_id == intent.id, Step.step == name))
    if proof is None:
        proof = Step(intent_id=intent.id, step=name, state='succeeded')
        db.add(proof)
    proof.result = {'location_id': intent.location_id, 'address_digest': intent.address_digest, 'verified': True}
    reservation.state, reservation.expires_at = 'verified', now()
    intent.otp_requested = False
    intent.state = 'verification_unknown'
    intent.error = 'Courier verification accepted; checking the collection address synchronisation.'
    intent.next_run_at = now() + timedelta(seconds=20)
    # Read failures must not erase the genuine provider proof or repeat the code.
    await db.commit()
    try:
        matches = await verified_location(intent, db)
    except PickupProviderError:
        return
    intent = await locked(db, intent)
    if matches and intent.state == 'verification_unknown':
        intent.phone_verified, intent.state, intent.error, intent.next_run_at = True, 'queued', None, now()


async def request_otp(db, intent, *, worker=False):
    intent = await locked(db, intent)
    await permitted(db, intent)
    if not worker and intent.lease_until and intent.lease_until > now():
        raise HTTPException(409, 'Your collection request is already being prepared. Check its current status.')
    if intent.phone_verified:
        return intent
    if not intent.location_id or intent.state not in {'awaiting_otp', 'verification_queue', 'verification_rejected', 'login_required'}:
        raise HTTPException(409, 'The collection address is not ready for courier verification.')
    reservation = await reservation_locked(db)
    intent.otp_requested = True
    active = reservation.expires_at and reservation.expires_at > now()
    if active and reservation.intent_id != intent.id:
        intent.state = 'verification_queue'
        intent.next_run_at, intent.otp_next_send_at = now() + timedelta(seconds=60), now() + timedelta(seconds=60)
        await db.commit()
        return intent
    if active and reservation.state in {'request_unknown', 'verification_unknown', 'sending', 'verifying'}:
        intent.state = 'verification_unknown'
        await db.commit()
        return intent
    if reservation.last_sent_at and reservation.intent_id == intent.id and reservation.last_sent_at > now() - timedelta(seconds=60):
        raise HTTPException(429, 'Please wait 60 seconds before requesting another courier code.')
    if active and reservation.sends >= 3:
        raise HTTPException(429, 'Please wait until this courier verification expires before requesting another code.')
    resend = bool(active and reservation.intent_id == intent.id and reservation.state == 'awaiting_code')
    challenge = reservation.challenge_id if resend else uuid4()
    reservation.intent_id, reservation.challenge_id = intent.id, challenge
    reservation.address_digest = intent.address_digest
    if not resend:
        reservation.expires_at, reservation.guesses = now() + timedelta(minutes=10), 0
        intent.otp_guesses = 0
    reservation.state = 'sending'
    reservation.sends = reservation.sends + 1 if active else 1
    reservation.last_sent_at = now()
    intent.otp_expires_at = reservation.expires_at
    intent.otp_next_send_at = now() + timedelta(seconds=60)
    intent.next_run_at = reservation.expires_at
    intent.state, intent.error = 'verification_unknown', None
    resend_step = None
    if resend:
        resend_id = uuid4()
        resend_step = Step(intent_id=intent.id, step='otp_resend:' + resend_id.hex, state='unknown',
            result={'challenge_id': str(challenge), 'resend_id': str(resend_id)})
        db.add(resend_step)
    await db.commit()
    payload = dict(challenge_id=str(challenge), location_id=intent.location_id,
        phone=intent.address['phone'], pickup_location=intent.location_name, address_digest=intent.address_digest,
        expires_at=reservation.expires_at.isoformat())
    if resend:
        payload = {'challenge_id': str(challenge), 'resend_id': str(resend_id)}
    response = await pickup_client.otp('resend' if resend else 'request', payload)
    state = response.get('state')
    if state == 'busy' and not resend and not response.get('retry_after'):
        # A broker without the reconcile_required answer reports its stuck slot as "busy" with no wait.
        if (await pickup_client.otp_status()).get('blocked_unknown') is True:
            state = 'reconcile_required'
    intent = await locked(db, intent)
    reservation = await reservation_locked(db)
    if reservation.challenge_id != challenge:
        raise HTTPException(409, 'Courier verification changed. Refresh the form.')
    if resend_step is not None and state in {'awaiting_code', 'already_verified', 'verified', 'rejected', 'login_required', 'busy'}:
        resend_step.state = 'succeeded' if state in {'awaiting_code', 'already_verified', 'verified'} else 'rejected'
    if state in {'already_verified', 'verified'} and response.get('verified') is True:
        await accept_phone_proof(db, intent, reservation)
    elif state == 'awaiting_code':
        intent.state, reservation.state = 'awaiting_otp', 'awaiting_code'
        intent.next_run_at, intent.otp_requested = reservation.expires_at, True
    elif state == 'reconcile_required' and not resend:
        reservation.state, reservation.expires_at, reservation.last_sent_at = 'reconcile_required', now(), None
        intent.state, intent.otp_requested, intent.next_run_at, intent.error = 'login_required', False, None, BROKER_BLOCKED
        await db.commit()
        await broker_blocked(db, intent)
        return intent
    elif state in {'login_required', 'busy', 'rejected'}:
        intent.state = {'login_required': 'login_required', 'busy': 'verification_queue', 'rejected': 'verification_rejected'}[state]
        # A definitive resend failure retains the old valid code/challenge.
        if resend:
            reservation.state = 'awaiting_code'
            intent.state, intent.next_run_at, intent.otp_requested = 'awaiting_otp', reservation.expires_at, True
            if state == 'login_required':
                intent.state, intent.otp_requested, intent.otp_next_send_at = 'login_required', False, reservation.expires_at
        else:
            reservation.state, reservation.expires_at = state, now()
        if state in {'login_required', 'busy'}:
            if not resend:
                reservation.last_sent_at, intent.next_run_at = None, now() + timedelta(seconds=60)
        else:
            if not resend:
                intent.next_run_at, intent.otp_requested = None, False
    else:
        intent.state, reservation.state = 'verification_unknown', 'request_unknown'
        intent.next_run_at, intent.otp_requested = reservation.expires_at, False
    await db.commit()
    return intent


async def broker_blocked(db, intent):
    """Say so loudly, once per order: an error log and an owed item for the founder on the order's chat."""
    log.error('shiprocket_pickup_broker_blocked', intent_id=str(intent.id), order_id=str(intent.order_id) if intent.order_id else None)
    if not intent.order_id:
        return
    from app.services.customer_pilot_tasks import record_order_task
    number = await db.scalar(select(Order.order_number).where(Order.id == intent.order_id))
    task = await record_order_task(db, intent.order_id, kind='pickup', owner='founder',
        title=f'Courier pickup blocked: {number}',
        summary=(f'The paid courier pickup for order {number} cannot be booked: courier phone verification is blocked '
            'by an earlier verification left unresolved in the Shiprocket broker. Nothing was sent to the customer. '
            'Reconcile the broker (docs/council/money.md), then ask the customer to request a new courier code on their form.'))
    if task is None:
        log.warning('shiprocket_pickup_broker_blocked_no_chat', intent_id=str(intent.id))
    await db.commit()


async def verify_otp(db, intent, code):
    if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code):
        raise HTTPException(422, 'Enter the six-digit Shiprocket courier code.')
    intent = await locked(db, intent)
    await permitted(db, intent)
    reservation = await reservation_locked(db)
    if intent.phone_verified:
        return intent
    if reservation.intent_id != intent.id or reservation.address_digest != intent.address_digest or not reservation.expires_at or reservation.expires_at <= now():
        raise HTTPException(409, 'Courier verification expired. Request a new code.')
    if reservation.state != 'awaiting_code' or reservation.guesses >= 5:
        raise HTTPException(409, 'Courier verification cannot be repeated right now.')
    challenge = reservation.challenge_id
    reservation.guesses += 1
    intent.otp_guesses = reservation.guesses
    reservation.state, intent.state = 'verifying', 'verification_unknown'
    await db.commit()
    response = await pickup_client.otp('verify', {'challenge_id': str(challenge), 'code': code})
    # Never persist the code, broker body or provider echo.
    del code
    intent = await locked(db, intent)
    reservation = await reservation_locked(db)
    if reservation.challenge_id != challenge:
        raise HTTPException(409, 'Courier verification changed. Refresh the form.')
    if response.get('state') == 'verified' and response.get('verified') is True:
        await accept_phone_proof(db, intent, reservation)
    elif response.get('state') in {'rejected', 'attempts_exhausted'}:
        intent.state, reservation.state = 'verification_rejected', 'awaiting_code'
        if response.get('state') == 'attempts_exhausted':
            intent.otp_guesses, reservation.guesses = 5, 5
        if reservation.guesses >= 5:
            intent.otp_next_send_at = reservation.expires_at
    elif response.get('state') == 'login_required':
        # Broker authentication preflight rejected before submitting the code.
        # Keep the customer's challenge; never retain/replay their code or send
        # another SMS merely because the seller session needs reconnecting.
        intent.state, reservation.state = 'login_required', 'awaiting_code'
        intent.error = 'Courier verification is paused while the account reconnects. Your collection address is saved.'
        intent.next_run_at = reservation.expires_at
        intent.otp_requested, intent.otp_next_send_at = False, reservation.expires_at
    else:
        intent.state, reservation.state = 'verification_unknown', 'verification_unknown'
        intent.next_run_at = reservation.expires_at
    await db.commit()
    return intent


def location_matches(row, intent, *, fallback_email=None):
    a = intent.address
    def norm(value):
        return ' '.join(str(value or '').split()).casefold()
    values = {'phone': a['phone'], 'address': a['address'], 'address_2': a['landmark'], 'city': a['city'],
        'state': a['state'], 'pin_code': a['pincode'], 'name': a['name'], 'email': a['email'] or fallback_email or WAREHOUSE['email']}
    return all(norm(row.get(k)) == norm(v) for k, v in values.items())


async def step(db, intent, name, mutation, recover=None):
    """Persist an unknown result BEFORE HTTP. Return only validated safe fields."""
    row = await db.scalar(select(Step).where(Step.intent_id == intent.id, Step.step == name).with_for_update())
    if row and row.state == 'succeeded':
        return row.result
    if row and row.state != 'not_sent':
        if row.state == 'rejected' and name != 'pickup':
            raise PickupProviderError('rejected')
        result = await recover() if recover else None
        if result is None:
            raise PickupProviderError('rejected' if row.state == 'rejected' else 'unknown')
    else:
        # Some couriers schedule at AWB assignment. Read before the first
        # scheduling mutation and adopt only exact, affirmative provider proof.
        result = await recover() if name == 'pickup' and recover else None
        if result is not None:
            if row is None:
                row = Step(intent_id=intent.id, step=name, state='succeeded', result=result)
                db.add(row)
            else:
                row.state, row.result = 'succeeded', result
            await db.commit()
            return result
        if row is not None:
            row.state = 'unknown'
        else:
            row = Step(intent_id=intent.id, step=name, state='unknown')
            db.add(row)
        await db.commit()
        try:
            result = await mutation()
        except PickupProviderError as exc:
            if exc.state in {'rejected', 'login_required'}:
                row.state = 'not_sent' if exc.state == 'login_required' else 'rejected'
                if exc.state == 'rejected' and exc.validation:
                    row.result = {'validation': exc.validation}
                await db.commit()
            raise
    row.state, row.result = 'succeeded', result
    await db.commit()
    return result


async def location_step(db, intent):
    from app.services.shiprocket_pickup_workshop import destination
    brand_slug, workshop = await destination(db, intent)
    async def find():
        rows = await pickup_client.locations()
        matches = [r for r in rows if str(r.get('pickup_location', r.get('pickup_code'))) == intent.location_name]
        if len(matches) > 1 or matches and not location_matches(matches[0], intent, fallback_email=workshop['email']):
            raise PickupProviderError('mismatch')
        if matches:
            return dict(location_id=int(matches[0]['id']), phone_verified=str(matches[0].get('phone_verified')) == '1')
        return None
    found = await find()
    if found:
        return found
    async def create():
        a = intent.address
        response = await pickup_client.add_location(dict(pickup_location=intent.location_name, name=a['name'],
            phone=a['phone'], email=a['email'] or workshop['email'], address=a['address'], address_2=a['landmark'],
            city=a['city'], state=a['state'], pin_code=a['pincode'], country='India'))
        if response.get('success') is not True:
            raise PickupProviderError('unknown')
        result = await find()
        if not result:
            raise PickupProviderError('unknown')
        return result
    return await step(db, intent, 'location:' + intent.address_digest, create, find)


PREFERRED_COURIERS = ('dtdc', 'delhivery', 'bluedart')


def courier_priority(name):
    normalized = re.sub(r'[^a-z0-9]', '', name.casefold())
    return next((rank for rank, family in enumerate(PREFERRED_COURIERS)
        if normalized.startswith(family)), len(PREFERRED_COURIERS))


def is_air_courier(row):
    # Request Air upstream and independently validate the returned mode. A
    # fast ETA or brand name alone is not evidence of air service.
    mode = str(row.get('mode', '')).strip().casefold()
    surface = row.get('is_surface')
    non_surface = surface is None or surface is False or type(surface) is int and surface == 0 \
        or isinstance(surface, str) and surface.strip().casefold() in {'0', 'false'}
    name = str(row.get('courier_name') or '').casefold()
    return mode in {'1', 'air'} and non_surface and 'surface' not in name


def choose_courier(response, max_rate):
    data = response.get('data') or {}
    rows = data.get('available_courier_companies')
    if not isinstance(rows, list):
        raise PickupProviderError('unknown')
    options = []
    preferred_over_budget = False
    for row in rows:
        try:
            if not is_air_courier(row):
                continue
            rate = Decimal(str(row.get('rate')))
            eta = float(row.get('estimated_delivery_days') or row.get('etd_hours', 0) / 24)
            courier_id = int(row['courier_company_id'])
            name = str(row['courier_name'])
            if not rate.is_finite() or rate <= 0 or eta <= 0 or not math.isfinite(eta):
                continue
            if 'india post' in name.casefold() or 'indiapost' in name.casefold():
                continue
            # pickup_availability=0 also appears after the daily pickup cutoff;
            # the scheduling response, not this flag, confirms the actual date.
            if row.get('is_return') in (1, True, '1') or row.get('is_available') in (0, False, '0') or row.get('blocked') in (1, True, '1'):
                continue
            priority = courier_priority(name)
            if rate > Decimal(str(max_rate)):
                preferred_over_budget |= priority < len(PREFERRED_COURIERS)
                continue
            options.append((priority, eta, rate, courier_id, name))
        except (ValueError, KeyError, TypeError, InvalidOperation):
            continue
    preferred = [option for option in options if option[0] < len(PREFERRED_COURIERS)]
    if preferred:
        options = preferred
    elif preferred_over_budget:
        # Other carriers are a serviceability fallback, not a way to silently
        # bypass the founder's carrier preference or the configured price cap.
        raise PickupProviderError('preferred_rate_limit')
    if not options:
        raise PickupProviderError('no_air_courier')
    _, _, _, courier_id, name = min(options)
    return dict(courier_id=courier_id, courier=name)


def booking_payload(intent, brand_slug='carboncraft', workshop=None):
    if brand_slug not in SUPPORTED_BRANDS:
        raise PickupProviderError('warehouse_unavailable')
    if brand_slug == 'metalexpress' and workshop is None:
        raise PickupProviderError('warehouse_unavailable')
    w, p = workshop or WAREHOUSE, intent.parcel
    return dict(order_id=intent.provider_reference, order_date=now().astimezone(timezone(timedelta(hours=5, minutes=30))).strftime('%Y-%m-%d %H:%M'),
        pickup_location=intent.location_name, billing_customer_name=w['name'], billing_last_name='',
        billing_address=w['address'], billing_address_2=w['address_2'], billing_city=w['city'],
        billing_state=w['state'], billing_pincode=w['pincode'], billing_country='India',
        billing_email=w['email'], billing_phone=w['phone'], shipping_is_billing=True,
        order_items=[dict(name='Original card for workshop service', sku='ME-INBOUND' if brand_slug == 'metalexpress' else 'CC-INBOUND', units=1, selling_price=p['declared_value'])],
        payment_method='Prepaid', shipping_charges=0, giftwrap_charges=0, transaction_charges=0,
        total_discount=0, sub_total=p['declared_value'], length=p['length_cm'], breadth=p['breadth_cm'],
        height=p['height_cm'], weight=p['weight_kg'], is_insurance_opt=False, order_tag='MetalExpress inbound pickup' if brand_slug == 'metalexpress' else 'CarbonCraft inbound pickup')


async def recover_order(intent):
    row = await pickup_client.find_order(intent.provider_reference)
    if not row:
        return None
    if row.get('pickup_location') != intent.location_name:
        raise PickupProviderError('mismatch')
    shipments = row.get('shipments')
    if isinstance(shipments, dict):
        shipments = [shipments]
    if not isinstance(shipments, list) or len(shipments) != 1 or not shipments[0].get('id'):
        raise PickupProviderError('unknown')
    return dict(provider_order_id=int(row['id']), provider_shipment_id=int(shipments[0]['id']))


async def checked_shipment(intent):
    data = await pickup_client.shipment(intent.provider_shipment_id)
    if not data.get('id') or not data.get('order_id'):
        raise PickupProviderError('unknown')
    if str(data.get('id')) != str(intent.provider_shipment_id) or str(data.get('order_id')) != str(intent.provider_order_id):
        raise PickupProviderError('mismatch')
    courier_id = data.get('sr_courier_id')
    if courier_id and str(courier_id) != str(intent.courier_id):
        raise PickupProviderError('mismatch')
    if intent.awb and data.get('awb') and str(data['awb']) != intent.awb:
        raise PickupProviderError('mismatch')
    return data


def confirmed_pickup_date(value):
    """Validate an actual scheduled date, never the request-generation time."""
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        return None
    value = value.strip()
    for pattern in ('%d-%b-%Y', '%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%d/%m/%Y'):
        try:
            datetime.strptime(value, pattern)
            return value
        except ValueError:
            continue
    try:
        datetime.fromisoformat(value.replace('Z', '+00:00'))
        return value
    except ValueError:
        return None


async def recover_pickup_schedule(intent):
    """Read-only scheduling proof with exact order/reference/shipment/AWB binding.

    Shipment status 3 and order status_code 4 are different namespaces. Use the
    explicit order/nested shipment labels and real scheduled date; courier tokens
    are optional provider data. Generated-at is not the collection date.
    """
    shipment = await checked_shipment(intent)
    if not intent.awb or not shipment.get('awb'):
        raise PickupProviderError('unknown')
    if str(shipment['awb']) != intent.awb:
        raise PickupProviderError('mismatch')
    order = await pickup_client.order(intent.provider_order_id)
    if not order.get('id') or not order.get('channel_order_id'):
        raise PickupProviderError('unknown')
    if str(order.get('id')) != str(intent.provider_order_id) or str(order.get('channel_order_id')) != intent.provider_reference:
        raise PickupProviderError('mismatch')
    nested = order.get('shipments')
    if isinstance(nested, list):
        matches = [row for row in nested if str(row.get('id')) == str(intent.provider_shipment_id)]
        if nested and not matches:
            if any(row.get('id') for row in nested):
                raise PickupProviderError('mismatch')
        nested = matches[0] if len(matches) == 1 else None
    if not isinstance(nested, dict) or not nested.get('id') or not nested.get('order_id') or not nested.get('awb'):
        raise PickupProviderError('unknown')
    if str(nested['id']) != str(intent.provider_shipment_id) or str(nested['order_id']) != str(intent.provider_order_id) or str(nested['awb']) != intent.awb:
        raise PickupProviderError('mismatch')
    if nested.get('courier_id') and str(nested['courier_id']) != str(intent.courier_id):
        raise PickupProviderError('mismatch')
    shipment_status = str(shipment.get('status'))
    order_status = str(order.get('status') or '').strip().upper()
    nested_status = str(nested.get('status') or '').strip().upper()
    date = confirmed_pickup_date(nested.get('pickup_scheduled_date') or order.get('pickup_scheduled_date'))
    if shipment_status == '3' and order_status == 'PICKUP SCHEDULED' and nested_status in {'PICKUP GENERATED', 'PICKUP SCHEDULED'} and date:
        token = shipment.get('pickup_token_number')
        return dict(pickup_token=str(token) if token else None, pickup_date=date,
            evidence=dict(source='provider_order_and_shipment', shipment_status=3, order_status=order_status,
                nested_status=nested_status, provider_order_id=int(intent.provider_order_id),
                provider_shipment_id=int(intent.provider_shipment_id), awb=intent.awb,
                provider_reference=intent.provider_reference))
    # A queued/generated pickup must never cause another scheduling POST simply
    # because its date/token is not yet populated. Reconciliation stays read-only.
    if shipment_status not in {'1', '2'} or shipment.get('pickup_generated_date') or order_status in {'PICKUP SCHEDULED', 'PICKUP QUEUED'} or nested_status in {'PICKUP GENERATED', 'PICKUP SCHEDULED', 'PICKUP QUEUED'}:
        raise PickupProviderError('unknown')
    return None


async def process_one(db, intent, *, auto_verify=True):
    await permitted(db, intent)
    from app.services.shiprocket_pickup_workshop import destination
    brand_slug, workshop = await destination(db, intent)
    if not intent.confirmed_at or not intent.address:
        raise PickupProviderError('mismatch')
    intent.state = 'booking'
    await db.commit()
    location = await location_step(db, intent)
    intent.location_id, intent.phone_verified = location['location_id'], location['phone_verified']
    if not intent.phone_verified:
        intent.state, intent.next_run_at = 'awaiting_otp', None
        await db.commit()
        if auto_verify and intent.otp_requested:
            await request_otp(db, intent, worker=True)
        intent.lease_until = None
        await db.commit()
        return
    await permitted(db, intent)
    if not intent.courier_id:
        courier = choose_courier(await pickup_client.couriers(intent.address, intent.parcel, workshop['pincode']), intent.parcel['max_rate'])
        intent.courier_id, intent.courier = courier['courier_id'], courier['courier']
        await db.commit()
    if not intent.provider_order_id:
        async def create():
            data = await pickup_client.create_order(booking_payload(intent, brand_slug, workshop))
            if not data.get('order_id') or not data.get('shipment_id'):
                raise PickupProviderError('unknown')
            return dict(provider_order_id=int(data['order_id']), provider_shipment_id=int(data['shipment_id']))
        ids = await step(db, intent, 'order', create, lambda: recover_order(intent))
        intent.provider_order_id, intent.provider_shipment_id = ids['provider_order_id'], ids['provider_shipment_id']
        await db.commit()
    await permitted(db, intent)
    if not intent.awb:
        async def recover_awb():
            data = await checked_shipment(intent)
            if data.get('awb'):
                return dict(awb=str(data['awb']), courier=str(data.get('courier') or intent.courier))
        async def assign():
            data = await pickup_client.assign_awb(intent.provider_shipment_id, intent.courier_id)
            fields = (data.get('response') or {}).get('data') or {}
            if data.get('awb_assign_status') != 1 or not fields.get('awb_code'):
                raise PickupProviderError('unknown')
            return dict(awb=str(fields['awb_code']), courier=str(fields.get('courier_name') or intent.courier))
        assigned = await step(db, intent, 'awb', assign, recover_awb)
        intent.awb, intent.courier = assigned['awb'], assigned['courier']
        await db.commit()
    await permitted(db, intent)
    if not intent.label_url:
        async def recover_label():
            data = await checked_shipment(intent)
            if data.get('label_url'):
                await pickup_client.pdf(data['label_url'])
                return dict(label_url=data['label_url'])
        async def generate():
            data = await pickup_client.label(intent.provider_shipment_id)
            if data.get('label_created') != 1 or not data.get('label_url'):
                raise PickupProviderError('unknown')
            await pickup_client.pdf(data['label_url'])
            return dict(label_url=data['label_url'])
        label = await step(db, intent, 'label', generate, recover_label)
        intent.label_url = label['label_url']
        await db.commit()
    await permitted(db, intent)
    if not intent.pickup_date:
        async def schedule():
            data = await pickup_client.pickup(intent.provider_shipment_id)
            fields = data.get('response') or {}
            date = confirmed_pickup_date(fields.get('pickup_scheduled_date'))
            if data.get('pickup_status') != 1 or not date:
                raise PickupProviderError('unknown')
            token = fields.get('pickup_token_number')
            return dict(pickup_token=str(token) if token else None, pickup_date=date,
                evidence={'source': 'pickup_generation_response', 'pickup_status': 1})
        pickup = await step(db, intent, 'pickup', schedule, lambda: recover_pickup_schedule(intent))
        intent.pickup_token, intent.pickup_date = pickup['pickup_token'], pickup['pickup_date']
    intent.state, intent.error, intent.lease_until, intent.next_run_at = 'pickup_scheduled', None, None, now() + timedelta(minutes=10)
    if intent.order_id:
        task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == intent.order_id))
        if task:
            task.status, task.resolution_note = 'pickup_scheduled', 'Forward courier pickup confirmed; ' + intent.awb
    await db.commit()


async def process_due(limit=20):
    """Bounded scheduler worker; skips existing leases and never sweeps old orders."""
    async with async_session_maker() as db:
        ids = list(await db.scalars(select(Intent.id).where(Intent.next_run_at <= now(), Intent.state.not_in(TERMINAL),
            or_(Intent.lease_until.is_(None), Intent.lease_until < now())).order_by(Intent.next_run_at).limit(limit)))
    for identity in ids:
        async with async_session_maker() as db:
            intent = await db.scalar(select(Intent).where(Intent.id == identity, Intent.next_run_at <= now(),
                or_(Intent.lease_until.is_(None), Intent.lease_until < now())).with_for_update(skip_locked=True))
            if not intent:
                continue
            intent.lease_until, intent.next_run_at = now() + timedelta(minutes=5), now() + timedelta(minutes=5)
            previous_state = intent.state
            await db.commit()
            try:
                if intent.state in BOOKING_STATES:
                    await process_one(db, intent)
                elif intent.state in {'login_required', 'verification_queue'} and intent.otp_requested and intent.location_id:
                    await request_otp(db, intent, worker=True)
                    intent.lease_until = None
                    await db.commit()
                elif intent.state in {'verification_unknown', 'awaiting_otp', 'verification_rejected', 'login_required'}:
                    proof = await db.scalar(select(Step).where(Step.intent_id == intent.id,
                        Step.step == 'otp_verified:' + str(intent.address_digest), Step.state == 'succeeded'))
                    if intent.state == 'verification_unknown' and proof and await verified_location(intent, db):
                        intent.phone_verified, intent.state, intent.error = True, 'queued', None
                        intent.lease_until, intent.next_run_at = None, now()
                        await db.commit()
                        continue
                    if intent.otp_expires_at and intent.otp_expires_at <= now():
                        if intent.state == 'verification_unknown':
                            intent.state = 'review_required'
                            intent.error = 'Courier verification outcome is uncertain. The team must reconcile it before another code.'
                        else:
                            intent.state, intent.otp_requested, intent.otp_next_send_at = 'awaiting_otp', False, None
                    intent.lease_until = None
                    intent.next_run_at = now() + timedelta(seconds=20) if proof and intent.state == 'verification_unknown' else None
                    await db.commit()
                elif intent.provider_shipment_id and intent.awb:
                    await poll_tracking(db, intent)
                else:
                    intent.lease_until, intent.next_run_at = None, None
                    await db.commit()
            except HTTPException:
                await db.rollback()
                intent = await db.get(Intent, identity)
                intent.state, intent.error, intent.lease_until, intent.next_run_at = 'review_required', 'Order eligibility or address changed.', None, None
                await db.commit()
            except Exception as exc:
                await db.rollback()
                intent = await db.get(Intent, identity)
                state = exc.state if isinstance(exc, PickupProviderError) else 'unknown'
                if previous_state in {'pickup_scheduled', 'collected', 'in_transit', 'pickup_exception'}:
                    intent.state, intent.error, intent.lease_until = previous_state, 'Courier tracking is temporarily unavailable.', None
                    intent.next_run_at = now() + timedelta(minutes=10)
                    await db.commit()
                    continue
                intent.state = 'review_unknown' if state == 'unknown' else 'login_required' if state == 'login_required' else 'review_required'
                intent.error = {'unknown': 'Courier response is uncertain; reconciliation is required.',
                    'login_required': 'Courier account reconnection is required.', 'no_courier': 'No suitable forward courier was available within the pickup rate limit.',
                    'preferred_rate_limit': 'Preferred air couriers are serviceable but exceed the pickup rate limit. Team review is required.',
                    'no_air_courier': 'No eligible air courier is available within the pickup rate limit. Team review is required.'}.get(state, 'Courier data needs team review.')
                intent.lease_until = None
                intent.next_run_at = now() + timedelta(minutes=2) if state == 'unknown' else None
                await db.commit()


async def label_bytes(db, intent):
    if not intent.label_url:
        raise HTTPException(404, 'Courier label is not ready yet.')
    try:
        return await pickup_client.pdf(intent.label_url)
    except Exception:
        raise HTTPException(502, 'Courier label is temporarily unavailable.') from None


def tracking_state(status):
    status = re.sub(r'[^A-Z0-9]', '', str(status or '').strip().upper())
    if status == 'DELIVERED':
        return 'completed'
    if status in {'PICKEDUP', 'PICKUPCOMPLETED', 'SHIPPED'}:
        return 'collected'
    if status in {'INTRANSIT', 'OUTFORDELIVERY', 'REACHEDATDESTINATIONHUB'}:
        return 'in_transit'
    return None


async def apply_tracking(db, event, *, source='webhook'):
    if not isinstance(event, dict) or not event.get('awb'):
        return False
    intent = await db.scalar(select(Intent).where(Intent.awb == str(event['awb'])).with_for_update())
    if not intent:
        return False
    from app.services.shiprocket_pickup_tracking import record_tracking_event, sanitize_status, provider_timestamp
    from app.models.shiprocket_pickup_tracking import ShiprocketPickupTrackingEvent
    status = sanitize_status(event.get('current_status') or event.get('shipment_status'))
    if not status:
        return True
    provider_at = provider_timestamp(event.get('current_timestamp') or event.get('timestamp') or event.get('scan_date'))
    if provider_at and provider_at > now() + timedelta(minutes=5):
        provider_at = None
    latest = await db.scalar(select(ShiprocketPickupTrackingEvent.provider_at).where(
        ShiprocketPickupTrackingEvent.intent_id == intent.id, ShiprocketPickupTrackingEvent.provider_at.is_not(None))
        .order_by(ShiprocketPickupTrackingEvent.provider_at.desc()).limit(1))
    await record_tracking_event(db, intent.id, status, provider_at=provider_at, source=source)
    if provider_at and latest and provider_at < latest:
        await db.commit()
        return True
    new_state = tracking_state(status)
    ranks = {'pickup_scheduled': 0, 'collected': 1, 'in_transit': 2, 'completed': 3}
    exception = any(term in status for term in ('RTO', 'RETURN', 'EXCEPTION', 'FAILED', 'ERROR', 'CANCELLED', 'CANCELED', 'LOST', 'DAMAGED'))
    terminal_boundary = None
    if exception and intent.state == 'completed':
        # A locally recorded delivery is an upper bound on its unknown scan
        # time. Only an explicitly newer provider scan can contradict it.
        completion = await db.scalar(select(ShiprocketPickupTrackingEvent).where(
            ShiprocketPickupTrackingEvent.intent_id == intent.id,
            ShiprocketPickupTrackingEvent.status == 'DELIVERED')
            .order_by(ShiprocketPickupTrackingEvent.recorded_at.desc()).limit(1))
        terminal_boundary = (completion.provider_at or completion.recorded_at) if completion else intent.tracking_at
    newer_terminal_exception = bool(provider_at and terminal_boundary and provider_at > terminal_boundary)
    if exception and intent.state == 'completed' and not newer_terminal_exception:
        await db.commit()
        return True
    if exception and (intent.state != 'completed' or newer_terminal_exception):
        intent.state, intent.error = 'pickup_exception', 'Courier reported a collection or delivery issue. Team review is required.'
        intent.tracking_status, intent.tracking_at = status, now()
    elif new_state and ranks[new_state] < ranks.get(intent.state, -1):
        # Keep stale phase regressions in history without changing current truth.
        await db.commit()
        return True
    else:
        intent.tracking_status, intent.tracking_at = status, now()
    if new_state and ranks[new_state] >= ranks.get(intent.state, -1):
        intent.state, intent.error = new_state, None
    intent.next_run_at = None if intent.state == 'completed' else now() + timedelta(minutes=10)
    await db.commit()
    return True


async def poll_tracking(db, intent):
    data = await pickup_client.track(intent.provider_shipment_id)
    tracking = data.get('tracking_data') or {}
    rows = tracking.get('shipment_track') or []
    if isinstance(rows, list) and rows:
        row = rows[0]
        if row.get('awb_code') and str(row['awb_code']) != intent.awb:
            raise PickupProviderError('mismatch')
        await apply_tracking(db, dict(awb=intent.awb, current_status=row.get('current_status'),
            timestamp=row.get('pickup_date') if row.get('current_status') == 'PICKED UP' else None), source='poll')
    intent.lease_until = None
    intent.next_run_at = None if intent.state == 'completed' else now() + timedelta(minutes=10)
    await db.commit()
