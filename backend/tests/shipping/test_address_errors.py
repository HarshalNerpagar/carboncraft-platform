"""No database or live carrier calls: verify the pickup rejection boundary."""
from unittest.mock import AsyncMock, patch
import pytest
from fastapi import FastAPI
from httpx import AsyncClient, ASGITransport
from app.api.website.shipping import router
from app.integrations.shiprocket_client import ShiprocketAPIError

ADDRESS = dict(mode='pickup', name='Test Customer', phone='9999999999',
               email='test@example.com', address='Test showroom, Main street',
               city='Nalanda', state='Bihar', pincode='803108')

@pytest.mark.asyncio
async def test_address_rejection_is_actionable_and_does_not_create_order():
    app = FastAPI()
    app.include_router(router)
    with patch('app.services.shipping_service.shiprocket_client.add_pickup_location',
               new=AsyncMock(side_effect=ShiprocketAPIError(
                   'Address line 1 should have House no / Flat no / Road no.', error_code=422))), \
         patch('app.services.shipping_service.shiprocket_client.create_order', new=AsyncMock()) as create:
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            response = await client.post('/shipping/create', json=ADDRESS)
    assert response.status_code == 422
    assert 'house number, flat number, or road number' in response.json()['detail']
    create.assert_not_awaited()

@pytest.mark.asyncio
async def test_carrier_outage_is_not_misclassified_as_address_rejection():
    app = FastAPI()
    app.include_router(router)
    with patch('app.services.shipping_service.ShippingService.create_shipment',
               new=AsyncMock(side_effect=ShiprocketAPIError('Unavailable', error_code=503))):
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            response = await client.post('/shipping/create', json=ADDRESS)
    assert response.status_code == 502
