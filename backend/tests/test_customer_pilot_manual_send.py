"""No provider calls: manual dispatch attempts remain exactly one on timeout."""
from unittest.mock import AsyncMock
import pytest
import httpx
from tenacity import retry, stop_after_attempt, wait_none

from app.services import customer_pilot_manual_send as manual
from app.integrations.whatsapp_client import WhatsAppAPIError


@pytest.mark.asyncio
async def test_reserved_send_does_not_repeat_network_timeout():
    class Client:
        calls = 0

        @retry(stop=stop_after_attempt(3), wait=wait_none())
        async def send_text_message(self, **kwargs):
            self.calls += 1
            raise httpx.ReadTimeout('Synthetic provider timeout')
    client = Client()
    with pytest.raises(httpx.ReadTimeout):
        await manual.provider_call(client, 'send_text_message', reserved=True, to='synthetic', message='test')
    assert client.calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('attempted,error,outcome', [
    (False, httpx.ReadTimeout('upload'), 'failed'),
    (True, httpx.ReadTimeout('send'), 'unknown'),
    (True, WhatsAppAPIError('rejected', error_code=131047), 'failed'),
    (True, WhatsAppAPIError('server failure'), 'unknown'),
    (True, RuntimeError('missing provider identity'), 'unknown'),
])
async def test_manual_failure_distinguishes_upload_from_ambiguous_send(monkeypatch, attempted, error, outcome):
    finish = AsyncMock()
    db = AsyncMock()
    monkeypatch.setattr(manual, 'finish', finish)
    await manual.failed(db, 'conversation', 'reservation', attempted=attempted, error=error)
    finish.assert_awaited_once_with(db, 'conversation', 'reservation', outcome)
    db.commit.assert_awaited_once()
