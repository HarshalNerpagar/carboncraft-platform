"""Minimal, idempotent carrier scan history with explicit timestamp provenance."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
import pytest
from app.core.database import async_session_maker
from app.models.shiprocket_pickup_tracking import ShiprocketPickupTrackingEvent as Event
from app.services.shiprocket_pickup_tracking import record_tracking_event, recent_tracking_events, provider_timestamp, sanitize_status
from app.api.admin.forward_pickups import status
from tests.test_shiprocket_forward_pickup_postgres import setup, ISOLATED
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Disposable shiprocket_test DB required')]


@pytest.mark.parametrize('value', ['2026-10-07T10:30:00', '07/10/2026 10:30', 'not-a-time', True, None, float('nan'), {}, datetime(2026, 10, 7, 10, 30)])
async def test_naive_invalid_or_untrusted_time_never_gets_an_invented_zone(value):
    assert provider_timestamp(value) is None


async def test_aware_iso_epoch_seconds_milliseconds_are_same_utc_event():
    aware = datetime(2026, 10, 7, 10, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    expected = datetime(2026, 10, 7, 5, tzinfo=timezone.utc)
    for value in [aware, aware.isoformat(), expected.isoformat().replace('+00:00', 'Z'), aware.timestamp(), aware.timestamp()*1000]:
        assert provider_timestamp(value) == expected


async def test_history_deduplicates_across_callback_poll_and_timestamp_formats(setup):
    timestamp = datetime(2026, 10, 7, 5, tzinfo=timezone.utc)
    async with async_session_maker() as db:
        assert await record_tracking_event(db, setup.id, 'in  transit', timestamp.isoformat(), 'webhook')
        assert not await record_tracking_event(db, setup.id, 'IN TRANSIT', timestamp.timestamp()*1000, 'poll')
        assert await record_tracking_event(db, setup.id, 'IN TRANSIT', (timestamp+timedelta(hours=1)).isoformat(), 'poll')
        await db.commit()
        assert await db.scalar(select(func.count()).select_from(Event).where(Event.intent_id == setup.id)) == 2
        history = (await recent_tracking_events(db, [setup.id]))[setup.id]
        assert len(history) == 2 and all(event['status'] == 'IN TRANSIT' for event in history)
        assert not setup.provider.calls


async def test_unknown_and_exception_labels_recorded_without_raw_payloads(setup):
    async with async_session_maker() as db:
        for label in ['PICKUP FAILED', 'RTO INITIATED', 'NEW CARRIER STATUS']:
            assert await record_tracking_event(db, setup.id, label, '2026-10-07 10:00:00', 'poll')
        await db.commit()
        history = (await recent_tracking_events(db, [setup.id]))[setup.id]
        assert [event['status'] for event in history] == ['NEW CARRIER STATUS', 'RTO INITIATED', 'PICKUP FAILED']
        assert all(event['provider_at'] is None for event in history)
        assert all(set(event) == {'status', 'provider_at', 'recorded_at', 'source'} for event in history)
        assert not setup.provider.calls


async def test_payload_contact_and_unsupported_source_do_not_get_stored(setup):
    async with async_session_maker() as db:
        for invalid in [{'status': 'DELIVERED', 'phone': '9000000001'}, 'Call 9000000001', 'See https://example.invalid', 'email@example.invalid', '<script>bad</script>', 'A'*121]:
            assert not await record_tracking_event(db, setup.id, invalid)
        with pytest.raises(ValueError):
            await record_tracking_event(db, setup.id, 'DELIVERED', source='browser')
        await db.commit()
        assert await db.scalar(select(func.count()).select_from(Event)) == 0


async def test_helper_does_not_commit_caller_transaction(setup):
    async with async_session_maker() as db:
        assert await record_tracking_event(db, setup.id, 'PICKED UP')
        await db.rollback()
    async with async_session_maker() as db:
        assert await db.scalar(select(func.count()).select_from(Event)) == 0


async def test_admin_history_is_bounded_per_intent_with_provider_and_recorded_times(setup):
    async with async_session_maker() as db:
        stamp = datetime(2026, 10, 7, 5, tzinfo=timezone.utc)
        for i in range(25):
            await record_tracking_event(db, setup.id, 'IN TRANSIT', stamp+timedelta(minutes=i))
        await db.commit()
        result = await status(order_id=None, limit=100, offset=0, bucket=None, search='', show_trials=True, db=db)
        event_rows = next(row for row in result['intents'] if row['id'] == str(setup.id))['tracking_events']
        assert len(event_rows) == 20
        assert event_rows[0]['provider_at'] == (stamp+timedelta(minutes=24)).isoformat()
        assert all(event['recorded_at'] for event in event_rows)
        assert not setup.provider.calls
