"""Definitive rejected provider fields remain safe, durable and admin-only."""
import json
import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app.api.admin.forward_pickups import status
from app.core.database import async_session_maker
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.integrations.shiprocket_pickup_client import PickupProviderError, checked_response
from app.services import shiprocket_pickup_service as flow
from tests.test_shiprocket_forward_pickup_postgres import setup, ISOLATED, ADDRESS
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Disposable shiprocket_test DB required')]


async def test_actual_422_step_keeps_only_safe_categories_and_public_view_has_none(setup):
    private = 'Private user 9000000001 at Private Place with private@example.invalid'
    async def rejected(payload):
        checked_response(httpx.Response(422, json={'errors': {'address': ['The address must be at least 10 characters. '+private], 'private-'+private: [private]}}))
    setup.provider.add_location = rejected
    async with async_session_maker() as db:
        intent = await db.get(Intent, setup.id)
        await flow.confirm(db, intent, ADDRESS, True)
        with pytest.raises(PickupProviderError) as caught:
            await flow.location_step(db, intent)
        assert caught.value.state == 'rejected'
        step = await db.scalar(select(Step).where(Step.intent_id==setup.id))
        assert step.state == 'rejected'
        assert step.result == {'validation': {'http_status': 422, 'fields': {'address': 'invalid_length'}}}
        public = flow.view(intent)
        assert 'validation' not in public and 'Private' not in json.dumps(public)
        result = await status(order_id=None, limit=100, offset=0, bucket=None, search='', show_trials=True, db=db)
        diagnostics = result['intents'][0]['steps'][0]['validation']
        assert diagnostics == step.result['validation']
        assert private not in json.dumps(diagnostics)
        assert not setup.provider.calls


async def test_admin_resanitizes_stored_values_and_does_not_expose_provider_echo(setup):
    async with async_session_maker() as db:
        db.add(Step(intent_id=setup.id, step='location:test', state='rejected', result={'validation': {
            'http_status': 422, 'fields': {'address': 'invalid_length', 'phone': 'Raw phone 9000000001',
                'private@example.invalid': 'invalid'}, 'raw': 'Secret private echo'}}))
        await db.commit()
        result = await status(order_id=None, limit=100, offset=0, bucket=None, search='', show_trials=True, db=db)
        assert result['intents'][0]['steps'][0]['validation'] == {'http_status': 422, 'fields': {'address': 'invalid_length'}}
        assert not setup.provider.calls
