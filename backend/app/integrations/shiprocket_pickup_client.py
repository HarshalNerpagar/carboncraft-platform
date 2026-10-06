"""One-shot forward pickup calls; no transport retry of provider mutations."""
import os
from urllib.parse import urlparse

import httpx

from app.integrations.http_pool import pooled_client
from app.integrations.shiprocket_client import SHIPROCKET_API_BASE, shiprocket_client


class PickupProviderError(Exception):
    def __init__(self, state='rejected'):
        self.state = state
        super().__init__('Courier operation requires attention')


def checked_response(response):
    try:
        data = response.json()
    except Exception:
        raise PickupProviderError('unknown') from None
    if not isinstance(data, dict):
        raise PickupProviderError('unknown')
    if response.status_code in (401, 403):
        raise PickupProviderError('login_required')
    if response.status_code >= 500:
        raise PickupProviderError('unknown')
    code = data.get('status_code', data.get('status'))
    if response.status_code >= 400 or (type(code) is int and code >= 400) or data.get('success') is False or data.get('status') is False or data.get('status') in ('error', 'failed') or data.get('errors') or data.get('error'):
        raise PickupProviderError('rejected')
    return data


class ShiprocketPickupClient:
    async def request(self, method, path, *, body=None, params=None):
        headers = await shiprocket_client._headers()
        try:
            async with pooled_client(timeout=30) as client:
                response = await client.request(method, SHIPROCKET_API_BASE + path,
                    headers=headers, json=body, params=params, timeout=30, follow_redirects=False)
                # A definitive authentication rejection precedes the effect. Only
                # this response permits one refreshed authentication attempt.
                if response.status_code == 401:
                    headers = await shiprocket_client._headers(force_refresh=True)
                    response = await client.request(method, SHIPROCKET_API_BASE + path,
                        headers=headers, json=body, params=params, timeout=30, follow_redirects=False)
        except (httpx.HTTPError, OSError):
            raise PickupProviderError('unknown') from None
        return checked_response(response)

    async def locations(self):
        data = await self.request('GET', '/settings/company/pickup')
        rows = (data.get('data') or {}).get('shipping_address') if isinstance(data.get('data'), dict) else None
        if not isinstance(rows, list):
            raise PickupProviderError('unknown')
        return rows

    async def add_location(self, payload):
        return await self.request('POST', '/settings/company/addpickup', body=payload)

    async def couriers(self, address, parcel):
        return await self.request('GET', '/courier/serviceability/', params={
            'pickup_postcode': address['pincode'], 'delivery_postcode': '422003', 'is_return': 0, 'mode': 'Air',
            'weight': parcel['weight_kg'], 'length': parcel['length_cm'], 'breadth': parcel['breadth_cm'],
            'height': parcel['height_cm'], 'cod': 0, 'declared_value': parcel['declared_value']})

    async def create_order(self, payload):
        return await self.request('POST', '/orders/create/adhoc', body=payload)

    async def find_order(self, reference):
        data = await self.request('GET', '/orders', params={'search': reference, 'per_page': 100})
        if not isinstance(data.get('data'), list):
            raise PickupProviderError('unknown')
        found = [r for r in data['data'] if str(r.get('channel_order_id')) == reference]
        if len(found) > 1:
            raise PickupProviderError('mismatch')
        return found[0] if found else None

    async def order(self, order_id):
        data = await self.request('GET', f'/orders/show/{int(order_id)}')
        if not isinstance(data.get('data'), dict):
            raise PickupProviderError('unknown')
        return data['data']

    async def shipment(self, shipment_id):
        data = await self.request('GET', f'/shipments/{int(shipment_id)}')
        if not isinstance(data.get('data'), dict):
            raise PickupProviderError('unknown')
        return data['data']

    async def assign_awb(self, shipment_id, courier_id):
        return await self.request('POST', '/courier/assign/awb', body={'shipment_id': shipment_id, 'courier_id': courier_id})

    async def label(self, shipment_id):
        return await self.request('POST', '/courier/generate/label', body={'shipment_id': [shipment_id]})

    async def pickup(self, shipment_id):
        return await self.request('POST', '/courier/generate/pickup', body={'shipment_id': [shipment_id]})

    async def track(self, shipment_id):
        return await self.request('GET', f'/courier/track/shipment/{int(shipment_id)}')

    async def otp(self, action, payload):
        base = os.getenv('SR_PICKUP_BROKER_URL', '').rstrip('/')
        token = os.getenv('SR_PICKUP_BROKER_TOKEN', '')
        if not base or not token:
            return {'state': 'login_required'}
        try:
            async with pooled_client(timeout=45) as client:
                response = await client.post(base + '/otp/' + action, json=payload,
                    headers={'Authorization': 'Bearer ' + token}, timeout=45, follow_redirects=False)
        except (httpx.HTTPError, OSError):
            return {'state': 'unknown'}
        try:
            data = checked_response(response)
        except PickupProviderError as exc:
            return {'state': exc.state}
        return {k: data[k] for k in ('state', 'verified', 'retry_after') if k in data}

    async def pdf(self, url):
        parsed = urlparse(url)
        hostname = (parsed.hostname or '').lower()
        if parsed.scheme != 'https' or parsed.username or parsed.password or parsed.port not in (None, 443) or not (
            hostname == 'shiprocket.in' or hostname.endswith('.shiprocket.in') or hostname.endswith('.shiprocket.co')
            or hostname == 'sr-generated-labels.s3.ap-south-1.amazonaws.com'
            or hostname == 'kr-multichannel.s3.ap-southeast-1.amazonaws.com'
            or hostname == 'kr-shipmultichannel.s3.ap-southeast-1.amazonaws.com'):
            raise PickupProviderError('invalid_label')
        async with pooled_client(timeout=30) as client:
            response = await client.get(url, follow_redirects=False)
        if response.status_code != 200 or len(response.content) > 5_000_000 or not response.content.startswith(b'%PDF'):
            raise PickupProviderError('invalid_label')
        return response.content


pickup_client = ShiprocketPickupClient()
