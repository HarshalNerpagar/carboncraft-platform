"""Disposable database only. No model, provider or production mutations."""
import asyncio
import json
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, update

from app.core.database import async_session_maker
from app.models import Conversation, Customer, Message, MessageType, SenderType, SystemSettings
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot_learning as learning, customer_pilot_learning_analysis as analysis
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_learning_postgres import prepare_review, add_verified_order

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


async def prepared(pilot, monkeypatch):
    cid, actor, sid, rid, cfg, at = await prepare_review(pilot)
    monkeypatch.setattr(analysis, 'now', lambda: at)
    async with async_session_maker() as db:
        settings = await db.get(SystemSettings, 1)
        settings.customer_pilot = {**settings.customer_pilot, 'runtime_health': {'state': 'ready', 'quota': {
            'primary': {'used_percent': 10, 'window_minutes': 10080, 'resets_at': int((at + timedelta(days=7)).timestamp())}}}}
        await db.commit()
        report = await learning.run_due(db, at=at)
    return cid, actor, sid, rid, report, at


def proposal(alias='C01'):
    return {'summary': 'A bounded review found a useful improvement.',
        'findings': [{'category': 'conversation', 'case_aliases': [alias], 'diagnosis': 'Avoid repeated confirmation.',
                      'evidence': 'The customer had already asked for the request.'}],
        'lesson_candidates': [{'case_aliases': [alias], 'situation': 'Current unchanged terms are accepted.',
            'lesson': 'Retain clear customer intent.', 'stages': ['close'], 'evidence': 'The customer had already accepted.',
            'counterexample': 'Customer has changed the service.',
            'evaluation_scenario': 'Replay accepted terms with a changed-service negative example without sending.'}],
        'questions': [], 'limitations': ['Only sampled text excerpts were reviewed.']}


async def test_claim_complete_private_read_only_and_idempotent(pilot, monkeypatch):
    cid, actor, sid, rid, report, at = await prepared(pilot, monkeypatch)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        customer = await db.get(Customer, conv.customer_id)
        customer.name = 'Jane Customer'
        db.add(Message(conversation_id=cid, sender_type=SenderType.CUSTOMER, message_type=MessageType.TEXT,
            content='Jane Customer email jane@example.test phone +91 9876543210 link https://private.test/secret',
            created_at=at - timedelta(milliseconds=100)))
        await db.commit()
        before_count = await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid))
        before_revision = (await db.get(Session, sid)).revision
        job = await analysis.claim(db)
        assert job['job_kind'] == 'learning' and job['id'] == report['id']
        assert 'schema' in job and len(job['prompt']) <= 60000
        assert all(v not in job['prompt'] for v in ['Jane Customer', 'jane@', '987654', '/secret', customer.phone])
        assert await analysis.claim(db) is None
        result = proposal()
        result['summary'] = 'Jane Customer asks about price; contact jane@example.test'
        assert await analysis.complete(db, job['id'], job['lease_token'], result, job['model'], 30, {'input_tokens': 123}) == {'status': 'ready'}
        assert await analysis.complete(db, job['id'], job['lease_token'], result, job['model'], 99, {'input_tokens': 999}) == {'status': 'ready'}
        settings = await db.get(SystemSettings, 1)
        value = settings.customer_pilot['learning_review']['last_review']['analysis']
        assert len(value['attempt_usage']) == 1 and value['attempt_usage'][0]['metrics']['input_tokens'] == 123
        assert 'Jane Customer' not in json.dumps(value['result'])
        assert 'prompt' not in value and value['coverage']['cases_sampled'] == 1
        assert 'lease_token' not in analysis.public_view(value)
        assert settings.customer_pilot['runtime_health']['quota']['primary']['used_percent'] == 10
        assert await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid)) == before_count
        assert (await db.get(Session, sid)).revision == before_revision
    assert not pilot.sent


async def test_concurrent_claims_issue_only_one_background_job(pilot, monkeypatch):
    await prepared(pilot, monkeypatch)
    async def attempt():
        async with async_session_maker() as db:
            return await analysis.claim(db)
    assert sum(j is not None for j in await asyncio.gather(attempt(), attempt())) == 1


@pytest.mark.parametrize('kind', ['customer', 'staff'])
async def test_customer_and_private_work_have_priority(pilot, monkeypatch, kind):
    cid, actor, sid, rid, report, at = await prepared(pilot, monkeypatch)
    async with async_session_maker() as db:
        if kind == 'customer':
            (await db.get(Run, rid)).status = 'queued'
        else:
            db.add(Entry(session_id=sid, actor_id=actor.id, request_key=uuid4().hex, kind='draft', status='queued', content='Review now'))
        await db.commit()
        assert await analysis.claim(db) is None
        value = (await db.get(SystemSettings, 1)).customer_pilot['learning_review']['last_review']['analysis']
        assert value['reason'] == 'customer_work_pending' and not value.get('attempts')


async def test_two_bounded_attempts_invalid_output_and_lost_lease_preserve_usage(pilot, monkeypatch):
    *_, at = await prepared(pilot, monkeypatch)
    async with async_session_maker() as db:
        first = await analysis.claim(db)
        result = await analysis.complete(db, first['id'], first['lease_token'], proposal('C99'), first['model'], 7, {'input_tokens': 100})
        assert result == {'status': 'retry_wait'}
        assert await analysis.claim(db) is None
        monkeypatch.setattr(analysis, 'now', lambda: at + timedelta(minutes=6))
        second = await analysis.claim(db)
        assert second and second['lease_token'] != first['lease_token']
        with pytest.raises(HTTPException):
            await analysis.complete(db, first['id'], first['lease_token'], proposal(), first['model'], 9)
        await db.rollback()
        monkeypatch.setattr(analysis, 'now', lambda: at + timedelta(minutes=9))
        with pytest.raises(HTTPException):
            await analysis.complete(db, second['id'], second['lease_token'], proposal(), second['model'], 9)
        await db.rollback()
        assert await analysis.claim(db) is None
        value = (await db.get(SystemSettings, 1)).customer_pilot['learning_review']['last_review']['analysis']
        assert value['status'] == 'failed' and value['attempts'] == 2
        assert value['attempt_usage'][0]['metrics']['input_tokens'] == 100
        assert value['attempt_usage'][1]['outcome'] == 'lease_expired_usage_unknown'
        assert value['attempt_usage'][1]['reported'] is False
        assert await analysis.claim(db) is None


async def test_oldest_history_report_finishes_without_overwriting_new_report(pilot, monkeypatch):
    cid, actor, sid, rid, old, at = await prepared(pilot, monkeypatch)
    async with async_session_maker() as db:
        job = await analysis.claim(db)
        settings = await db.get(SystemSettings, 1)
        state = deepcopy(settings.customer_pilot['learning_review'])
        state['history'] = [state['last_review']]
        state['last_review'] = {**old, 'id': '01234567890123456789', 'window_end': (at + timedelta(seconds=1)).isoformat()}
        settings.customer_pilot = {**settings.customer_pilot, 'learning_review': state}
        await db.commit()
        assert await analysis.claim(db) is None
        await analysis.complete(db, job['id'], job['lease_token'], proposal(), job['model'], 5)
        state = (await db.get(SystemSettings, 1)).customer_pilot['learning_review']
        assert state['last_review']['id'] == '01234567890123456789'
        assert 'analysis' not in state['last_review']
        assert state['history'][0]['analysis']['status'] == 'ready'
        assert (await analysis.claim(db))['id'] == '01234567890123456789'


async def test_scope_change_cannot_complete_or_leak_prior_report(pilot, monkeypatch):
    await prepared(pilot, monkeypatch)
    async with async_session_maker() as db:
        job = await analysis.claim(db)
        settings = await db.get(SystemSettings, 1)
        settings.customer_pilot = {**settings.customer_pilot, 'channel_id': str(uuid4())}
        await db.commit()
        with pytest.raises(HTTPException):
            await analysis.complete(db, job['id'], job['lease_token'], proposal(), job['model'], 3)
        await db.rollback()
        assert await analysis.claim(db) is None


async def test_evidence_distinguishes_reviewed_send_legacy_and_preexisting_buyer(pilot, monkeypatch):
    cid, actor, sid, rid, report, at = await prepared(pilot, monkeypatch)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        await add_verified_order(db, pilot, conv.customer_id, None, at - timedelta(minutes=3))
        legacy, approved = uuid4(), uuid4()
        db.add_all([
            Message(id=legacy, conversation_id=cid, sender_type=SenderType.AI, message_type=MessageType.TEXT,
                content='Legacy qualification text', created_at=at - timedelta(seconds=9)),
            Message(id=approved, conversation_id=cid, sender_type=SenderType.AGENT, agent_id=actor.id,
                message_type=MessageType.TEXT, content='Reviewed Mira text', created_at=at - timedelta(seconds=8),
                delivered_at=at - timedelta(seconds=6), failed_at=at - timedelta(seconds=7)),
        ])
        await db.flush()
        # Binding outside the review's private-entry window still owns this send.
        db.add(Entry(session_id=sid, actor_id=actor.id, request_key=uuid4().hex, kind='draft', status='completed',
            content='Historical instruction', sent_message_id=approved, updated_at=at - timedelta(days=4)))
        await db.commit()
        job = await analysis.claim(db)
        case = json.loads(job['prompt'])['cases'][0]
        by_text = {m['text']: m for m in case['messages']}
        assert by_text['Legacy qualification text']['speaker'] == 'unattributed_automation'
        assert by_text['Reviewed Mira text']['speaker'] == 'team_reviewed_mira'
        assert by_text['Reviewed Mira text']['delivery'] == 'delivered'
        assert case['orders'][0]['paid_before_first_mira'] is True
        assert case['orders'][0]['verified_paid_in_window'] is True


async def test_no_evidence_does_not_issue_a_model_job(pilot, monkeypatch):
    cid, actor, sid, rid, report, at = await prepared(pilot, monkeypatch)
    async with async_session_maker() as db:
        await db.execute(update(Message).where(Message.conversation_id == cid).values(created_at=at - timedelta(days=4)))
        await db.execute(update(Run).where(Run.id == rid).values(created_at=at - timedelta(days=4)))
        await db.commit()
        assert await analysis.claim(db) is None
        value = (await db.get(SystemSettings, 1)).customer_pilot['learning_review']['last_review']['analysis']
        assert value['status'] == 'no_evidence' and value['attempts'] == 0


@pytest.mark.parametrize('mode', ['async_failure', 'later_delivered', 'recovered', 'historical_notice', 'benign_cancel'])
async def test_failure_sampling_preserves_historical_incidents_and_receipt_precedence(pilot, monkeypatch, mode):
    cid, actor, sid, rid, report, at = await prepared(pilot, monkeypatch)
    async with async_session_maker() as db:
        run = await db.get(Run, rid)
        if mode in {'async_failure', 'later_delivered'}:
            message = await db.scalar(select(Message).where(Message.conversation_id == cid, Message.sender_type == SenderType.AI))
            message.failed_at = at - timedelta(seconds=3)
            if mode == 'later_delivered': message.delivered_at = at - timedelta(seconds=2)
        if mode == 'recovered': run.proposal = {'_recovery': {'failures': [{'code': 'model_timeout', 'private': 'DO_NOT_COPY_ERROR_PAYLOAD'}]}}
        if mode == 'historical_notice': run.proposal = {'_source': 'failure_notice'}
        if mode == 'benign_cancel': run.status, run.error = 'cancelled', 'newer_inbound'
        await db.commit()
        job = await analysis.claim(db)
        case = json.loads(job['prompt'])['cases'][0]
        expected_failure = mode in {'async_failure', 'recovered', 'historical_notice'}
        assert ('failure' in case['categories']) is expected_failure
        assert bool(case['unreconciled_delivery_failures']) is (mode == 'async_failure')
        if mode == 'recovered':
            assert case['runtime_incidents'][0]['had_inference_recovery'] is True
            assert case['runtime_incidents'][0]['final_run_status'] == 'sent'
        if mode == 'historical_notice': assert case['runtime_incidents'][0]['historical_failure_notice'] is True
        assert 'DO_NOT_COPY_ERROR_PAYLOAD' not in job['prompt']


async def test_moved_case_cannot_publish_a_scoped_analysis(pilot, monkeypatch):
    cid, actor, sid, rid, report, at = await prepared(pilot, monkeypatch)
    async with async_session_maker() as db:
        job = await analysis.claim(db)
        settings = await db.get(SystemSettings, 1)
        settings.qualification_flow_live = {'excluded_phones': [pilot.cfg['recipient']]}
        await db.commit()
        result = await analysis.complete(db, job['id'], job['lease_token'], proposal(), job['model'], 10)
        assert result['status'] == 'retry_wait'
        value = (await db.get(SystemSettings, 1)).customer_pilot['learning_review']['last_review']['analysis']
        assert value['reason'] == 'scope_or_model_changed' and 'result' not in value
