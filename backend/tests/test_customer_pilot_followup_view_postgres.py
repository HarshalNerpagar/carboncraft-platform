"""Follow-up visibility is scoped, bounded, and never authorizes delivery."""
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import AgentRole, Message, MessageType, SenderType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotFollowup as Followup
from app.services import customer_pilot as live, customer_pilot_collaboration as staff
from app.services.customer_pilot_followup_view import recent_by_session
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def add_followup(db, session, index, **changes):
    timestamp = live.now() - timedelta(minutes=100 - index)
    message = Message(id=uuid4(), conversation_id=session.conversation_id,
        sender_type=SenderType.CUSTOMER, message_type=MessageType.TEXT,
        content='Synthetic customer enquiry', created_at=timestamp)
    db.add(message)
    await db.flush()
    run = Run(id=uuid4(), session_id=session.id, message_id=message.id, revision=session.revision, status='sent')
    db.add(run)
    await db.flush()
    row = Followup(session_id=session.id, source_run_id=run.id, status='skipped',
        due_at=timestamp, created_at=timestamp, reason='Offer help choosing a design.',
        purpose='consideration', terminal_reason='customer_replied')
    for key, value in changes.items():
        setattr(row, key, value)
    db.add(row)
    await db.flush()
    return row


async def test_latest_twelve_are_per_session_and_include_terminal_evidence(pilot):
    cids = [await pilot.conversation(), await pilot.conversation()]
    for cid in cids:
        await pilot.incoming(cid, 'Hello')
    async with async_session_maker() as db:
        sessions = [await db.scalar(select(Session).where(Session.conversation_id == cid)) for cid in cids]
        expected = {}
        for session in sessions:
            rows = [await add_followup(db, session, index) for index in range(14)]
            expected[session.id] = [row.id for row in reversed(rows[2:])]
        await db.commit()
        result = await recent_by_session(db, [s.id for s in sessions])
        assert {sid: [row['id'] for row in rows] for sid, rows in result.items()} == expected
        assert all(row['status'] == 'skipped' and row['terminal_reason'] == 'customer_replied'
            for rows in result.values() for row in rows)
        assert set(await recent_by_session(db, [sessions[0].id])) == {sessions[0].id}
        assert await recent_by_session(db, []) == {}
    assert pilot.sent == []


async def test_private_overview_shows_receipts_without_leaking_grant_or_changing_owner(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.owner, session.status = 'human', 'paused'
        accepted = live.now()
        row = await add_followup(db, session, 0, status='sent', terminal_reason=None,
            accepted_at=accepted, authorization={'grant_id': 'private-one-time-grant'}, recipient_key='private-recipient-key')
        await db.commit()
        state = await staff.overview(db, cid, actor)
        assert state['can_cancel_followups'] is True
        assert state['owner'] == 'human' and state['status'] == 'paused'
        assert state['followups'][0]['one_time'] is True
        assert state['followups'][0]['accepted_at'] == accepted
        assert state['followups'][0]['delivered_at'] is None
        assert 'authorization' not in state['followups'][0] and 'recipient_key' not in state['followups'][0]
        row.delivered_at = accepted + timedelta(seconds=1)
        await db.commit()
        actor.role = AgentRole.AGENT
        await db.commit()
        state = await staff.overview(db, cid, actor)
        assert state['can_cancel_followups'] is False
        assert state['followups'][0]['delivered_at'] == row.delivered_at
        assert state['owner'] == 'human' and state['status'] == 'paused'
    assert pilot.sent == []
