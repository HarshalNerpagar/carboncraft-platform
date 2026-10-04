"""Release compatibility, real legacy PostgreSQL enum upgrade and HTTP review contract."""
import importlib.util
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.core.database import async_session_maker, engine
from app.core.schema_compatibility import enum_drift, assert_compatible
from app.models.order import Order, CardType
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services.customer_pilot_review_contract import VERSION
from test_customer_pilot_operations_postgres import proposal
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def test_upgrade_from_production_enum_and_all_card_types(pilot):
    # Reproduce the actual old database type, not metadata.create_all's newer one.
    schema = 'upgrade_' + uuid4().hex
    path = Path(__file__).resolve().parents[1] / 'alembic/versions/20261004_pilot_operations_nfc.py'
    spec = importlib.util.spec_from_file_location('nfc_upgrade', path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == 'pilot_handback_001'
    values = ', '.join("'" + c.value + "'" for c in CardType if c != CardType.NFC)
    try:
        async with engine.begin() as db:
            await db.execute(text(f'CREATE SCHEMA {schema}'))
            await db.execute(text(f'SET LOCAL search_path TO {schema}'))
            await db.execute(text(f'CREATE TYPE cardtype AS ENUM ({values})'))
            await db.execute(text('CREATE TABLE orders (card_type cardtype NOT NULL)'))
            issues = await enum_drift(db)
            assert next(i for i in issues if (i['table'], i['column']) == ('orders', 'card_type'))['missing_values'] == ['nfc']
        async with engine.connect() as db:
            await db.execute(text(f'SET LOCAL search_path TO {schema}'))
            with pytest.raises(Exception, match='invalid input value for enum cardtype'):
                await db.execute(text("INSERT INTO orders VALUES ('nfc')"))
            await db.rollback()
        for _ in range(2):  # Safe if already applied; no rewrite of customer data.
            async with engine.begin() as db:
                await db.execute(text(f'SET LOCAL search_path TO {schema}'))
                def upgrade(connection):
                    with Operations.context(MigrationContext.configure(connection)):
                        migration.upgrade()
                await db.run_sync(upgrade)
        async with engine.begin() as db:
            await db.execute(text(f'SET LOCAL search_path TO {schema}'))
            for card in CardType:
                await db.execute(text('INSERT INTO orders VALUES (CAST(:card AS cardtype))'), {'card': card.value})
            assert len(list(await db.scalars(text('SELECT card_type FROM orders')))) == len(CardType)
            assert not [i for i in await enum_drift(db) if (i['table'], i['column']) == ('orders', 'card_type')]
        async with async_session_maker() as db:
            await assert_compatible(db)
    finally:
        async with engine.begin() as db:
            await db.execute(text(f'DROP SCHEMA IF EXISTS {schema} CASCADE'))


async def client_for(actor):
    from app.api.admin.customer_pilot_collaboration import router
    from app.api.deps import require_agent_or_admin
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_agent_or_admin] = lambda: actor
    return AsyncClient(transport=ASGITransport(app=app), base_url='http://isolated.test')


@pytest.mark.parametrize('version', ['', '1', '2', 'broken', '999'])
async def test_old_or_unknown_client_cannot_mislabel_or_execute(pilot, monkeypatch, version):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch)
    async with await client_for(actor) as client:
        headers = {'X-Mira-Review-Version': version}
        path = f'/conversations/{cid}/mira'
        response = await client.get(path, headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data['review_contract']['compatible'] is False
        entry = next(e for e in data['entries'] if e['id'] == str(eid))
        assert 'action_preview' not in entry['result'] and 'Reload' in entry['result']['answer']
        response = await client.post(f'{path}/entries/{eid}/execute', json={}, headers=headers)
        assert response.status_code == 409 and 'Reload' in response.json()['detail']
    async with async_session_maker() as db:
        assert not await db.scalar(select(Order.id).where(Order.conversation_id == cid))
        assert (await db.get(Entry, eid)).status == 'ready'
    assert not pilot.sent


@pytest.mark.parametrize('failure', ['missing_token', 'wrong_token', 'different_entry', 'changed_terms', 'no_attestation', 'no_reference'])
async def test_review_validation_precedes_order_mutations(pilot, monkeypatch, failure):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch)
    from app.services import customer_pilot_operations as operations
    async def must_not_apply(*args, **kwargs):
        pytest.fail('Invalid review must be rejected before any order mutation')
    monkeypatch.setattr(operations, 'apply', must_not_apply)
    async with await client_for(actor) as client:
        headers = {'X-Mira-Review-Version': str(VERSION)}
        path = f'/conversations/{cid}/mira'
        data = (await client.get(path, headers=headers)).json()
        token = next(e for e in data['entries'] if e['id'] == str(eid))['result']['review_token']
        if failure in {'changed_terms', 'different_entry'}:
            async with async_session_maker() as db:
                row = await db.get(Entry, eid)
                if failure == 'changed_terms':
                    row.result = {**row.result, 'action_preview': {**row.result['action_preview'], 'amount_inr': '2500'}}
                else:
                    from app.services.customer_pilot_review_contract import review_token
                    token = review_token(uuid4(), row.result)
                await db.commit()
        response = await client.post(f'{path}/entries/{eid}/execute', headers=headers, json={
            'review_token': None if failure == 'missing_token' else 'bad' if failure == 'wrong_token' else token,
            'receipt_confirmed': failure != 'no_attestation',
            'reference': None if failure == 'no_reference' else uuid4().hex})
        assert response.status_code == (422 if failure.startswith('no_') else 409)
    assert not pilot.sent


async def test_full_http_review_executes_once_and_keeps_human_hold(pilot, monkeypatch):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch, human=True)
    async with await client_for(actor) as client:
        headers = {'X-Mira-Review-Version': str(VERSION)}
        path = f'/conversations/{cid}/mira'
        data = (await client.get(path, headers=headers)).json()
        entry = next(e for e in data['entries'] if e['id'] == str(eid))
        assert entry['result']['action_preview']['kind'] == 'create_paid_order'
        body = {'review_token': entry['result']['review_token'], 'receipt_confirmed': True, 'reference': uuid4().hex}
        for _ in range(2):
            response = await client.post(f'{path}/entries/{eid}/execute', headers=headers, json=body)
            assert response.status_code == 200, response.text
            assert response.json()['status'] == 'completed'
        state = (await client.get(path, headers=headers)).json()
        assert state['owner'] == 'human' and state['status'] == 'paused'
    async with async_session_maker() as db:
        order = (await db.scalars(select(Order).where(Order.conversation_id == cid))).one()
        assert order.card_type == CardType.NFC and order.advance_paid == 2000 and order.balance_due == 4999
    assert [p['type'] for p in pilot.sent] == ['text', 'template']
