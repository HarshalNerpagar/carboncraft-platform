"""Reference transport and usable staff-priced drafts; no live provider calls."""
import base64
import io
import json
from uuid import UUID, uuid4
import pytest
from PIL import Image
from sqlalchemy import select
from app.core.database import async_session_maker
from app.models import Message, MessageType
from app.models.customer_pilot import PilotSession
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot_collaboration as staff, customer_pilot_staff_designs as designs
from app.services import customer_pilot_context as visual, customer_pilot_media as media
from app.services.customer_pilot_design_context import PrivateDesignRequest, resolve_references
from app.services.customer_pilot_staff_prices import StaffPrice, resolve
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def test_actual_reference_reaches_worker_at_native_resolution(pilot, monkeypatch, tmp_path):
    cid, actor = await prepare_chat(pilot)
    pilot.cfg['design_generation_enabled'] = True
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    monkeypatch.setattr(visual, 'UPLOADS', tmp_path)
    Image.new('RGB', (2300, 1400), 'white').save(tmp_path / 'art.png')
    async with async_session_maker() as db:
        m = await db.scalar(select(Message).where(Message.conversation_id == cid))
        m.message_type, m.media_url = MessageType.IMAGE, 'local:art.png'
        await db.commit()
        await staff.create(db, cid, actor, 'draft', 'Convert the provided design to engraving artwork.', uuid4().hex)
        job = await staff.claim(db)
        assert str(m.id) in job['prompt']
        assert [i['message_id'] for i in job['images']] == [str(m.id)]
        assert (await db.get(Entry, UUID(job['id']))).result['_design_reference_ids'] == [str(m.id)]
        reply = {'answer': 'Preparing artwork.', 'draft': '', 'next_actions': [], 'design_request': {
            'brief': 'Preserve the source design as black-on-white marking artwork.', 'finish_id': 'CC-BLANK-03',
            'output_kind': 'engraving_artwork', 'reference_message_ids': [str(m.id)], 'reference_preview_ids': []}}
        assert (await staff.complete(db, UUID(job['id']), job['lease_token'], reply))['status'] == 'queued'
        image_job = await designs.claim(db)
        assert image_job['output_kind'] == 'engraving_artwork'
        ref = image_job['references'][0]
        assert ref['source_id'] == str(m.id) and ref['width'] == 2300
        with Image.open(io.BytesIO(base64.b64decode(ref['base64']))) as im:
            assert im.size == (2300, 1400)
    assert not pilot.sent


async def test_cross_chat_reference_and_missing_engraving_source_rejected(pilot):
    cid, actor = await prepare_chat(pilot)
    other = await pilot.conversation()
    await pilot.incoming(other, 'another customer')
    async with async_session_maker() as db:
        from app.models import Conversation
        conv = await db.get(Conversation, cid)
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == cid))
        other_message = await db.scalar(select(Message).where(Message.conversation_id == other))
        request = PrivateDesignRequest(brief='Convert supplied source faithfully.', finish_id='CC-BLANK-03',
            output_kind='engraving_artwork', reference_message_ids=[other_message.id])
        with pytest.raises(ValueError): await resolve_references(db, conv, session, request)
        with pytest.raises(ValueError): PrivateDesignRequest(brief='Convert supplied source faithfully.',
            finish_id='CC-BLANK-03', output_kind='engraving_artwork')


async def test_staff_approved_custom_prices_create_sendable_draft(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        approved = await staff.create(db, cid, actor, 'draft', 'For this design: 3,999 self-transfer and 4,499 full service.', uuid4().hex)
        first = await staff.claim(db)
        await staff.complete(db, UUID(first['id']), first['lease_token'], {'answer': 'Prices noted.', 'draft': '', 'next_actions': []})
        current = await staff.create(db, cid, actor, 'draft', 'Draft those prices for the customer.', uuid4().hex)
        job = await staff.claim(db)
        assert approved['id'] in job['prompt']
        result = await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'Ready to review and send.', 'draft': 'Self-transfer: {{staff_price_a}}\nFull service: {{staff_price_b}}',
            'next_actions': [], 'staff_prices': [
                {'slot': 'staff_price_a', 'amount_inr': '3999', 'source_entry_id': approved['id']},
                {'slot': 'staff_price_b', 'amount_inr': '4499', 'source_entry_id': approved['id']}]})
        assert result['status'] == 'ready'
        row = await db.get(Entry, UUID(current['id']))
        assert row.result['draft'] == 'Self-transfer: ₹3,999\nFull service: ₹4,499'
        assert len(row.result['price_evidence']) == 2
        assert not pilot.sent
        await staff.send(db, cid, actor, row.id, row.result['draft'])
        await staff.send(db, cid, actor, row.id, row.result['draft'])
        assert len(pilot.sent) == 1


async def test_price_evidence_cannot_come_from_another_chat_or_ai_answer(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        source = await staff.create(db, cid, actor, 'draft', 'Use 3,999 for this customer.', uuid4().hex)
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == cid))
        term = StaffPrice(slot='staff_price_a', amount_inr='4499', source_entry_id=source['id'])
        with pytest.raises(ValueError): await resolve(db, session, [term])
        term.amount_inr = '3999'
        session.id = uuid4()  # Detached test identity, never committed.
        with db.no_autoflush:
            with pytest.raises(ValueError): await resolve(db, session, [term])
        await db.rollback()


async def test_reference_changed_after_preparation_is_not_silently_used(pilot, monkeypatch, tmp_path):
    cid, actor = await prepare_chat(pilot)
    pilot.cfg['design_generation_enabled'] = True
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    monkeypatch.setattr(visual, 'UPLOADS', tmp_path)
    Image.new('RGB', (800, 600), 'white').save(tmp_path / 'source.png')
    async with async_session_maker() as db:
        message = await db.scalar(select(Message).where(Message.conversation_id == cid))
        message.message_type, message.media_url = MessageType.IMAGE, 'local:source.png'
        await db.commit()
        await staff.create(db, cid, actor, 'draft', 'Convert this source to engraving artwork.', uuid4().hex)
        job = await staff.claim(db)
        await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer': 'Preparing.', 'draft': '', 'next_actions': [],
            'design_request': {'brief': 'Convert the exact supplied source.', 'finish_id': 'CC-BLANK-03',
                'output_kind': 'engraving_artwork', 'reference_message_ids': [str(message.id)], 'reference_preview_ids': []}})
        Image.new('RGB', (800, 600), 'red').save(tmp_path / 'source.png')
        assert await designs.claim(db) is None
        row = await db.get(Entry, UUID(job['id']), populate_existing=True)
        assert row.status == 'failed' and row.result['error'] == 'design_reference_unavailable'
    assert not pilot.sent
