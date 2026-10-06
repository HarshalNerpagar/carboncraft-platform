"""Inbound carrier state integration; physical receipt and outbound order remain independent."""
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select, func
from app.core.database import async_session_maker
from app.models.order import Order, OrderStatus
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent
from app.models.shiprocket_pickup_tracking import ShiprocketPickupTrackingEvent as Event
from app.services import shiprocket_pickup_service as flow
from tests.test_shiprocket_forward_pickup_postgres import setup, ISOLATED
from tests.test_shiprocket_pickup_operations_postgres import customer_collection
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Disposable shiprocket_test DB required')]


def stamp(minutes=0):
    return (datetime.now(timezone.utc)-timedelta(hours=1)+timedelta(minutes=minutes)).isoformat()


async def event(db, row, status, timestamp=None, source='webhook'):
    intent = await db.get(Intent, row.intent)
    assert await flow.apply_tracking(db, {'awb': intent.awb, 'current_status': status, 'timestamp': timestamp}, source=source)
    return await db.get(Intent, row.intent)


async def test_carrier_exception_visible_and_normal_scan_recovers_without_changing_order(setup):
    row = await customer_collection(setup, state='pickup_scheduled', cards=2)
    async with async_session_maker() as db:
        intent = await event(db, row, 'PICKUP FAILED', stamp())
        assert intent.state == 'pickup_exception' and intent.tracking_status == 'PICKUP FAILED'
        assert (await db.get(Order, row.order)).status == OrderStatus.CONFIRMED
        assert intent.next_run_at is not None
        intent = await event(db, row, 'PICKED UP', stamp(1))
        assert intent.state == 'collected' and intent.error is None
        assert (await db.get(Order, row.order)).status == OrderStatus.CONFIRMED
        assert not setup.provider.calls


async def test_older_failed_scan_is_history_only_after_newer_in_transit(setup):
    row = await customer_collection(setup, state='pickup_scheduled')
    async with async_session_maker() as db:
        await event(db, row, 'IN TRANSIT', stamp(10))
        intent = await event(db, row, 'RTO INITIATED', stamp())
        assert intent.state == 'in_transit' and intent.tracking_status == 'IN TRANSIT'
        assert await db.scalar(select(func.count()).select_from(Event).where(Event.intent_id==row.intent)) == 2
        assert (await db.get(Order, row.order)).status == OrderStatus.CONFIRMED


async def test_phase_regression_and_duplicate_callbacks_cannot_reopen_delivered(setup):
    row = await customer_collection(setup, state='pickup_scheduled')
    async with async_session_maker() as db:
        delivered = stamp(10)
        await event(db, row, 'DELIVERED', delivered)
        await event(db, row, 'DELIVERED', delivered, source='poll')
        intent = await event(db, row, 'PICKED UP', stamp(11))
        assert intent.state == 'completed' and intent.tracking_status == 'DELIVERED'
        assert await db.scalar(select(func.count()).select_from(Event).where(Event.intent_id==row.intent)) == 2
        assert (await db.get(Order, row.order)).status == OrderStatus.CONFIRMED
        assert intent.next_run_at is None


async def test_terminal_exception_requires_newer_trusted_provider_time(setup):
    row = await customer_collection(setup, state='pickup_scheduled')
    async with async_session_maker() as db:
        await event(db, row, 'DELIVERED', stamp(10))
        intent = await event(db, row, 'RTO INITIATED', None)
        assert intent.state == 'completed'
        intent = await event(db, row, 'RTO INITIATED', stamp(11))
        assert intent.state == 'pickup_exception' and intent.tracking_status == 'RTO INITIATED'
        assert (await db.get(Order, row.order)).status == OrderStatus.CONFIRMED


async def test_unknown_carrier_label_updates_truth_and_history_without_inventing_phase(setup):
    row = await customer_collection(setup, state='in_transit')
    async with async_session_maker() as db:
        intent = await event(db, row, 'REACHED PROCESSING FACILITY', stamp())
        assert intent.state == 'in_transit' and intent.tracking_status == 'REACHED PROCESSING FACILITY'
        assert await db.scalar(select(func.count()).select_from(Event).where(Event.intent_id==row.intent)) == 1
        assert (await db.get(Order, row.order)).status == OrderStatus.CONFIRMED


async def test_terminal_missing_provider_time_uses_recorded_completion_upper_bound(setup):
    row = await customer_collection(setup, state='pickup_scheduled')
    async with async_session_maker() as db:
        intent = await event(db, row, 'DELIVERED', None)
        completed = await db.scalar(select(Event).where(Event.intent_id==row.intent, Event.status=='DELIVERED'))
        assert completed.provider_at is None
        older = completed.recorded_at-timedelta(minutes=20)
        intent = await event(db, row, 'RTO INITIATED', older.isoformat())
        assert intent.state == 'completed'
        # Another older exception cannot become current just because it is newer
        # than an ignored historic exception in the event journal.
        intent = await event(db, row, 'RTO IN TRANSIT', (older+timedelta(minutes=10)).isoformat())
        assert intent.state == 'completed' and intent.tracking_status == 'DELIVERED'
        intent = await event(db, row, 'RTO INITIATED', (completed.recorded_at+timedelta(minutes=1)).isoformat())
        assert intent.state == 'pickup_exception' and intent.tracking_status == 'RTO INITIATED'
        assert (await db.get(Order, row.order)).status == OrderStatus.CONFIRMED
