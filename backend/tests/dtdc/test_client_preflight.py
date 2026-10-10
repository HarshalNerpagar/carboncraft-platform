"""Absence must be proved by the carrier's exact response, not error text."""
import pytest
from unittest.mock import AsyncMock
import httpx

from app.core.config import settings
from app.integrations.dtdc_client import DtdcClient, DtdcError, exact_reference_not_found

ABSENT = {'error': {'code': 'WRONG_INPUT', 'message': 'Reference number is not valid'}}


@pytest.mark.parametrize('status,data,expected', [
    (400, ABSENT, True),
    (200, ABSENT, False), (401, ABSENT, False), (403, ABSENT, False),
    (429, ABSENT, False), (500, ABSENT, False),
    (400, {'error': {'message': 'Reference number is not valid'}}, False),
    (400, {'error': {'code': 'OTHER', 'message': 'Reference number is not valid'}}, False),
    (400, {'error': {'code': 'WRONG_INPUT', 'message': 'Reference number is not valid.'}}, False),
    (400, {'error': 'Reference number is not valid'}, False),
    (400, [], False), (400, None, False),
])
def test_only_exact_carrier_tracking_absence_permits_preflight(status, data, expected):
    assert exact_reference_not_found(status, data) is expected


@pytest.mark.asyncio
@pytest.mark.parametrize('method,path,expected', [('GET', '/track', True),
    ('POST', '/upload/softdata/v2', False), ('GET', '/shippinglabel/stream', False)])
async def test_absence_flag_is_specific_to_readonly_tracking(monkeypatch, method, path, expected):
    monkeypatch.setattr(settings, 'dtdc_api_key', 'synthetic-key')
    response = httpx.Response(400, json=ABSENT)
    http = AsyncMock()
    http.request.return_value = response
    http.__aenter__.return_value = http
    monkeypatch.setattr('app.integrations.dtdc_client.pooled_client', lambda **kwargs: http)
    with pytest.raises(DtdcError) as caught:
        await DtdcClient().request(method, path, awb='7X123456789')
    assert caught.value.reference_not_found is expected
    assert http.request.await_count == 1


@pytest.mark.asyncio
async def test_transport_failure_never_establishes_absence(monkeypatch):
    monkeypatch.setattr(settings, 'dtdc_api_key', 'synthetic-key')
    http = AsyncMock()
    http.request.side_effect = httpx.ReadTimeout('synthetic timeout')
    http.__aenter__.return_value = http
    monkeypatch.setattr('app.integrations.dtdc_client.pooled_client', lambda **kwargs: http)
    with pytest.raises(DtdcError) as caught:
        await DtdcClient().track('7X123456789')
    assert caught.value.uncertain and not caught.value.reference_not_found
    assert http.request.await_count == 1
