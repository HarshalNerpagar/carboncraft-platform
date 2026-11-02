"""Learning work cannot enter customer reply or action completion routes."""
import sys
from types import ModuleType
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from app.api import customer_pilot as api
from app.services import customer_pilot_collaboration as staff, customer_pilot_usage as usage


@pytest.fixture
def learning_bridge(monkeypatch):
    module = ModuleType('app.services.customer_pilot_learning_analysis')
    module.claim = AsyncMock(return_value={'id': 'a' * 20, 'job_kind': 'learning'})
    module.complete = AsyncMock(return_value={'status': 'ready'})
    module.fail = AsyncMock(return_value={'status': 'retry_wait'})
    monkeypatch.setitem(sys.modules, module.__name__, module)
    import app.services
    monkeypatch.setattr(app.services, 'customer_pilot_learning_analysis', module, raising=False)
    from app.services import order_payment_proofs as proofs
    monkeypatch.setattr(proofs, 'claim', AsyncMock(return_value=None))  # payment proofs are claimed before customer turns
    monkeypatch.setattr(api.pilot, 'claim', AsyncMock(return_value=None))
    monkeypatch.setattr(staff, 'claim', AsyncMock(return_value=None))
    monkeypatch.setattr(usage, 'issue_attempt', AsyncMock(side_effect=lambda db, job, **kwargs: job))
    return module


@pytest.mark.asyncio
@pytest.mark.parametrize('priority', ['customer', 'staff', 'learning'])
async def test_learning_claim_is_last_and_does_not_create_customer_attempt(learning_bridge, priority):
    if priority == 'customer':
        api.pilot.claim.return_value = {'id': 'customer'}
    if priority == 'staff':
        staff.claim.return_value = {'id': 'staff'}
    result = await api.claim(db=object())
    if priority == 'learning':
        assert result['job']['job_kind'] == 'learning'
        usage.issue_attempt.assert_not_awaited()
    else:
        assert result['job']['id'] == priority
        learning_bridge.claim.assert_not_awaited()
    if priority == 'customer':
        staff.claim.assert_not_awaited()


@pytest.mark.asyncio
async def test_learning_result_metrics_exclude_arbitrary_text(learning_bridge):
    body = api.Completion(lease_token='b' * 64, proposal={'summary': 'Findings'}, model='gpt-6-astra',
        latency_ms=100, metrics={'input_tokens': 123, 'secret': 'PRIVATE', 'cached_input_tokens': 20})
    db = object()
    assert await api.complete_learning('a' * 20, body, db) == {'status': 'ready'}
    assert learning_bridge.complete.call_args.args[-1] == {'input_tokens': 123, 'cached_input_tokens': 20}
    learning_bridge.fail.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('bad_id', ['../../jobs/a', 'a' * 21, 'G' * 20])
async def test_learning_completion_identifier_is_not_an_action_id(learning_bridge, bad_id):
    body = api.Completion(lease_token='b' * 64, proposal={}, model='gpt-6-astra', latency_ms=1)
    with pytest.raises(HTTPException) as exc:
        await api.complete_learning(bad_id, body, object())
    assert exc.value.status_code == 404
    learning_bridge.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_learning_failure_and_oversize_result_have_separate_contract(learning_bridge):
    db = object()
    body = api.Failure(lease_token='b' * 64, error_code='model_timeout', metrics={'input_tokens': 12, 'prompt': 'PRIVATE'})
    assert await api.fail_learning('a' * 20, body, db) == {'status': 'retry_wait'}
    assert learning_bridge.fail.call_args.args[-1] == {'input_tokens': 12}
    big = api.Completion(lease_token='b' * 64, proposal={'text': 'x' * 64001}, model='gpt-6-astra', latency_ms=1)
    with pytest.raises(HTTPException) as exc:
        await api.complete_learning('a' * 20, big, db)
    assert exc.value.status_code == 413
    learning_bridge.complete.assert_not_awaited()
