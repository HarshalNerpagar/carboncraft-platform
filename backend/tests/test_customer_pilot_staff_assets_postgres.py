"""Approved asset parity in private review; providers and image generation are fake."""
import hashlib
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Message, MessageType
from app.models.customer_pilot import PilotSession
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as live, customer_pilot_collaboration as staff
from app.services import customer_pilot_staff_assets as assets, customer_pilot_staff_designs as designs
from app.services import customer_pilot_media as media
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat
from test_customer_pilot_staff_designs_postgres import finished

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


@pytest.fixture(autouse=True)
def private_files(monkeypatch, tmp_path):
    monkeypatch.setattr(designs, 'PREVIEWS', tmp_path / 'private')
    monkeypatch.setattr(media, 'UPLOADS', tmp_path / 'public')


async def attachment_draft(pilot, attachment, *, cid=None, actor=None):
    if cid is None:
        cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        created = await staff.create(db, cid, actor, 'draft', 'Attach that existing sample for review.', uuid4().hex)
        job = await staff.claim(db)
        assert job and job['job_kind'] == 'staff'
        await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'The image is ready for review.', 'draft': 'Here is the selected image.',
            'next_actions': [], 'attachment': attachment})
    return cid, actor, UUID(created['id'])


async def test_existing_gallery_sample_can_be_reviewed_then_sent_once(pilot, monkeypatch):
    sample = next(a for a in media.samples() if a['id'] == 'sample-rdr')
    monkeypatch.setattr(live, 'catalogue', lambda: [sample])
    cid, actor, identifier = await attachment_draft(pilot, {'kind': 'gallery', 'source_id': 'sample-rdr'})
    assert not pilot.sent and not pilot.uploads
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        assert row.status == 'ready' and row.kind == 'draft'
        assert row.result['resource']['title'] == 'Red Dead Redemption'
        assert (media.UPLOADS / sample['filename']).read_bytes() == (media.SAMPLES / sample['filename']).read_bytes()
        state = await staff.overview(db, cid, actor)
        current = next(e for e in state['entries'] if e['id'] == identifier)
        assert '_attachment_fingerprint' not in current['result']
        assert (await staff.send(db, cid, actor, identifier, row.result['draft']))['status'] == 'sent'
        assert (await staff.send(db, cid, actor, identifier, row.result['draft']))['status'] == 'sent'
        message = await db.get(Message, row.sent_message_id)
        assert message.message_type == MessageType.IMAGE
        assert message.media_url == 'local:' + sample['filename']
    assert len(pilot.sent) == len(pilot.uploads) == 1
    assert pilot.sent[0]['image'] == {'id': 'synthetic-media-id', 'caption': 'Here is the selected image.'}
    assert not any(k.startswith('_') for k in pilot.sent[0])


async def test_existing_catalogue_uses_actual_media_transport(pilot, monkeypatch):
    async def catalogue_image(reference):
        assert reference == 'https://invalid.test/mockup.jpg'
        return 'catalogue.jpg', b'synthetic-image'
    monkeypatch.setattr(media, 'catalogue_image', catalogue_image)
    cid, actor, identifier = await attachment_draft(pilot, {'kind': 'gallery', 'source_id': 'approved-one'})
    async with async_session_maker() as db:
        assert (await staff.send(db, cid, actor, identifier, 'Selected catalogue design'))['status'] == 'sent'
    assert len(pilot.sent) == 1 and pilot.sent[0]['type'] == 'image'
    assert 'link' not in pilot.sent[0]['image']


async def test_gallery_changed_since_review_sends_nothing(pilot, monkeypatch):
    cid, actor, identifier = await attachment_draft(pilot, {'kind': 'gallery', 'source_id': 'approved-one'})
    monkeypatch.setattr(live, 'catalogue', lambda: [{'id': 'approved-one', 'name': 'Replaced design',
        'image_url': 'https://invalid.test/changed.jpg'}])
    async with async_session_maker() as db:
        assert (await staff.send(db, cid, actor, identifier, 'Selected catalogue design'))['status'] == 'upload_failed'
        assert (await db.get(Entry, identifier)).status == 'ready'
    assert not pilot.sent and not pilot.uploads


@pytest.mark.parametrize('identifier', ['https://evil.invalid/image.jpg', '../../secret', 'unknown-design'])
async def test_unknown_gallery_identifiers_are_not_urls_or_paths(pilot, identifier):
    cid, actor, entry_id = await attachment_draft(pilot, {'kind': 'gallery', 'source_id': identifier})
    async with async_session_maker() as db:
        row = await db.get(Entry, entry_id)
        assert row.status != 'ready'
        assert not row.result.get('resource')
    assert not pilot.sent and not pilot.uploads


async def test_sample_bytes_must_match_approved_manifest(pilot, monkeypatch):
    sample = dict(next(a for a in media.samples() if a['id'] == 'sample-rdr'), sha256='0' * 64)
    monkeypatch.setattr(live, 'catalogue', lambda: [sample])
    cid, actor, identifier = await attachment_draft(pilot, {'kind': 'gallery', 'source_id': 'sample-rdr'})
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        assert row.status != 'ready'
    assert not pilot.sent and not pilot.uploads


async def test_current_staff_request_retrieves_the_requested_sample(pilot, monkeypatch):
    monkeypatch.setattr(live, 'catalogue', media.samples)
    found = assets.gallery_context('Send the Red Dead Redemption sample')
    assert found[0]['id'] == 'sample-rdr'


async def test_existing_private_preview_is_copied_exactly_with_review_notes(pilot):
    cid, actor, source_id = await finished(pilot)
    async with async_session_maker() as db:
        source = await db.get(Entry, source_id)
        source.result = {**source.result, 'visual_review': {'severity': 'review', 'issues': ['Check the fine border before production.']}}
        original = designs.preview_bytes(source)
        await db.commit()
    _, _, identifier = await attachment_draft(pilot, {'kind': 'private_preview', 'source_id': str(source_id)}, cid=cid, actor=actor)
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        source = await db.get(Entry, source_id)
        assert row.status == 'ready' and row.kind == 'design'
        assert designs.preview_bytes(row) == original
        assert row.result['image_sha256'] == hashlib.sha256(original).hexdigest()
        assert row.result['visual_review']['severity'] == 'review'
        assert 'fine border' in row.result['answer']
        assert source.status == 'ready' and source.sent_message_id is None
        assert not pilot.sent and not pilot.uploads
        assert await designs.claim(db) is None  # No replacement image generation.
        assert (await staff.send(db, cid, actor, identifier, row.result['draft']))['status'] == 'sent'
        assert (await staff.send(db, cid, actor, identifier, row.result['draft']))['status'] == 'sent'
        assert source.sent_message_id is None
    assert len(pilot.sent) == 1


async def test_private_preview_cannot_be_reused_from_another_chat(pilot):
    _, _, source_id = await finished(pilot)
    cid, actor, identifier = await attachment_draft(pilot, {'kind': 'private_preview', 'source_id': str(source_id)})
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        assert row.status != 'ready' and not row.result.get('has_preview')
    assert not pilot.sent


@pytest.mark.parametrize('failure', ['rejected', 'tampered'])
async def test_rejected_or_tampered_private_preview_is_not_attached(pilot, failure):
    cid, actor, source_id = await finished(pilot)
    async with async_session_maker() as db:
        source = await db.get(Entry, source_id)
        if failure == 'rejected':
            source.result = {**source.result, 'visual_review': {'severity': 'reject', 'issues': ['Wrong identity.']}}
        else:
            designs.preview_path(source).write_bytes(b'changed-file')
        await db.commit()
    _, _, identifier = await attachment_draft(pilot, {'kind': 'private_preview', 'source_id': str(source_id)}, cid=cid, actor=actor)
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        assert row.status != 'ready' and not row.result.get('has_preview')
    assert not pilot.sent and not pilot.uploads


async def test_uncertain_gallery_send_is_remembered_as_unknown(pilot, monkeypatch):
    sample = next(a for a in media.samples() if a['id'] == 'sample-rdr')
    monkeypatch.setattr(live, 'catalogue', lambda: [sample])
    cid, actor, identifier = await attachment_draft(pilot, {'kind': 'gallery', 'source_id': 'sample-rdr'})
    pilot.fail = True
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        assert (await staff.send(db, cid, actor, identifier, row.result['draft']))['status'] == 'unknown'
        from app.services.customer_pilot_asset_context import history
        from app.models import Conversation
        remembered = await history(db, await db.get(Conversation, cid))
        assert remembered['sample-rdr']['status'] == 'unknown'
        assert (await staff.send(db, cid, actor, identifier, row.result['draft']))['status'] == 'unknown'
    assert len(pilot.sent) == 1
