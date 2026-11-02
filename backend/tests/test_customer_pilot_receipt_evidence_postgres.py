"""Receipt extraction is evidence, never bank verification. Synthetic providers only."""
from datetime import timedelta
from uuid import UUID, uuid4
import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from PIL import Image, ImageDraw
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Message, MessageType, SenderType, Conversation
from app.models.order import Order
from app.models.payment import Payment
from app.models.customer_pilot import PilotSession
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot_collaboration as staff, customer_pilot_context as visual
from app.services import customer_pilot_receipt_evidence as receipts
from test_customer_pilot_operations_postgres import proposal
from test_customer_pilot_staff_actions_postgres import execute
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def attach(pilot, monkeypatch, tmp_path, cid, eid, *, same_bytes=None):
    monkeypatch.setattr(visual, 'UPLOADS', tmp_path)
    path = tmp_path / (uuid4().hex + '.png')
    if same_bytes:
        path.write_bytes(same_bytes)
    else:
        frame = Image.new('RGB', (600, 900), 'white')
        ImageDraw.Draw(frame).text((20, 20), 'Synthetic receipt ' + uuid4().hex, fill='black')
        frame.save(path)
    async with async_session_maker() as db:
        row = await db.get(Entry, eid)
        session = await db.get(PilotSession, row.session_id)
        message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER,
            message_type=MessageType.IMAGE, media_url='local:' + path.name, content='',
            whatsapp_message_id='synthetic-receipt-' + uuid4().hex, created_at=max(row.created_at-timedelta(milliseconds=1), session.created_at+timedelta(microseconds=1)))
        db.add(message)
        await db.flush()
        conv = await db.get(Conversation, cid)
        session = await db.get(PilotSession, row.session_id)
        row.context_digest = await staff.digest(db, conv, session, pilot.cfg)
        await db.commit()
        return message.id, path


async def read(pilot, monkeypatch, tmp_path, *, reference=None, amount=199999, same_bytes=None):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch, human=True, distinct_customer=bool(same_bytes))
    mid, path = await attach(pilot, monkeypatch, tmp_path, cid, eid, same_bytes=same_bytes)
    async with async_session_maker() as db:
        assert await receipts.queue(db, cid, actor, eid) == {'status': 'queued'}
        assert await receipts.queue(db, cid, actor, eid) == {'status': 'queued'}
        job = await staff.claim(db)
        assert job['id'] == str(eid) and len(job['images']) == 1
        # Exercise the actual bridge-to-worker attachment contract, without inference.
        worker_path = Path(__file__).resolve().parents[2] / 'customer-pilot/worker.py'
        monkeypatch.syspath_prepend(str(worker_path.parent))
        spec = importlib.util.spec_from_file_location('receipt_worker_contract', worker_path)
        worker = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = worker
        spec.loader.exec_module(worker)
        workspace = tmp_path / 'worker-images'
        workspace.mkdir(exist_ok=True)
        assert len(worker.prepare_images(job, workspace)) == 1
        assert len(job['developer_instructions']) < 2500  # No full sales context on re-read.
        reading = {'status': 'matched', 'source_message_id': str(mid), 'reference': reference,
            'observed_amount_paise': amount, 'payment_state': 'success'}
        assert await staff.complete(db, eid, job['lease_token'], reading) == {'status': 'ready'}
        evidence = (await db.get(Entry, eid)).result['receipt_evidence']
        assert evidence['image_sha256'] == job['images'][0]['sha256']
        assert not await db.scalar(select(Order.id).where(Order.conversation_id == cid))
    assert not pilot.sent
    return cid, actor, eid, mid, path


async def test_visible_reference_is_automatic_without_manual_entry(pilot, monkeypatch, tmp_path):
    reference = 'R' + uuid4().hex[:15]
    cid, actor, eid, mid, _ = await read(pilot, monkeypatch, tmp_path, reference=reference)
    await execute(cid, actor, eid, receipt_confirmed=True, reference=None)
    async with async_session_maker() as db:
        payment = await db.scalar(select(Payment).join(Order).where(Order.conversation_id == cid))
        assert payment.bank_reference == reference.upper()
        assert payment.gateway_response['reference_source'] == 'screenshot'
        assert payment.gateway_response['receipt_evidence']['source_message_id'] == str(mid)
        assert payment.verified_amount == 2000  # Reading does not silently round/overwrite the approved amount.
    assert len(pilot.sent) == 2


async def test_hidden_reference_uses_image_evidence_not_fake_utr(pilot, monkeypatch, tmp_path):
    cid, actor, eid, _, _ = await read(pilot, monkeypatch, tmp_path)
    with pytest.raises(HTTPException) as error:
        await execute(cid, actor, eid, receipt_confirmed=False)
    assert error.value.status_code == 422
    await execute(cid, actor, eid, receipt_confirmed=True)
    await execute(cid, actor, eid, receipt_confirmed=True)
    async with async_session_maker() as db:
        payment = await db.scalar(select(Payment).join(Order).where(Order.conversation_id == cid))
        assert payment.bank_reference is None
        assert payment.gateway_response['reference_source'] == 'screenshot_without_visible_reference'
        assert payment.gateway_response['receipt_evidence']['observed_amount_paise'] == 199999
        state = await staff.overview(db, cid, actor)
        assert state['owner'] == 'human'
    assert len(pilot.sent) == 2


async def test_duplicate_screenshot_other_customer_cannot_credit_again(pilot, monkeypatch, tmp_path):
    cid, actor, eid, _, path = await read(pilot, monkeypatch, tmp_path)
    await execute(cid, actor, eid, receipt_confirmed=True)
    pilot.sent.clear()
    other, actor2, eid2, _, _ = await read(pilot, monkeypatch, tmp_path, same_bytes=path.read_bytes())
    with pytest.raises(HTTPException, match='already recorded'):
        await execute(other, actor2, eid2, receipt_confirmed=True, reference=uuid4().hex)
    async with async_session_maker() as db:
        assert not await db.scalar(select(Order.id).where(Order.conversation_id == other))
    assert not pilot.sent


async def test_changed_image_is_not_the_reviewed_receipt(pilot, monkeypatch, tmp_path):
    cid, actor, eid, _, path = await read(pilot, monkeypatch, tmp_path)
    Image.new('RGB', (100, 100), 'red').save(path)
    with pytest.raises(HTTPException, match='screenshot changed'):
        await execute(cid, actor, eid, receipt_confirmed=True)
    assert not pilot.sent


@pytest.mark.parametrize('failure', ['other_source', 'ambiguous', 'not_found', 'worker_failure', 'expired'])
async def test_failed_or_ambiguous_read_preserves_task_and_cannot_verify(pilot, monkeypatch, tmp_path, failure):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch)
    mid, _ = await attach(pilot, monkeypatch, tmp_path, cid, eid)
    async with async_session_maker() as db:
        await receipts.queue(db, cid, actor, eid)
        job = await staff.claim(db)
        if failure == 'worker_failure':
            await staff.fail(db, eid, job['lease_token'], 'synthetic_read_failure')
        elif failure == 'expired':
            row = await db.get(Entry, eid)
            row.leased_until -= timedelta(minutes=5)
            await db.commit()
            state = await staff.overview(db, cid, actor)
            entry = next(e for e in state['entries'] if e['id'] == eid)
            assert entry['status'] == 'ready' and entry['result']['receipt_evidence']['status'] == 'unavailable'
            assert await receipts.queue(db, cid, actor, eid) == {'status': 'queued'}
            return
        else:
            await staff.complete(db, eid, job['lease_token'], {'status': 'matched' if failure == 'other_source' else failure,
                'source_message_id': str(uuid4()) if failure == 'other_source' else None,
                'reference': None, 'observed_amount_paise': None, 'payment_state': 'unknown'})
        row = await db.get(Entry, eid)
        assert row.status == 'ready' and row.result['action_request']['kind'] == 'create_paid_order'
        assert row.result['receipt_evidence']['status'] != 'matched'
    with pytest.raises(HTTPException):
        await execute(cid, actor, eid, receipt_confirmed=True)
    assert not pilot.sent


async def test_primary_private_turn_reads_attached_receipt(pilot, monkeypatch, tmp_path):
    cid, actor, eid, action = await proposal(pilot, monkeypatch)
    mid, _ = await attach(pilot, monkeypatch, tmp_path, cid, eid)
    async with async_session_maker() as db:
        row = await db.get(Entry, eid)
        row.status = 'queued'
        await db.commit()
        job = await staff.claim(db)
        assert str(mid) in [im['message_id'] for im in job['images']]
        from app.services.customer_pilot_prompt import DEVELOPER_BYTE_BUDGET
        assert len(job['developer_instructions'].encode()) <= DEVELOPER_BYTE_BUDGET
        assert await staff.complete(db, eid, job['lease_token'], {'answer': 'Receipt read.', 'draft': '', 'next_actions': [],
            'action_request': action, 'receipt_evidence': {'status': 'matched', 'source_message_id': str(mid),
                'reference': None, 'observed_amount_paise': 199999, 'payment_state': 'success'}}) == {'status': 'ready'}
        assert (await db.get(Entry, eid)).result['receipt_evidence']['status'] == 'matched'
    assert not pilot.sent


async def test_receipt_image_and_scan_are_scoped_to_the_conversation(pilot, monkeypatch, tmp_path):
    from test_customer_pilot_operation_contract_postgres import client_for
    from test_customer_pilot_collaboration_postgres import prepare_chat
    cid, actor, eid, _, _ = await read(pilot, monkeypatch, tmp_path)
    other, _ = await prepare_chat(pilot)
    async with await client_for(actor) as client:
        response = await client.get(f'/conversations/{cid}/mira/entries/{eid}/receipt-image')
        assert response.status_code == 200 and response.headers['content-type'] == 'image/jpeg'
        assert response.headers['cache-control'] == 'private, no-store'
        for endpoint in ('receipt-image', 'read-receipt'):
            method = client.get if endpoint == 'receipt-image' else client.post
            response = await method(f'/conversations/{other}/mira/entries/{eid}/{endpoint}')
            assert response.status_code == 404
    assert not pilot.sent
