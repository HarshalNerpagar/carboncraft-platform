"""Carrier identity and physical-receipt safeguards against a synthetic Postgres DB."""
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from test_outbound import seeded, prepare, submit, due, preflight, tracking, dispatch_absent_then
from app.core.database import async_session_maker
from app.models.dtdc import DtdcIntent, DtdcAwb
from app.models.order import Order, OrderStatus
from app.models.shipment import Shipment, ShipmentStatus
from app.integrations.dtdc_client import dtdc_client, DtdcError
from app.services.dtdc_service import process_due, now, safety, set_safety, DtdcService


async def tick():
    async with async_session_maker() as db:
        return await process_due(db)


@pytest.mark.asyncio
async def test_precise_absence_is_a_separate_durable_read_phase(seeded, monkeypatch):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'book', book)
    await preflight(i, monkeypatch)
    book.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.response is None and row.submitted_at is None
        proof = safety(row)['preflight']
        assert proof['awb'] == awb and proof['reference_not_found'] is True
        assert (await db.get(DtdcAwb, awb)).state == 'reserved'


@pytest.mark.asyncio
@pytest.mark.parametrize('error', [
    DtdcError('Reference number is not valid'),
    DtdcError('connection interrupted', uncertain=True),
    DtdcError('Unauthorized'),
    DtdcError('HTTP 500'),
])
async def test_unknown_preflight_never_permits_post_or_frees_stock(seeded, monkeypatch, error):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'book', book)
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(side_effect=error))
    await tick()
    book.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and row.submitted_at is None
        assert safety(row)['blocked'] is True
        assert (await db.get(DtdcAwb, awb)).state == 'reserved'
        with pytest.raises(HTTPException):
            await DtdcService(db).revoke(i)


@pytest.mark.asyncio
async def test_any_existing_booking_is_occupied_even_if_reference_looks_ours(seeded, monkeypatch):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'book', book)
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(return_value=tracking(i, awb)))
    await tick()
    book.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and row.submitted_at is None
        assert (await db.get(DtdcAwb, awb)).state == 'quarantined'


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['old', 'future', 'payload'])
async def test_stale_or_changed_preflight_must_read_again_before_post(seeded, monkeypatch, change):
    i, _ = await prepare(seeded)
    await submit(i)
    await preflight(i, monkeypatch)
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        proof = dict(safety(row)['preflight'])
        if change == 'old':
            proof['checked_at'] = (now() - timedelta(seconds=121)).isoformat()
        elif change == 'future':
            proof['checked_at'] = (now() + timedelta(seconds=20)).isoformat()
        else:
            row.payload = {**row.payload, 'declared_value': '4999'}
        set_safety(row, preflight=proof)
        await db.commit()
    track = AsyncMock(side_effect=DtdcError('Reference number is not valid', reference_not_found=True))
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'track', track)
    monkeypatch.setattr(dtdc_client, 'book', book)
    await tick()
    track.assert_awaited_once()
    book.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'ready_to_submit' and row.submitted_at is None


@pytest.mark.asyncio
async def test_crashed_preflight_repeats_only_read(seeded, monkeypatch):
    i, _ = await prepare(seeded)
    await submit(i)
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        row.state = 'checking_carrier'
        set_safety(row, claim_id='expired', claim_expires_at=(now() - timedelta(seconds=1)).isoformat())
        await db.commit()
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'book', book)
    await preflight(i, monkeypatch)
    book.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['cancelled', 'address'])
async def test_changed_order_is_blocked_after_preflight_before_any_post(seeded, monkeypatch, change):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    await preflight(i, monkeypatch)
    async with async_session_maker() as db:
        row = await db.get(Order, seeded[1][0])
        if change == 'cancelled':
            row.status = OrderStatus.CANCELLED
        else:
            row.shipping_pincode = '110049'
        await db.commit()
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'book', book)
    await tick()
    book.assert_not_awaited()
    async with async_session_maker() as db:
        assert (await db.get(DtdcIntent, i)).state == 'review'
        assert (await db.get(DtdcAwb, awb)).state == 'reserved'


@pytest.mark.asyncio
async def test_old_history_blocks_even_if_api_reference_was_overwritten(seeded, monkeypatch):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    await preflight(i, monkeypatch)
    record = tracking(i, awb, 'delivered', [{'type': 'delivered', 'is_otp_verified': True}])
    record['creation_date'] -= 86400000
    record['events'].append({'type': 'booked_at_hub', 'event_time': record['creation_date']})
    monkeypatch.setattr(dtdc_client, 'book', AsyncMock(return_value={'success': True, 'reference_number': awb}))
    dispatch_absent_then(monkeypatch, AsyncMock(return_value=record))
    label = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'label', label)
    await tick()
    label.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and safety(row)['blocked'] is True
        assert (await db.get(DtdcAwb, awb)).state == 'quarantined'
        order = await db.get(Order, seeded[1][0])
        assert order.status == OrderStatus.READY_TO_SHIP and order.delivered_at is None
        original = safety(row)['first_conflict']
    # A fresh response or a manual due-time change cannot clear a conflict.
    track = AsyncMock(return_value=tracking(i, awb))
    monkeypatch.setattr(dtdc_client, 'track', track)
    await due(i)
    await tick()
    track.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and safety(row)['first_conflict'] == original


@pytest.mark.asyncio
@pytest.mark.parametrize('otp', [None, False, 'true', 1])
async def test_delivery_requires_literal_current_delivery_otp(seeded, monkeypatch, otp):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    await preflight(i, monkeypatch)
    record = tracking(i, awb, 'delivered', [
        {'type': 'pickup_completed', 'is_otp_verified': True},
        {'type': 'out_for_delivery'}, {'type': 'delivered', 'is_otp_verified': otp}])
    record['origin_details'] = {'pincode': '422003'}
    record['destination_details'] = {'pincode': '500032'}
    monkeypatch.setattr(dtdc_client, 'book', AsyncMock(return_value={'success': True, 'reference_number': awb}))
    dispatch_absent_then(monkeypatch, AsyncMock(return_value=record))
    monkeypatch.setattr(dtdc_client, 'label', AsyncMock(return_value=b'%PDF-test'))
    await tick()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        order = await db.get(Order, seeded[1][0])
        shipment = await db.get(Shipment, row.shipment_id)
        assert row.state == 'booked' and row.next_run_at is not None
        assert order.status == OrderStatus.SHIPPED and order.delivered_at is None
        assert shipment.status == ShipmentStatus.OUT_FOR_DELIVERY
        assert (await DtdcService(db).summary(row))['evidence']['delivery_reported'] is True
        assert (await DtdcService(db).summary(row))['evidence']['delivery_otp_verified'] is False


@pytest.mark.asyncio
@pytest.mark.parametrize('route_present', [False, True])
async def test_delivery_otp_proof_alone_does_not_prove_destination(seeded, monkeypatch, route_present):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    await preflight(i, monkeypatch)
    record = tracking(i, awb, 'delivered', [
        {'type': 'out_for_delivery'}, {'type': 'delivered', 'is_otp_verified': True}])
    if route_present:
        record['origin_details'] = {'pincode': '422003'}
        record['destination_details'] = {'pincode': '500032'}
    monkeypatch.setattr(dtdc_client, 'book', AsyncMock(return_value={'success': True, 'reference_number': awb}))
    dispatch_absent_then(monkeypatch, AsyncMock(return_value=record))
    monkeypatch.setattr(dtdc_client, 'label', AsyncMock(return_value=b'%PDF-test'))
    await tick()
    await tick()  # label preparation has a separate claim
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        order = await db.get(Order, seeded[1][0])
        shipment = await db.get(Shipment, row.shipment_id)
        assert order.status == (OrderStatus.DELIVERED if route_present else OrderStatus.SHIPPED)
        assert shipment.status == (ShipmentStatus.DELIVERED if route_present else ShipmentStatus.OUT_FOR_DELIVERY)
        assert bool(order.delivered_at) is route_present
        assert (row.next_run_at is None) is route_present


@pytest.mark.asyncio
async def test_live_lease_blocks_a_second_worker_even_if_due_time_is_forced(seeded, monkeypatch):
    i, _ = await prepare(seeded)
    await submit(i)
    started, release = asyncio.Event(), asyncio.Event()
    async def waiting_track(_):
        started.set()
        await release.wait()
        raise DtdcError('Reference number is not valid', reference_not_found=True)
    track = AsyncMock(side_effect=waiting_track)
    monkeypatch.setattr(dtdc_client, 'track', track)
    first = asyncio.create_task(tick())
    await asyncio.wait_for(started.wait(), timeout=5)
    await due(i)
    assert await tick() is True
    assert track.await_count == 1
    release.set()
    await asyncio.wait_for(first, timeout=5)
    async with async_session_maker() as db:
        assert (await db.get(DtdcIntent, i)).state == 'ready_to_submit'


@pytest.mark.asyncio
async def test_expired_worker_cannot_project_after_another_claim(seeded, monkeypatch):
    i, _ = await prepare(seeded)
    await submit(i)
    started, release = asyncio.Event(), asyncio.Event()
    async def waiting_track(_):
        started.set()
        await release.wait()
        raise DtdcError('Reference number is not valid', reference_not_found=True)
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(side_effect=waiting_track))
    first = asyncio.create_task(tick())
    await asyncio.wait_for(started.wait(), timeout=5)
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        row.state = 'review'
        set_safety(row, claim_id='newer-owner', claim_expires_at=(now() + timedelta(minutes=3)).isoformat())
        await db.commit()
    release.set()
    await asyncio.wait_for(first, timeout=5)
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and 'preflight' not in safety(row)
        assert row.submitted_at is None


@pytest.mark.asyncio
async def test_stale_post_acceptance_cannot_overwrite_a_new_claim(seeded, monkeypatch):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    await preflight(i, monkeypatch)
    started, release = asyncio.Event(), asyncio.Event()
    async def waiting_book(_):
        started.set()
        await release.wait()
        return {'success': True, 'reference_number': awb}
    book = AsyncMock(side_effect=waiting_book)
    track = AsyncMock(return_value=tracking(i, awb))
    monkeypatch.setattr(dtdc_client, 'book', book)
    dispatch_absent_then(monkeypatch, track)
    first = asyncio.create_task(tick())
    await asyncio.wait_for(started.wait(), timeout=5)
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'submitting' and row.submitted_at is not None
        row.state = 'uncertain'
        set_safety(row, claim_id='newer-owner', claim_expires_at=(now() + timedelta(minutes=3)).isoformat())
        await db.commit()
    release.set()
    await asyncio.wait_for(first, timeout=5)
    book.assert_awaited_once()
    track.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'uncertain' and row.response is None and not row.label_ready
        assert (await db.get(Order, seeded[1][0])).tracking_number is None


@pytest.mark.asyncio
async def test_conflict_detected_during_label_download_cannot_cache_or_unblock_label(seeded, monkeypatch):
    from app.services.dtdc_service import block_booking
    i, _ = await prepare(seeded)
    awb = await submit(i)
    await preflight(i, monkeypatch)
    started, release = asyncio.Event(), asyncio.Event()
    async def waiting_label(_):
        started.set()
        await release.wait()
        return b'%PDF-do-not-cache'
    monkeypatch.setattr(dtdc_client, 'book', AsyncMock(return_value={'success': True, 'reference_number': awb}))
    dispatch_absent_then(monkeypatch, AsyncMock(return_value=tracking(i, awb)))
    monkeypatch.setattr(dtdc_client, 'label', AsyncMock(side_effect=waiting_label))
    await tick()  # fresh acceptance and reconciliation; PDF has its own lease
    first = asyncio.create_task(tick())
    await asyncio.wait_for(started.wait(), timeout=5)
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        stock = await db.get(DtdcAwb, awb)
        shipment = await db.get(Shipment, row.shipment_id)
        block_booking(row, stock, shipment, 'Conflicting operational route confirmed')
        await db.commit()
    release.set()
    await asyncio.wait_for(first, timeout=5)
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and not row.label_ready
        assert safety(row)['blocked'] is True and row.next_run_at is None
        assert (await db.get(DtdcAwb, awb)).state == 'quarantined'


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['cancelled', 'expired_proof'])
async def test_dispatch_rechecks_after_committed_submitting_marker(seeded, monkeypatch, change):
    from app.services import dtdc_service as service
    i, _ = await prepare(seeded)
    await submit(i)
    await preflight(i, monkeypatch)
    original = service.owned_claim
    checks = 0
    async def changed_on_second_claim(*args):
        nonlocal checks
        result = await original(*args)
        checks += 1
        if result and result[0].state == 'submitting':
            row, order, stock, shipment = result
            if change == 'cancelled':
                order.status = OrderStatus.CANCELLED
            else:
                proof = dict(safety(row)['preflight'])
                proof['checked_at'] = (now() - timedelta(seconds=121)).isoformat()
                set_safety(row, preflight=proof)
        return result
    monkeypatch.setattr(service, 'owned_claim', changed_on_second_claim)
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'book', book)
    await tick()
    book.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and row.response is None
        assert any(e['event'] == 'dispatch_aborted' for e in safety(row)['audit'])


@pytest.mark.asyncio
@pytest.mark.parametrize('occupied_reference', ['105', 'current'])
async def test_external_booking_after_first_check_blocks_final_dispatch(seeded, monkeypatch, occupied_reference):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    await preflight(i, monkeypatch)
    record = tracking(i, awb)
    if occupied_reference != 'current':
        record['customer_reference_number'] = occupied_reference
    # Even a matching overwritten reference is an existing booking, not absence.
    track = AsyncMock(return_value=record)
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'track', track)
    monkeypatch.setattr(dtdc_client, 'book', book)
    await tick()
    track.assert_awaited_once()
    book.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and row.submitted_at is None and row.response is None
        assert (await db.get(DtdcAwb, awb)).state == 'quarantined'


@pytest.mark.asyncio
@pytest.mark.parametrize('error', [DtdcError('timeout', uncertain=True), DtdcError('Reference number is not valid')])
async def test_unknown_final_check_never_permits_dispatch(seeded, monkeypatch, error):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    await preflight(i, monkeypatch)
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(side_effect=error))
    monkeypatch.setattr(dtdc_client, 'book', book)
    await tick()
    book.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and row.submitted_at is None
        assert (await db.get(DtdcAwb, awb)).state == 'reserved'


@pytest.mark.asyncio
async def test_label_download_uses_its_own_claim_after_initial_dispatch(seeded, monkeypatch):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    book = AsyncMock(return_value={'success': True, 'reference_number': awb})
    label = AsyncMock(return_value=b'%PDF-separate-claim')
    monkeypatch.setattr(dtdc_client, 'book', book)
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(return_value=tracking(i, awb)))
    monkeypatch.setattr(dtdc_client, 'label', label)
    await preflight(i, monkeypatch)
    await tick()
    label.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        original_claim = safety(row)['claim_id']
        assert row.state == 'booked' and row.next_run_at is not None and not row.label_ready
    await tick()
    book.assert_awaited_once()
    label.assert_awaited_once()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.label_ready and safety(row)['claim_id'] != original_claim


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['state', 'account', 'service'])
async def test_shared_docket_ownership_is_rechecked_after_final_carrier_read(seeded, monkeypatch, change):
    i, _ = await prepare(seeded)
    awb = await submit(i)
    await preflight(i, monkeypatch)
    async def local_ownership_changed(_):
        async with async_session_maker() as db:
            stock = await db.get(DtdcAwb, awb)
            if change == 'state':
                stock.state = 'remora_reserved'
            elif change == 'account':
                stock.customer_code = 'OTHER-ACCOUNT'
            else:
                stock.service_code = 'B2C SMART EXPRESS'
            await db.commit()
        raise DtdcError('Reference number is not valid', reference_not_found=True)
    book = AsyncMock()
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(side_effect=local_ownership_changed))
    monkeypatch.setattr(dtdc_client, 'book', book)
    await tick()
    book.assert_not_awaited()
    async with async_session_maker() as db:
        row = await db.get(DtdcIntent, i)
        assert row.state == 'review' and row.response is None
        assert row.submitted_at is None
        if change == 'state':
            assert (await db.get(DtdcAwb, awb)).state == 'remora_reserved'
