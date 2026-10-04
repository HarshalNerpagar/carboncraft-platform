"""Private preparation survives normal conversation activity; effects stay reviewed."""
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from app.core.database import async_session_maker
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot_collaboration as staff
from test_customer_pilot_collaboration_postgres import prepare_chat, ready
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


async def test_exact_reported_rs_dot_price_prepares_without_fake_calculation(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        request = await staff.create(db, cid, actor, 'draft',
            'custmer can able to use same card after expiry only they have to tranfer the new card chip to the Metal\nor we can help with it on addition Rs.1000 cost', uuid4().hex)
        job = await staff.claim(db)
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'Drafted using your instruction.', 'draft': 'We can help transfer the new chip for {{staff_price_a}}.',
            'next_actions': [], 'staff_prices': [{'slot': 'staff_price_a', 'amount_inr': '1000',
                'source_entry_id': request['id'], 'calculation': None}]}) == {'status': 'ready'}
        row = await db.get(Entry, UUID(request['id']))
        assert row.result['draft'].endswith('₹1,000.')
        assert row.result['price_evidence'][0]['calculation'] is None
    assert not pilot.sent


async def test_queued_request_reads_fresh_context_and_keeps_catalogue_after_new_reply(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        request = await staff.create(db, cid, actor, 'draft', 'Send the entire catalogue.', uuid4().hex)
    await pilot.incoming(cid, 'Also what happens after expiry?')
    async with async_session_maker() as db:
        job = await staff.claim(db)
        assert job['id'] == request['id'] and 'after expiry' in job['prompt']
    await pilot.incoming(cid, 'Ok')
    async with async_session_maker() as db:
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'Catalogue prepared.', 'draft': 'Here is our complete design catalogue.',
            'next_actions': [], 'resource_id': 'design_catalogue'}) == {'status': 'ready'}
        entry = (await staff.overview(db, cid, actor))['entries'][0]
        assert entry['status'] == 'stale' and entry['result']['resource']['type'] == 'document'
        with pytest.raises(HTTPException): await staff.send(db, cid, actor, UUID(job['id']), 'Unchecked old draft')
        assert await staff.review(db, cid, actor, UUID(job['id']), entry['result']['review_context_token']) == {'status': 'ready'}
        assert (await staff.overview(db, cid, actor))['entries'][0]['status'] == 'ready'
    assert not pilot.sent


async def test_second_private_task_does_not_cancel_running_or_queued_work(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        first = await staff.create(db, cid, actor, 'draft', 'Explain the transfer.', uuid4().hex)
        job = await staff.claim(db)
        second = await staff.create(db, cid, actor, 'draft', 'Also prepare the catalogue.', uuid4().hex)
        assert (await db.get(Entry, UUID(first['id']), populate_existing=True)).status == 'running'
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'Saved answer.', 'draft': 'The transfer kit includes instructions.', 'next_actions': []}) == {'status': 'ready'}
        assert (await staff.claim(db))['id'] == second['id']
        first_entry = next(e for e in (await staff.overview(db, cid, actor))['entries'] if str(e['id']) == first['id'])
        assert first_entry['status'] == 'stale' and first_entry['result']['draft']
    assert not pilot.sent


async def test_review_is_bound_to_displayed_context_and_cannot_refresh_an_operation(pilot):
    cid, actor, eid = await ready(pilot)
    await pilot.incoming(cid, 'Wait')
    async with async_session_maker() as db:
        entry = (await staff.overview(db, cid, actor))['entries'][0]
        token = entry['result']['review_context_token']
    await pilot.incoming(cid, 'I need different terms')
    async with async_session_maker() as db:
        with pytest.raises(HTTPException): await staff.review(db, cid, actor, eid, token)
        entry = (await staff.overview(db, cid, actor))['entries'][0]
        row = await db.get(Entry, eid)
        row.result = {**row.result, 'action_request': {'kind': 'send_advance_request'}}
        await db.commit()
        with pytest.raises(HTTPException): await staff.review(db, cid, actor, eid, entry['result']['review_context_token'])
    assert not pilot.sent


async def test_recalled_price_authority_cannot_be_revived_by_review(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        source = await staff.create(db, cid, actor, 'guidance', 'Offer this service for Rs.1000.', uuid4().hex)
        await staff.create(db, cid, actor, 'draft', 'Draft that offer.', uuid4().hex)
        job = await staff.claim(db)
        await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer': 'Prepared.',
            'draft': 'We can help for {{staff_price_a}}.', 'next_actions': [],
            'staff_prices': [{'slot': 'staff_price_a', 'amount_inr': '1000', 'source_entry_id': source['id']}]})
        await staff.revoke(db, cid, actor, UUID(source['id']), uuid4().hex)
        entry = next(e for e in (await staff.overview(db, cid, actor))['entries'] if str(e['id']) == job['id'])
        with pytest.raises(HTTPException): await staff.review(db, cid, actor, UUID(job['id']), entry['result']['review_context_token'])
    assert not pilot.sent


async def test_large_valid_photo_is_adapted_for_reference_transport():
    import io, base64
    from PIL import Image
    from app.services.customer_pilot_design_context import encode_reference
    frame = Image.effect_noise((4096, 3000), 100).convert('RGB')
    buffer = io.BytesIO(); frame.save(buffer, format='JPEG', quality=90)
    assert 2_000_000 < len(buffer.getvalue()) <= 12_000_000
    ref = encode_reference(buffer.getvalue())
    raw = base64.b64decode(ref['base64'])
    assert len(raw) <= 2_000_000
    assert abs(ref['width'] / ref['height'] - 4096 / 3000) < 0.002
    assert ref['width'] >= 1600
