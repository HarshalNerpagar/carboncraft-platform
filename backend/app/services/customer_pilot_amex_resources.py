"""Founder-selected original AMEX samples, shared by customer and staff sends."""
from typing import Literal

ApprovedResource = Literal[
    'order_guide', 'self_transfer', 'design_catalogue',
    'amex_centurion_sample', 'amex_forest_sample',
    'amex_platinum_sample', 'amex_satellite_sample',
]

SAMPLE_RESOURCES = {
    'amex_centurion_sample': 'sample-amex-centurion-front-back',
    'amex_forest_sample': 'sample-amex-forest-front-back',
    'amex_platinum_sample': 'sample-amex-platinum-front-back',
    'amex_satellite_sample': 'sample-amex-satellite-front-back',
}


def sample_resource(key):
    from app.services.customer_pilot_media import samples, design_payload
    sample_id = SAMPLE_RESOURCES[key]
    asset = next(a for a in samples() if a['id'] == sample_id)
    payload = design_payload(asset)
    # Public preview only; materialize uploads hash-verified original bytes.
    payload['image']['link'] = 'https://api-dashboard.carboncraft.in/uploads/' + asset['filename']
    return {**payload, '_resource': key, '_title': asset['name']}
