"""Private image generation and reviewed delivery, with no real model/provider calls."""
import base64
from io import BytesIO
from uuid import UUID, uuid4
from datetime import timedelta
import asyncio
import pytest
from PIL import Image
from fastapi import HTTPException
from sqlalchemy import select, func
from app.core.database import async_session_maker
from app.models import Message, MessageType, Agent, Conversation
from app.models.customer_pilot import PilotDesignJob, PilotSession
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.customer_pilot_usage import PilotInferenceAttempt as Attempt
from app.services import customer_pilot_collaboration as staff, customer_pilot_staff_designs as designs
from app.services import customer_pilot_usage as usage, customer_pilot as live, customer_pilot_media as media
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


@pytest.fixture(autouse=True)
def private_files(monkeypatch, tmp_path):
    monkeypatch.setattr(designs, 'PREVIEWS', tmp_path / 'private')
    monkeypatch.setattr(media, 'UPLOADS', tmp_path / 'public')


def encoded():
    buffer = BytesIO()
    Image.new('RGB', (256, 256), 'white').save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue()).decode()


async def requested(pilot):
    cid, actor = await prepare_chat(pilot)
    pilot.cfg['design_generation_enabled'] = True
    key = uuid4().hex
    text = 'Generate a Ghost Rider card concept using the CarbonCraft engraving skill and send it.'
    async with async_session_maker() as db:
        result = await staff.create(db, cid, actor, 'draft', text, key)
        job = await staff.claim(db)
        result = await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'I can prepare an optional concept.', 'draft': '', 'next_actions': [],
            'design_request': {'brief': 'Ghost Rider inspired flaming skull, motorcycle and chain, flat gold engraving on matte black.', 'finish_id': 'CC-BLANK-01'}})
        assert result == {'status': 'queued'}
        # Original request replay cannot create a second generation job after kind transition.
        duplicate = await staff.create(db, cid, actor, 'draft', text, key)
        assert duplicate['id'] == job['id']
        return cid, actor, UUID(job['id'])


async def finished(pilot):
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        job = await designs.claim(db)
        assert job['job_kind'] == 'staff_design'
        await designs.complete(db, identifier, job['lease_token'], encoded())
    return cid, actor, identifier


async def test_private_generation_never_sends_or_creates_customer_design_job(pilot):
    cid, actor, identifier = await finished(pilot)
    async with async_session_maker() as db:
        overview = await staff.overview(db, cid, actor)
        entry = overview['entries'][0]
        assert entry['kind'] == 'design' and entry['status'] == 'ready'
        assert entry['result']['has_preview'] and 'image_sha256' not in entry['result']
        assert overview['owner'] == 'pilot'
        assert await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid)) == 1
        session = await db.get(PilotSession, overview['session_id'])
        assert not await db.scalar(select(PilotDesignJob).where(PilotDesignJob.session_id == session.id))
        _, _, _, row = await designs.scoped_entry(db, cid, actor, identifier)
        assert designs.preview_bytes(row).startswith(b'\x89PNG')
        assert await designs.claim(db) is None
    assert not pilot.sent and not pilot.uploads and not media.UPLOADS.exists()


async def test_concurrent_image_send_only_once_and_recorded_as_image(pilot):
    cid, actor, identifier = await finished(pilot)
    async def send():
        async with async_session_maker() as db:
            return await staff.send(db, cid, actor, identifier, 'Your optional design preview.')
    results = await asyncio.gather(send(), send())
    assert all(r['status'] in {'sent', 'sending'} for r in results)
    assert len(pilot.sent) == len(pilot.uploads) == 1
    assert pilot.sent[0]['type'] == 'image'
    assert pilot.sent[0]['image'] == {'id': 'synthetic-media-id', 'caption': 'Your optional design preview.'}
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        message = await db.get(Message, row.sent_message_id)
        assert message.message_type == MessageType.IMAGE and message.agent_id == actor.id
        assert message.media_url == 'local:pilot-preview-' + identifier.hex + '.png'
        assert (await staff.send(db, cid, actor, identifier, 'Retry'))['status'] == 'sent'
    assert len(pilot.sent) == 1


async def test_context_change_during_generation_keeps_preview_but_blocks_send(pilot):
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        job = await designs.claim(db)
    await pilot.incoming(cid, 'Actually I prefer another design')
    async with async_session_maker() as db:
        await designs.complete(db, identifier, job['lease_token'], encoded())
        assert (await staff.overview(db, cid, actor))['entries'][0]['status'] == 'stale'
        with pytest.raises(HTTPException):
            await staff.send(db, cid, actor, identifier, 'Old preview')
        assert not pilot.sent
        await designs.review(db, cid, actor, identifier)
        assert (await staff.send(db, cid, actor, identifier, 'An optional concept, as reviewed.'))['status'] == 'sent'
    assert len(pilot.sent) == 1


async def test_continue_while_generating_never_auto_sends(pilot):
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        job = await designs.claim(db)
        await staff.control(db, cid, actor, 'pause', uuid4().hex)
        await staff.control(db, cid, actor, 'continue', uuid4().hex)
        await designs.complete(db, identifier, job['lease_token'], encoded())
        state = await staff.overview(db, cid, actor)
        assert state['owner'] == 'pilot' and next(e for e in state['entries'] if str(e['id']) == str(identifier))['status'] == 'stale'
    assert not pilot.sent


async def test_private_preview_scoped_and_revoked_actor_cannot_complete(pilot):
    cid, actor, identifier = await finished(pilot)
    other = await pilot.conversation()
    await pilot.incoming(other, 'hello')
    async with async_session_maker() as db:
        with pytest.raises(HTTPException): await designs.scoped_entry(db, other, actor, identifier)
        with pytest.raises(HTTPException): await designs.review(db, other, actor, identifier)
        with pytest.raises(HTTPException): await staff.send(db, other, actor, identifier, 'Wrong chat')
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        job = await designs.claim(db)
        who = await db.get(Agent, actor.id)
        who.is_active = False
        await db.commit()
        assert (await designs.complete(db, identifier, job['lease_token'], encoded()))['status'] == 'stale'
    assert not pilot.sent


async def test_invalid_image_cannot_become_ready(pilot):
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        job = await designs.claim(db)
        assert (await designs.complete(db, identifier, job['lease_token'], 'not-image'))['status'] == 'failed'
        with pytest.raises(HTTPException): await designs.complete(db, identifier, job['lease_token'], encoded())


async def test_visual_cleanup_warning_is_visible_and_does_not_send(pilot):
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        job = await designs.claim(db)
        review = {'severity': 'review', 'issues': ['Check the outer border before engraving.']}
        await designs.complete(db, identifier, job['lease_token'], encoded(), visual_review=review)
        row = await db.get(Entry, identifier, populate_existing=True)
        assert row.status == 'ready'
        assert row.result['visual_review'] == review
        assert 'Check the outer border' in row.result['answer']
    assert not pilot.sent


async def test_fundamentally_wrong_design_does_not_become_sendable(pilot):
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        job = await designs.claim(db)
        await designs.complete(db, identifier, job['lease_token'], encoded(), visual_review={
            'severity': 'reject', 'issues': ['Wrong requested format.']})
        row = await db.get(Entry, identifier, populate_existing=True)
        assert row.status == 'needs_changes' and row.result.get('has_preview')
        assert 'Wrong requested format.' in row.result['answer']
        assert designs.preview_bytes(row)
        with pytest.raises(HTTPException): await designs.review(db, cid, actor, identifier)
        with pytest.raises(HTTPException): await staff.send(db, cid, actor, identifier, 'Wrong format')
    assert not pilot.sent


async def test_expired_design_lease_cannot_complete(pilot):
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        job = await designs.claim(db)
        row = await db.get(Entry, identifier)
        row.leased_until = live.now() - timedelta(seconds=1)
        await db.commit()
        with pytest.raises(HTTPException): await designs.complete(db, identifier, job['lease_token'], encoded())
    assert not pilot.sent


async def test_upload_failure_safe_retry_but_ambiguous_send_never_retries(pilot, monkeypatch):
    cid, actor, identifier = await finished(pilot)
    original = designs.send_payload
    async def broken(*args): raise ValueError('Synthetic media upload failure')
    monkeypatch.setattr(designs, 'send_payload', broken)
    async with async_session_maker() as db:
        assert (await staff.send(db, cid, actor, identifier, 'Preview'))['status'] == 'upload_failed'
        assert not pilot.sent
        monkeypatch.setattr(designs, 'send_payload', original)
        pilot.fail = True
        assert (await staff.send(db, cid, actor, identifier, 'Preview'))['status'] == 'unknown'
        assert (await staff.send(db, cid, actor, identifier, 'Preview'))['status'] == 'unknown'
    assert len(pilot.sent) == 1


async def test_usage_and_caption_and_window_guards(pilot):
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        job = await usage.issue_attempt(db, await designs.claim(db), kind='staff_design')
        assert (await usage.attempt_active(db, UUID(job['attempt_id']), job['attempt_token']))['active']
        await usage.record_attempt(db, UUID(job['attempt_id']), job['attempt_token'], 'completed', {'input_tokens': 123, 'image_count': 1})
        attempt = await db.get(Attempt, UUID(job['attempt_id']))
        assert attempt.workload == 'staff_design' and attempt.staff_job_id == identifier and attempt.run_id is None
        await designs.complete(db, identifier, job['lease_token'], encoded())
        with pytest.raises(HTTPException): await staff.send(db, cid, actor, identifier, 'x' * 1025)
        row = await db.get(Entry, identifier)
        row.result = {**row.result, 'reviewed_at': (live.now()-timedelta(minutes=21)).isoformat()}
        await db.commit()
        assert (await staff.overview(db, cid, actor))['entries'][0]['status'] == 'ready'
        await designs.review(db, cid, actor, identifier)
        conv = await db.get(Conversation, cid)
        conv.last_customer_message_at = live.now()-timedelta(hours=25)
        await db.commit()
        await designs.review(db, cid, actor, identifier)
        with pytest.raises(HTTPException): await staff.send(db, cid, actor, identifier, 'Closed window')
    assert not pilot.sent


async def test_unchanged_private_design_can_start_after_twenty_minutes(pilot):
    cid, actor, identifier = await requested(pilot)
    async with async_session_maker() as db:
        (await db.get(Entry, identifier)).created_at = live.now() - timedelta(minutes=25)
        await db.commit()
        job = await designs.claim(db)
        assert job and job['id'] == str(identifier)
        assert (await designs.complete(db, identifier, job['lease_token'], encoded())) == {'status': 'ready'}
    assert not pilot.sent
