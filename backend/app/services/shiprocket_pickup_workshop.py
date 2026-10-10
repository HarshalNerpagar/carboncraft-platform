"""Resolve the approved destination without trusting customer-supplied branding."""
import re
from sqlalchemy import select
from app.models.brand import Brand
from app.services.shipping_service import WAREHOUSE
from app.integrations.shiprocket_pickup_client import pickup_client, PickupProviderError


async def destination(db, intent):
    brand = await db.get(Brand, intent.brand_id)
    if not brand or not brand.is_active:
        raise PickupProviderError('warehouse_unavailable')
    if brand.slug == 'carboncraft':
        return brand.slug, dict(WAREHOUSE)
    if brand.slug != 'metalexpress' or not brand.shiprocket_pickup_location:
        raise PickupProviderError('warehouse_unavailable')
    rows = await pickup_client.locations()
    matches = [row for row in rows if row.get('pickup_location', row.get('pickup_code')) == brand.shiprocket_pickup_location]
    if len(matches) != 1:
        raise PickupProviderError('warehouse_unavailable')
    row = matches[0]
    if str(row.get('phone_verified')) != '1' or str(row.get('country') or '').strip().casefold() != 'india':
        raise PickupProviderError('warehouse_unavailable')
    result = {'name': 'MetalExpress Workshop', 'address': str(row.get('address') or '').strip(),
        'address_2': str(row.get('address_2') or '').strip(), 'city': str(row.get('city') or '').strip(),
        'state': str(row.get('state') or '').strip(), 'pincode': str(row.get('pin_code') or row.get('pincode') or '').strip(),
        'country': 'India', 'phone': re.sub(r'\D', '', str(row.get('phone') or '')),
        'email': str(row.get('email') or '').strip()}
    if len(result['phone']) == 12 and result['phone'].startswith('91'):
        result['phone'] = result['phone'][2:]
    if (not all(result[key] for key in ['address', 'city', 'state', 'email'])
        or not re.fullmatch(r'[1-9][0-9]{5}', result['pincode'])
        or not re.fullmatch(r'[6-9][0-9]{9}', result['phone'])
        or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', result['email'])):
        raise PickupProviderError('warehouse_unavailable')
    return brand.slug, result
