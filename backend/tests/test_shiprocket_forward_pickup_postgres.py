"""Durable forward pickup workflow on an isolated PG database; fake providers only."""
import asyncio
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select, text

from app.core.database import Base, async_session_maker, engine
from app.models import Brand
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step, ShiprocketOtpReservation as Reservation
from app.services import shiprocket_pickup_service as flow
from app.integrations.shiprocket_pickup_client import PickupProviderError, checked_response

ISOLATED = (engine.url.database or '').endswith('shiprocket_test')
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Disposable shiprocket_test DB required')]
ADDRESS = dict(name='Synthetic Test', phone='9000000001', email='test@example.invalid', address='12 Test Road',
    landmark='Near synthetic landmark', city='Chandigarh', state='Chandigarh', pincode='160036')


class Provider:
    def __init__(self):
        self.rows, self.calls, self.orders = [], [], []
        self.send_state, self.verify_state = 'awaiting_code', 'verified'
        self.unknown_step = None
        self.auto_pickup = False
        self.auto_pickup_date = '07-Oct-2026'
        self.pickup_no_token = False
        self.shipment_fields = dict(id=654, order_id=321, sr_courier_id=7, status=2)

    async def locations(self):
        return self.rows

    async def add_location(self, payload):
        self.calls.append('location')
        self.rows.append(payload | {'id': 123, 'phone_verified': 0})
        if self.unknown_step == 'location':
            raise PickupProviderError('unknown')
        return {'success': True}

    async def otp(self, action, payload):
        self.calls.append('otp_' + action)
        if action == 'verify' and self.verify_state == 'verified':
            self.rows[0]['phone_verified'] = 1
        return {'state': self.send_state if action in {'request', 'resend'} else self.verify_state,
            'verified': action == 'verify' and self.verify_state == 'verified'}

    async def couriers(self, *args):
        return {'data': {'available_courier_companies': [dict(courier_company_id=7, courier_name='Synthetic Fast', mode=1,
            rate=120, estimated_delivery_days='3', pickup_availability='1')]}}

    async def create_order(self, payload):
        self.calls.append('order')
        self.orders.append(dict(id=321, channel_order_id=payload['order_id'], pickup_location=payload['pickup_location'], shipments=[{'id': 654}]))
        if self.unknown_step == 'order':
            raise PickupProviderError('unknown')
        return {'order_id': 321, 'shipment_id': 654}

    async def find_order(self, ref):
        return self.orders[0] if self.orders else None

    async def shipment(self, *args):
        return self.shipment_fields

    async def order(self, *args):
        return self.orders[0] | {'status': 'PICKUP SCHEDULED' if self.shipment_fields.get('status') == 3 else 'AWB ASSIGNED',
            'shipments': dict(id=654, order_id=321, awb=self.shipment_fields.get('awb'), courier_id=7,
                status='PICKUP GENERATED' if self.shipment_fields.get('status') == 3 else 'AWB ASSIGNED',
                pickup_scheduled_date=self.shipment_fields.get('pickup_scheduled_date'))}

    async def assign_awb(self, *args):
        self.calls.append('awb')
        self.shipment_fields['awb'] = 'SYNTHETIC-AWB'
        if self.auto_pickup:
            self.shipment_fields.update(status=3, pickup_token_number=None,
                pickup_generated_date='2026-10-06 23:12:28', pickup_scheduled_date=self.auto_pickup_date)
        if self.unknown_step == 'awb':
            raise PickupProviderError('unknown')
        return {'awb_assign_status': 1, 'response': {'data': {'awb_code': 'SYNTHETIC-AWB'}}}

    async def label(self, *args):
        self.calls.append('label')
        self.shipment_fields['label_url'] = 'https://shiprocket.in/synthetic.pdf'
        return {'label_created': 1, 'label_url': self.shipment_fields['label_url']}

    async def pickup(self, *args):
        self.calls.append('pickup')
        self.shipment_fields.update(status=3, pickup_token_number='synthetic-confirmed', pickup_scheduled_date='2026-10-08 12:00:00')
        if self.pickup_no_token:
            self.shipment_fields['pickup_token_number'] = None
        if self.unknown_step == 'pickup':
            raise PickupProviderError('unknown')
        return {'pickup_status': 1, 'response': self.shipment_fields}

    async def pdf(self, *args):
        return b'%PDF-synthetic'

    async def track(self, *args):
        return {'tracking_data': {'shipment_track': [{'awb_code': 'SYNTHETIC-AWB', 'current_status': 'IN TRANSIT'}]}}


@pytest_asyncio.fixture
async def setup(monkeypatch):
    assert ISOLATED
    await engine.dispose()
    monkeypatch.setenv('SR_FORWARD_PICKUP_TRIAL_ENABLED', 'true')
    monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED', 'false')
    async with engine.begin() as conn:
        await conn.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
        await conn.execute(text('DROP TABLE IF EXISTS shiprocket_pickup_tracking_events, shiprocket_pickup_receipts, shiprocket_pickup_steps, shiprocket_pickup_otp_reservations, shiprocket_pickup_intents CASCADE'))
        await conn.run_sync(Base.metadata.create_all)
    provider = Provider()
    monkeypatch.setattr(flow, 'pickup_client', provider)
    async with async_session_maker() as db:
        brand = await db.scalar(select(Brand).where(Brand.slug == 'carboncraft'))
        if not brand:
            brand = Brand(id=uuid4(), slug='carboncraft', name='Synthetic CarbonCraft')
            db.add(brand)
            await db.commit()
        intent = await flow.create_trial(db, brand.id)
        await db.commit()
        state = SimpleNamespace(id=intent.id, brand=brand.id, provider=provider)
    yield state
    await engine.dispose()


async def ready(setup, *, verified=False):
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.confirm(db, intent, ADDRESS, True)
        await flow.process_one(db, intent, auto_verify=False)
        assert intent.state == 'awaiting_otp'
        if verified:
            setup.provider.rows[0]['phone_verified'] = 1
            intent.phone_verified = True
            intent.state = 'queued'
            await db.commit()
        return intent.id


async def test_trial_is_order_independent_and_reused(setup):
    async with async_session_maker() as db:
        intent = await flow.create_trial(db, setup.brand)
        assert intent.id == setup.id and intent.order_id is None
        assert flow.view(intent)['can_confirm']
        assert not flow.view(intent)['can_verify_otp']
        assert not setup.provider.calls
        assert (await flow.resolve_token(db, flow.token_for(intent))).id == intent.id
        with pytest.raises(HTTPException):
            await flow.resolve_token(db, str(uuid4()) + '.' + flow.token_for(intent).split('.')[1])


async def test_fresh_trial_after_booking_preserves_collection_and_reuses_new_draft(setup):
    await ready(setup, verified=True)
    async with async_session_maker() as db:
        old = await db.get(Intent, setup.id)
        await flow.process_one(db, old)
        assert old.state == 'pickup_scheduled'
        original = (old.provider_order_id, old.awb, old.pickup_date, old.next_run_at)
    calls = list(setup.provider.calls)

    async def create():
        async with async_session_maker() as db:
            intent = await flow.create_trial(db, setup.brand)
            await db.commit()
            return intent.id

    identities = await asyncio.gather(*(create() for _ in range(10)))
    assert len(set(identities)) == 1 and identities[0] != setup.id
    async with async_session_maker() as db:
        old = await db.get(Intent, setup.id)
        new = await db.get(Intent, identities[0])
        assert old.state == 'pickup_scheduled'
        assert (old.provider_order_id, old.awb, old.pickup_date, old.next_run_at) == original
        assert new.state == 'awaiting_confirmation' and new.address is None
        assert new.provider_order_id is None and new.awb is None and new.next_run_at is None
    assert setup.provider.calls == calls


async def test_ready_confirmation_automatically_requests_one_courier_code(setup):
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.confirm(db, intent, ADDRESS, True)
    await asyncio.gather(*(flow.process_due() for _ in range(10)))
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        assert intent.state == 'awaiting_otp' and flow.view(intent)['can_verify_otp']
    assert setup.provider.calls.count('location') == 1
    assert setup.provider.calls.count('otp_request') == 1


async def test_address_confirmation_doubleclick_and_otp_workflow(setup):
    await ready(setup)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.confirm(db, intent, ADDRESS, True)
        assert setup.provider.calls == ['location']
        assert not flow.view(intent)['can_verify_otp']
        await flow.request_otp(db, intent)
        assert flow.view(intent)['can_verify_otp']
        assert flow.view(intent)['retry_after'] > 0
        with pytest.raises(HTTPException) as error:
            await flow.request_otp(db, intent)
        assert error.value.status_code == 429
        await db.rollback()
        intent = await db.get(Intent, setup.id)
        await flow.verify_otp(db, intent, '123456')
        assert intent.phone_verified and intent.state == 'queued'
        await flow.process_one(db, intent)
        assert intent.state == 'pickup_scheduled' and intent.pickup_token and intent.label_url and intent.awb
        assert setup.provider.calls.count('order') == 1
        rows = list(await db.scalars(select(Step).where(Step.intent_id == intent.id)))
        assert '123456' not in str([r.result for r in rows])
        await flow.process_one(db, intent)
        assert setup.provider.calls.count('pickup') == 1


@pytest.mark.parametrize('step_name', ['location', 'order', 'awb', 'pickup'])
async def test_lost_provider_response_reconciles_without_duplicate(setup, step_name):
    setup.provider.unknown_step = step_name
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.confirm(db, intent, ADDRESS, True)
        if step_name == 'location':
            with pytest.raises(PickupProviderError):
                await flow.process_one(db, intent)
            await flow.process_one(db, intent)
            assert setup.provider.calls.count('location') == 1
            return
        await flow.process_one(db, intent)
        setup.provider.rows[0]['phone_verified'] = 1
        intent.state, intent.phone_verified = 'queued', True
        await db.commit()
        with pytest.raises(PickupProviderError):
            await flow.process_one(db, intent)
        await flow.process_one(db, intent)
        assert intent.state == 'pickup_scheduled'
        assert setup.provider.calls.count(step_name) == 1


async def test_missing_reconciliation_blocks_replay(setup):
    await ready(setup, verified=True)
    setup.provider.unknown_step = 'order'
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        with pytest.raises(PickupProviderError):
            await flow.process_one(db, intent)
        setup.provider.orders.clear()
        with pytest.raises(PickupProviderError):
            await flow.process_one(db, intent)
        assert setup.provider.calls.count('order') == 1


async def test_account_challenge_serialization_and_expiry(setup):
    await ready(setup)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        reservation = await db.get(Reservation, 'shiprocket')
        assert reservation.intent_id == intent.id
        other = Intent(id=uuid4(), brand_id=setup.brand, purpose='order', state='awaiting_otp', address=ADDRESS,
            address_digest=flow.digest(ADDRESS), parcel=flow.DEFAULT_PARCEL, provider_reference='CCP-other', location_id=123)
        db.add(other)
        await db.flush()
        # Reservation concurrency itself is independent of order eligibility.
        original = flow.permitted
        flow.permitted = lambda *a: asyncio.sleep(0)
        try:
            await flow.request_otp(db, other)
            assert other.state == 'verification_queue'
        finally:
            flow.permitted = original
        assert setup.provider.calls.count('otp_request') == 1
        reservation.expires_at = flow.now() - timedelta(seconds=1)
        await db.commit()
        with pytest.raises(HTTPException):
            await flow.verify_otp(db, intent, '123456')


async def test_wrong_code_and_mutation_address_change_are_blocked(setup):
    await ready(setup)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        setup.provider.verify_state = 'rejected'
        for _ in range(5):
            await flow.verify_otp(db, intent, '123456')
        assert not flow.view(intent)['can_verify_otp'] and not flow.view(intent)['can_request_otp']
        with pytest.raises(HTTPException):
            await flow.verify_otp(db, intent, '123456')
        assert setup.provider.calls.count('otp_verify') == 5
        with pytest.raises(HTTPException):
            await flow.confirm(db, intent, ADDRESS | {'address': '34 Changed Road'}, True)


async def test_tracking_is_inbound_only_and_monotonic(setup):
    await ready(setup, verified=True)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.process_one(db, intent)
        assert await flow.apply_tracking(db, {'awb': intent.awb, 'current_status': 'DELIVERED'})
        assert intent.state == 'completed'
        await flow.apply_tracking(db, {'awb': intent.awb, 'current_status': 'IN TRANSIT'})
        assert intent.state == 'completed'
        assert not await flow.apply_tracking(db, {'awb': 'another-shipment', 'current_status': 'DELIVERED'})


async def test_paid_rollout_is_off_without_cutover(setup, monkeypatch):
    order = SimpleNamespace(created_at=flow.now())
    assert not flow.order_enabled(order)
    monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED', 'true')
    assert not flow.order_enabled(order)
    monkeypatch.setenv('SR_FORWARD_PICKUP_PRODUCTION_SINCE', (flow.now() + timedelta(minutes=1)).isoformat())
    assert not flow.order_enabled(order)


async def test_http_success_application_error_is_rejected():
    for data in ({'status': 400}, {'success': False}, {'errors': ['synthetic']}):
        with pytest.raises(PickupProviderError):
            checked_response(SimpleNamespace(status_code=200, json=lambda: data))


async def test_courier_policy_prefers_speed_under_cap():
    rows = [dict(courier_company_id=1, courier_name='Slow', mode=1, rate=99, estimated_delivery_days='5'),
        dict(courier_company_id=2, courier_name='Fast', mode=1, rate=150, estimated_delivery_days='2'),
        dict(courier_company_id=3, courier_name='India Post', mode=1, rate=70, estimated_delivery_days='1'),
        dict(courier_company_id=4, courier_name='Costly', mode=1, rate=450, estimated_delivery_days='1')]
    assert flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)['courier_id'] == 2
    for row in rows:
        row['pickup_availability'] = '0'
    assert flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)['courier_id'] == 2


def preferred_courier_options():
    return [
        dict(courier_company_id=1, courier_name='DTDC Surface', mode=0, is_surface=True, rate=120, estimated_delivery_days='5', rating=1),
        dict(courier_company_id=2, courier_name='DTDC Air 500gm', mode=1, is_surface=False, rate=180, estimated_delivery_days='3', rating=1),
        dict(courier_company_id=3, courier_name='Delhivery Air', mode=1, is_surface=False, rate=110, estimated_delivery_days='2', rating=4),
        dict(courier_company_id=4, courier_name='Blue Dart Air', mode=1, is_surface=False, rate=240, estimated_delivery_days='1', rating=5),
        dict(courier_company_id=5, courier_name='Other Fast Courier', mode=1, rate=80, estimated_delivery_days='1', rating=5),
    ]


@pytest.mark.parametrize('available_ids,chosen', [({1, 2, 3, 4, 5}, 2), ({3, 4, 5}, 3), ({4, 5}, 4), ({5}, 5)])
async def test_founder_carrier_priority_precedes_speed_price_and_rating(available_ids, chosen):
    rows = [row for row in preferred_courier_options() if row['courier_company_id'] in available_ids]
    assert flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)['courier_id'] == chosen


@pytest.mark.parametrize('flag,value', [('blocked', True), ('is_available', '0'), ('is_return', 1)])
async def test_unavailable_or_reverse_dtdc_falls_back_to_delhivery(flag, value):
    rows = preferred_courier_options()
    for row in rows[:2]:
        row[flag] = value
    assert flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)['courier_id'] == 3


async def test_preferred_couriers_over_budget_pause_instead_of_using_other_carriers():
    rows = preferred_courier_options()
    for row in rows[:4]:
        row['rate'] = 450
    with pytest.raises(PickupProviderError) as error:
        flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)
    assert error.value.state == 'preferred_rate_limit'
    rows[2]['rate'] = 110
    assert flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)['courier_id'] == 3


async def test_speed_ties_within_dtdc_choose_lower_rate():
    rows = preferred_courier_options()
    rows[0].update(courier_name='DTDC Air 1kg', mode=1, is_surface=False, estimated_delivery_days='3')
    assert flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)['courier_id'] == 1


@pytest.mark.parametrize('name', ['Blue Dart Air', 'BLUEDART Air', 'Blue-Dart Air'])
async def test_blue_dart_name_variants_precede_other_fast_couriers(name):
    rows = [preferred_courier_options()[3] | {'courier_name': name}, preferred_courier_options()[4]]
    assert flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)['courier_id'] == 4


@pytest.mark.parametrize('changes', [
    {'mode': 0}, {'mode': 'Surface'}, {'mode': None}, {'mode': True},
    {'is_surface': True}, {'is_surface': '1'}, {'is_surface': 1.0},
    {'courier_name': 'DTDC Surface', 'mode': 1},
])
async def test_surface_unknown_or_conflicting_mode_cannot_win_by_brand_price_or_speed(changes):
    rows = preferred_courier_options()
    candidate = rows[1] | {'rate': 50, 'estimated_delivery_days': '1'} | changes
    assert flow.choose_courier({'data': {'available_courier_companies': [candidate, rows[2]]}}, 400)['courier_id'] == 3


async def test_surface_only_route_pauses_instead_of_booking():
    rows = [row | {'mode': 0, 'is_surface': True} for row in preferred_courier_options()]
    with pytest.raises(PickupProviderError) as error:
        flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)
    assert error.value.state == 'no_air_courier'


async def test_only_surface_preferred_services_do_not_block_another_air_courier():
    rows = preferred_courier_options()
    rows = [row | {'mode': 0, 'is_surface': True, 'rate': 450} for row in rows[:4]] + rows[4:]
    assert flow.choose_courier({'data': {'available_courier_companies': rows}}, 400)['courier_id'] == 5


async def test_serviceability_query_requests_air_forward_route(monkeypatch):
    from app.integrations.shiprocket_pickup_client import ShiprocketPickupClient
    provider = ShiprocketPickupClient()
    recorded = {}
    async def request(method, path, *, params):
        recorded.update(params)
        return {'data': {'available_courier_companies': []}}
    monkeypatch.setattr(provider, 'request', request)
    await provider.couriers(ADDRESS, flow.DEFAULT_PARCEL)
    assert recorded['mode'] == 'Air' and recorded['is_return'] == 0
    assert recorded['pickup_postcode'] == ADDRESS['pincode'] and recorded['delivery_postcode'] == '422003'


async def test_concurrent_confirm_and_worker_claims_do_not_duplicate(setup):
    async def confirm():
        async with async_session_maker() as db:
            intent = await db.get(Intent, setup.id)
            await flow.confirm(db, intent, ADDRESS, True)
    await asyncio.gather(*(confirm() for _ in range(30)))
    await asyncio.gather(*(flow.process_due() for _ in range(10)))
    assert setup.provider.calls.count('location') == 1
    assert setup.provider.calls.count('otp_request') == 1


async def test_unknown_otp_does_not_repeat_send_or_release_uncertain_slot_on_expiry(setup):
    await ready(setup)
    setup.provider.send_state = 'unknown'
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        assert intent.state == 'verification_unknown'
        assert not flow.view(intent)['can_verify_otp']
        with pytest.raises(HTTPException):
            await flow.request_otp(db, intent)
        assert setup.provider.calls.count('otp_request') == 1
        intent.otp_expires_at = flow.now() - timedelta(seconds=1)
        intent.next_run_at = flow.now() - timedelta(seconds=1)
        await db.commit()
    await flow.process_due()
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        assert intent.state == 'review_required'
        assert not flow.view(intent)['can_request_otp']
        assert not flow.view(intent)['can_verify_otp']


async def test_positive_request_activation_accepts_broker_verified_state(setup):
    await ready(setup)
    async def activated(action, payload):
        setup.provider.rows[0]['phone_verified'] = 1
        return {'state': 'verified', 'verified': True}
    setup.provider.otp = activated
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        assert intent.phone_verified and intent.state == 'queued'
        assert not flow.view(intent)['can_request_otp']


async def test_definitive_broker_exhaustion_is_not_an_unknown_result(setup):
    await ready(setup)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        setup.provider.verify_state = 'attempts_exhausted'
        await flow.verify_otp(db, intent, '123456')
        assert intent.state == 'verification_rejected' and intent.otp_guesses == 5
        assert not flow.view(intent)['can_verify_otp']
        assert not flow.view(intent)['can_request_otp']


async def test_pre_send_copy_and_malformed_courier_row_do_not_claim_success(setup):
    await ready(setup)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        assert 'sent to' not in flow.view(intent)['message'].lower()
    good = dict(courier_company_id=7, courier_name='Synthetic Fast', mode=1, rate=120, estimated_delivery_days='3', pickup_availability='0')
    chosen = flow.choose_courier({'data': {'available_courier_companies': [good | {'rate': None}, good | {'rate': 'NaN'}, good]}}, 400)
    assert chosen['courier_id'] == 7


async def test_otp_authentication_recovers_only_after_explicit_request(setup):
    await ready(setup)
    setup.provider.send_state = 'login_required'
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        assert intent.state == 'login_required'
        intent.next_run_at = flow.now() - timedelta(seconds=1)
        await db.commit()
    setup.provider.send_state = 'awaiting_code'
    await flow.process_due()
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        assert intent.state == 'awaiting_otp' and flow.view(intent)['can_verify_otp']
    assert setup.provider.calls.count('otp_request') == 2


async def test_resend_keeps_challenge_and_expiry_and_commits_nonce(setup):
    await ready(setup)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        reservation = await db.get(Reservation, 'shiprocket')
        challenge, expires = reservation.challenge_id, reservation.expires_at
        reservation.last_sent_at = flow.now() - timedelta(seconds=61)
        await db.commit()
        await flow.request_otp(db, intent)
        assert reservation.challenge_id == challenge and reservation.expires_at == expires
        assert setup.provider.calls.count('otp_request') == 1
        assert setup.provider.calls.count('otp_resend') == 1
        row = await db.scalar(select(Step).where(Step.intent_id == intent.id, Step.step.like('otp_resend:%')))
        assert row.state == 'succeeded' and row.result['resend_id']


async def test_verification_success_requires_exact_verified_location(setup):
    await ready(setup)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        async def response(action, payload):
            return {'state': 'verified', 'verified': True}
        setup.provider.otp = response
        await flow.verify_otp(db, intent, '123456')
        assert not intent.phone_verified and intent.state == 'verification_unknown'
        assert not setup.provider.orders


async def test_verified_broker_proof_recovers_api_delay_without_another_code(setup):
    await ready(setup)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        async def response(action, payload):
            return {'state': 'verified', 'verified': True}
        setup.provider.otp = response
        await flow.verify_otp(db, intent, '123456')
        assert not intent.phone_verified and intent.state == 'verification_unknown'
        setup.provider.rows[0]['phone_verified'] = 1
        intent.next_run_at = flow.now() - timedelta(seconds=1)
        await db.commit()
    await flow.process_due()
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        assert intent.phone_verified and intent.state == 'queued'
        assert not setup.provider.orders
    assert setup.provider.calls.count('otp_request') == 1


async def test_verify_auth_expiry_preserves_challenge_without_replaying_code(setup):
    await ready(setup)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        setup.provider.verify_state = 'login_required'
        await flow.verify_otp(db, intent, '123456')
        assert intent.state == 'login_required'
        assert not flow.view(intent)['can_verify_otp']
        reservation = await db.get(Reservation, 'shiprocket')
        assert reservation.state == 'awaiting_code'
        intent.next_run_at = flow.now() - timedelta(seconds=1)
        await db.commit()
    await flow.process_due()
    assert setup.provider.calls.count('otp_verify') == 1
    assert setup.provider.calls.count('otp_request') == 1


async def test_auto_scheduled_pickup_without_token_is_adopted_before_post(setup):
    await ready(setup, verified=True)
    setup.provider.auto_pickup = True
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.process_one(db, intent)
        assert intent.state == 'pickup_scheduled' and intent.pickup_date == '07-Oct-2026'
        assert intent.pickup_token is None
        row = await db.scalar(select(Step).where(Step.intent_id == intent.id, Step.step == 'pickup'))
        assert row.state == 'succeeded' and row.result['evidence']['source'] == 'provider_order_and_shipment'
        assert setup.provider.calls.count('pickup') == 0
        await flow.process_one(db, intent)
        assert setup.provider.calls.count('pickup') == 0


async def test_rejected_pickup_step_recovers_only_from_readonly_schedule_proof(setup):
    await ready(setup, verified=True)
    setup.provider.auto_pickup = True
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.process_one(db, intent)
        row = await db.scalar(select(Step).where(Step.intent_id == intent.id, Step.step == 'pickup'))
        row.state, row.result = 'rejected', None
        intent.state, intent.pickup_date = 'review_required', None
        await db.commit()
        await flow.process_one(db, intent)
        assert row.state == 'succeeded' and intent.state == 'pickup_scheduled'
        assert intent.pickup_token is None and setup.provider.calls.count('pickup') == 0


async def test_positive_pickup_response_can_legitimately_omit_token(setup):
    await ready(setup, verified=True)
    setup.provider.pickup_no_token = True
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.process_one(db, intent)
        assert intent.state == 'pickup_scheduled' and intent.pickup_token is None and intent.pickup_date
        await flow.process_one(db, intent)
    assert setup.provider.calls.count('pickup') == 1


@pytest.mark.parametrize('status', [3, 4])
async def test_generated_or_queued_pickup_without_date_never_reposts(setup, status):
    await ready(setup, verified=True)
    setup.provider.auto_pickup, setup.provider.auto_pickup_date = True, None
    original = setup.provider.assign_awb
    async def assign(*args):
        result = await original(*args)
        setup.provider.shipment_fields['status'] = status
        return result
    setup.provider.assign_awb = assign
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        for _ in range(2):
            with pytest.raises(PickupProviderError) as error:
                await flow.process_one(db, intent)
            assert error.value.state == 'unknown'
        assert intent.pickup_date is None and intent.pickup_token is None
    assert setup.provider.calls.count('pickup') == 0


@pytest.mark.parametrize('field', ['order_id', 'reference', 'shipment_id', 'shipment_order_id', 'awb', 'courier', 'status', 'date'])
async def test_pickup_readonly_proof_requires_identity_and_confirmed_schedule(setup, field):
    await ready(setup, verified=True)
    setup.provider.auto_pickup = True
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.process_one(db, intent)
        original = setup.provider.order
        async def order(*args):
            row = await original(*args)
            if field == 'order_id': row['id'] = 999
            elif field == 'reference': row['channel_order_id'] = 'another-booking'
            elif field == 'shipment_id': row['shipments']['id'] = 999
            elif field == 'shipment_order_id': row['shipments']['order_id'] = 999
            elif field == 'awb': row['shipments']['awb'] = 'another-awb'
            elif field == 'courier': row['shipments']['courier_id'] = 999
            elif field == 'status': row['status'] = 'AWB ASSIGNED'
            elif field == 'date': row['shipments']['pickup_scheduled_date'] = 'not-a-date'
            return row
        setup.provider.order = order
        with pytest.raises(PickupProviderError):
            await flow.recover_pickup_schedule(intent)
    assert setup.provider.calls.count('pickup') == 0


@pytest.mark.parametrize('missing', ['awb', 'nested_shipment'])
async def test_pickup_readback_lag_is_unknown_without_new_mutation(setup, missing):
    await ready(setup, verified=True)
    setup.provider.auto_pickup = True
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.process_one(db, intent)
        if missing == 'awb':
            setup.provider.shipment_fields['awb'] = None
        else:
            original = setup.provider.order
            async def order(*args):
                return (await original(*args)) | {'shipments': None}
            setup.provider.order = order
        with pytest.raises(PickupProviderError) as error:
            await flow.recover_pickup_schedule(intent)
        assert error.value.state == 'unknown'
    assert setup.provider.calls.count('pickup') == 0


# ---------------------------------------------------------------- a broker slot stuck on an uncertain verification

def answer_with(setup, response, status=None):
    async def otp(action, payload):
        setup.provider.calls.append('otp_' + action)
        return dict(response)
    async def otp_status():
        setup.provider.calls.append('otp_status')
        return dict(status or {})
    setup.provider.otp, setup.provider.otp_status = otp, otp_status


@pytest.mark.parametrize('response,status', [
    ({'state': 'reconcile_required', 'verified': False, 'retry_after': 0}, None),
    # A broker without that answer reports the stuck slot as busy with no wait; its health says why.
    ({'state': 'busy', 'verified': False, 'retry_after': 0}, {'state': 'login_required', 'blocked_unknown': True})])
async def test_a_stuck_broker_slot_stops_the_retry_loop_with_a_clear_state(setup, response, status):
    await ready(setup)
    answer_with(setup, response, status)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        assert (intent.state, intent.otp_requested, intent.next_run_at, intent.error) == ('login_required', False, None, flow.BROKER_BLOCKED)
        reservation = await db.scalar(select(Reservation))
        assert reservation.state == 'reconcile_required' and reservation.last_sent_at is None
        view = flow.view(intent)
        assert view['error'] == flow.BROKER_BLOCKED and not view['can_verify_otp']
        intent.next_run_at = flow.now() - timedelta(seconds=1)  # even if something schedules it again
        await db.commit()
    calls = list(setup.provider.calls)
    await flow.process_due()
    assert setup.provider.calls == calls  # no silent retry, no code
    async with async_session_maker() as db:
        assert (await db.get(Intent, setup.id)).state == 'login_required'


@pytest.mark.parametrize('response,status', [
    ({'state': 'busy', 'verified': False, 'retry_after': 40}, {'blocked_unknown': True}),   # a real wait
    ({'state': 'busy', 'verified': False, 'retry_after': 0}, {'blocked_unknown': False}),  # not stuck
    ({'state': 'busy', 'verified': False, 'retry_after': 0}, {})])                        # health unknown
async def test_an_ordinary_busy_broker_still_queues_and_retries(setup, response, status):
    await ready(setup)
    answer_with(setup, response, status)
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.request_otp(db, intent)
        assert intent.state == 'verification_queue' and intent.otp_requested and intent.next_run_at
        assert intent.error != flow.BROKER_BLOCKED
    assert setup.provider.calls.count('otp_status') == (0 if response['retry_after'] else 1)


async def test_a_stuck_broker_slot_raises_one_owed_item_for_the_founder_on_the_order_chat(setup, monkeypatch):
    from app.services import customer_pilot_tasks as tasks
    created = []
    async def record_order_task(db, order_id, **fields):
        created.append((order_id, fields))
        return object()
    monkeypatch.setattr(tasks, 'record_order_task', record_order_task)
    order_id = uuid4()
    intent = SimpleNamespace(id=uuid4(), order_id=order_id)
    async with async_session_maker() as db:
        await flow.broker_blocked(db, intent)
    ((oid, fields),) = created
    assert oid == order_id and fields['kind'] == 'pickup' and fields['owner'] == 'founder'
    assert fields['title'].startswith('Courier pickup blocked: ') and 'Nothing was sent to the customer' in fields['summary']
    async with async_session_maker() as db:
        await flow.broker_blocked(db, SimpleNamespace(id=uuid4(), order_id=None))  # a trial has no chat: log only
    assert len(created) == 1
