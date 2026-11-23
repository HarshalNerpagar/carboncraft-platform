"""Reviewed collaboration does not imply human takeover of quota fallback.

Since 2026-11-23 a usage limit never routes a chat to the old flow; the legacy guards below still protect menu-bot
replies that were queued for chats parked before then.

Real PostgreSQL ownership transitions; all customer/provider sends are mocked.
"""
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Brand, Channel, Conversation, Customer, Message, MessageType, SenderType
from app.models.customer_pilot import PilotRun as Run, PilotSession as Session
from app.models.qualification import QualificationSession as Legacy, QualificationOutbox as Outbox
from app.services import customer_pilot as pilot_service, customer_pilot_collaboration as staff
from app.services import customer_pilot_fallback as fallback, qualification_live as flow
from app.services.qualification_flow import initial_state
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat
from test_customer_pilot_fallback_postgres import configure, exhausted

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def reviewed_reply(pilot, monkeypatch, *, owner='legacy'):
    configure(pilot, monkeypatch)
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        if owner == 'legacy':
            session.owner, session.status = 'legacy', 'fallback'
            db.add(Legacy(id=uuid4(), conversation_id=cid, brand_id=pilot.brand_id,
                channel_id=pilot.channel_id, flow_version=flow.VERSION, status='active',
                state=initial_state(uuid4().hex[:12])))
            await db.commit()
        entry = await staff.create(db, cid, actor, 'draft', 'Answer their pricing question.', uuid4().hex)
        job = await staff.claim(db)
        assert job and job['id'] == str(entry['id'])
        await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'A reply is ready for review.', 'draft': 'We can help you choose a design.', 'next_actions': []})
        assert (await staff.send(db, cid, actor, UUID(entry['id']), 'We can help you choose a design.'))['status'] == 'sent'
        conv = await db.get(Conversation, cid)
        assert conv.last_agent_reply_at and conv.assigned_to_id is None
        assert session.owner == owner
    assert len(pilot.sent) == 1
    return cid, actor


async def routed_inbound(pilot, cid, text='What is the price?'):
    handled, mid = await pilot.incoming(cid, text)
    if handled:
        return None
    # This mirrors the existing webhook router's false => legacy route.
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        lid = await flow.record_inbound(db, conv, await db.get(Channel, conv.channel_id),
            await db.get(Brand, conv.brand_id), await db.get(Customer, conv.customer_id),
            await db.get(Message, mid))
        await db.commit()
        return lid


async def parked_inbound(pilot, cid, text='What is the price?'):
    """A menu-bot turn queued, before this release, for a chat the old quota fallback parked."""
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == cid))
        legacy.status = 'active'
        legacy.state = {**legacy.state, 'owner': 'bot', 'suppression': False, 'handoff_reason': None, '_pilot_quota_fallback': True}
        session.status, session.owner, session.last_error = 'fallback', 'legacy', 'subscription_usage_fallback'
        message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER, message_type=MessageType.TEXT,
            content=text, created_at=pilot_service.now(), whatsapp_message_id='in.synthetic.' + uuid4().hex)
        db.add(message)
        await db.flush()
        lid = await flow.record_inbound(db, conv, await db.get(Channel, conv.channel_id),
            await db.get(Brand, conv.brand_id), await db.get(Customer, conv.customer_id), message)
        await db.commit()
        return lid


async def claim_legacy(cid):
    async with async_session_maker() as db:
        conv, legacy = await flow.locked_session(db, cid)
        await flow._reduce_pending(db, conv, legacy)
        row = await db.scalar(select(Outbox).where(Outbox.session_id == legacy.id, Outbox.status == 'pending'))
        assert row and legacy.status == 'active' and not legacy.state.get('_agent_takeover')
        row.status, row.attempted_at = 'attempting', flow.utcnow()
        await db.commit()
        return legacy.id, row.id


@pytest.mark.parametrize('owner', ['pilot', 'legacy'])
async def test_a_usage_limit_keeps_a_reviewed_chat_with_mira_and_never_routes_it_to_the_old_flow(pilot, monkeypatch, owner):
    cid, _ = await reviewed_reply(pilot, monkeypatch, owner=owner)
    exhausted(pilot)
    assert await routed_inbound(pilot, cid) is None  # the pilot handled it: no legacy route
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (session.owner, session.status) == ('pilot', 'active')
        assert await db.scalar(select(Run.id).where(Run.session_id == session.id, Run.status == 'queued'))
        legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == cid))
        assert not legacy or not await db.scalar(select(Outbox.id).where(Outbox.session_id == legacy.id, Outbox.status == 'pending'))
    assert len(pilot.sent) == 1


async def test_a_menu_bot_reply_queued_before_the_release_can_still_send_for_its_parked_chat(pilot, monkeypatch):
    cid, _ = await reviewed_reply(pilot, monkeypatch)
    exhausted(pilot)
    assert await parked_inbound(pilot, cid)
    lid, oid = await claim_legacy(cid)
    assert await flow._send_one(lid, oid)
    assert len(pilot.sent) == 2
    async with async_session_maker() as db:
        assert (await db.get(Outbox, oid)).status == 'sent'


async def test_reviewed_reply_allows_recovery_on_fresh_customer_message(pilot, monkeypatch):
    cid, _ = await reviewed_reply(pilot, monkeypatch)
    assert (await pilot.incoming(cid, 'Can I choose a gold design?'))[0] is True
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (session.owner, session.status) == ('pilot', 'active')
        assert (await db.scalar(select(Legacy).where(Legacy.conversation_id == cid))).status == 'paused'
    assert await pilot.claim()
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('blocker', ['direct_reply', 'assignment', 'stop'])
async def test_explicit_control_after_claim_prevents_legacy_provider_send(pilot, monkeypatch, blocker):
    cid, actor = await reviewed_reply(pilot, monkeypatch)
    exhausted(pilot)
    assert await parked_inbound(pilot, cid)
    lid, oid = await claim_legacy(cid)
    if blocker == 'stop':
        await pilot.incoming(cid, 'STOP')
    else:
        async with async_session_maker() as db:
            if blocker == 'direct_reply':
                # The direct inbox sender invokes this before its provider call.
                await flow.human_takeover(db, cid, agent_id=actor.id, reason='agent_reply')
            else:
                (await db.get(Conversation, cid)).assigned_to_id = actor.id
            await db.commit()
    assert await flow._send_one(lid, oid) is False
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        assert (await db.get(Outbox, oid)).status == 'cancelled'
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert session.owner == 'human'
        assert session.status == ('stopped' if blocker == 'stop' else 'paused')


async def test_non_cutover_legacy_retains_historical_reply_timestamp_guard(pilot, monkeypatch):
    cid, _ = await reviewed_reply(pilot, monkeypatch)
    exhausted(pilot)
    assert await parked_inbound(pilot, cid)
    pilot.cfg['mode'] = 'simulation'  # No explicit production cutover authority.
    async with async_session_maker() as db:
        conv, legacy = await flow.locked_session(db, cid)
        assert await flow.pilot_routing_allowed(db, conv) is None
        await flow._reduce_pending(db, conv, legacy)
        await db.commit()
        assert legacy.status == 'handoff' and legacy.state['_agent_takeover']
        assert not await db.scalar(select(Outbox.id).where(Outbox.session_id == legacy.id, Outbox.status == 'pending'))
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('change', ['assigned', 'stopped', 'scope'])
async def test_reviewed_reply_does_not_override_recovery_guards(pilot, monkeypatch, change):
    cid, actor = await reviewed_reply(pilot, monkeypatch)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        conv = await db.get(Conversation, cid)
        legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == cid))
        if change == 'assigned':
            conv.assigned_to_id = actor.id
        elif change == 'stopped':
            legacy.status = 'stopped'
            legacy.state = {**legacy.state, 'stage': 'stopped', 'suppression': True}
        else:
            pilot.cfg['channel_id'] = str(uuid4())
        assert await fallback.restore_on_inbound(db, pilot.cfg, conv, session, legacy) is False
        assert session.owner != 'pilot'
    assert len(pilot.sent) == 1
