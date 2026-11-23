"""An account limit holds Mira's turns; the old menu bot never answers for her.

2026-11-23 13:23: one rate-limit reading at 86% moved 1,082 chats to the old flow and sent 45 menu-bot replies.
Since then a usage limit queues turns (one team alert, no per-chat tasks), a throttle retries the same turn after a
minute, /runtime-health moves no chat anywhere, and a chat parked with the old flow comes back to Mira on its next
message. Synthetic data, disposable database only.
"""
from datetime import timedelta
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

from sqlalchemy import select, func, update
import pytest
import pytest_asyncio

from tests.test_customer_pilot_postgres import pilot, _ISOLATED
from app.api import customer_pilot as api
from app.core.database import async_session_maker
from app.models import SystemSettings
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task
from app.models.qualification import QualificationSession as Legacy, QualificationOutbox as LegacyOutbound
from app.services import customer_pilot as live, customer_pilot_recovery as recovery, qualification_live as flow
from app.services.qualification_flow import initial_state

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable pilot database required")]


@pytest_asyncio.fixture(autouse=True)
async def clean_slate(pilot):
    """Alerts and queued work other tests left behind are global; each test here starts without them."""
    async with async_session_maker() as db:
        await db.execute(update(Run).where(Run.status == 'queued').values(status='cancelled'))
        await db.execute(update(Task).where(Task.title == recovery.CAPACITY_ALERT_TITLE).values(status='resolved'))
        await db.commit()


def configure(pilot, monkeypatch):
    # quota_fallback_enabled is today's production value; it no longer has any effect.
    pilot.cfg.update(mode="production", production_enabled=True, quota_fallback_enabled=True,
        runtime_health={"state": "ready", "updated_at": live.now().isoformat()})
    async def config(_):
        return {"enabled": True, "channel_id": str(pilot.channel_id),
            "cutover_at": (live.now()-timedelta(days=1)).isoformat(), "excluded_phones": [pilot.cfg["recipient"]]}
    monkeypatch.setattr(flow, "live_config", config)
    monkeypatch.setattr(flow, "enqueue_session", AsyncMock())


def exhausted(pilot):
    pilot.cfg["runtime_health"] = {"state": "usage_limit", "updated_at": live.now().isoformat(),
        "cooldown_until": int((live.now()+timedelta(hours=3)).timestamp()),
        "quota": {"primary": {"used_percent": 100.0, "window_minutes": 10080,
                              "resets_at": int((live.now()+timedelta(hours=3)).timestamp())}}}


def ready(pilot):
    pilot.cfg["runtime_health"] = {"state": "ready", "updated_at": live.now().isoformat()}


async def alerts():
    async with async_session_maker() as db:
        return list(await db.scalars(select(Task).where(Task.title == recovery.CAPACITY_ALERT_TITLE,
            Task.status.in_(['open', 'in_progress']))))


async def session_of(cid):
    async with async_session_maker() as db:
        return await db.scalar(select(Session).where(Session.conversation_id == cid))


async def fail(job, code):
    async with async_session_maker() as db:
        return await live.fail_run(db, UUID(job["id"]), job["lease_token"], code, {"input_tokens": 100})


async def test_a_usage_limit_mid_run_holds_the_turn_and_answers_it_when_capacity_returns(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    cid = await pilot.conversation()
    await pilot.incoming(cid, "How much is a metal card?")
    job = await pilot.claim()
    exhausted(pilot)
    assert (await fail(job, "model_usage_limit"))["status"] == "held"
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        assert (run.status, run.lease_token, run.proposal["_capacity_hold"]["code"]) == ("queued", None, "model_usage_limit")
        assert not await db.scalar(select(Legacy.id).where(Legacy.conversation_id == cid))
    session = await session_of(cid)
    assert (session.owner, session.status) == ("pilot", "active")
    [alert] = await alerts()
    assert "queue" in alert.summary and "menu bot is not used" in alert.summary
    assert await pilot.claim() is None and not pilot.sent  # claims stop while the account is limited
    ready(pilot)
    again = await pilot.claim()
    assert again and again["id"] == job["id"]  # the same turn, not a new one


async def test_a_new_message_during_a_usage_limit_waits_and_raises_one_alert_for_the_whole_outage(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    exhausted(pilot)
    chats = [await pilot.conversation() for _ in range(3)]
    for cid in chats:
        assert (await pilot.incoming(cid, "Hi, price?"))[0] is True  # Mira keeps the chat; the old flow is not routed
    async with async_session_maker() as db:
        runs = list(await db.scalars(select(Run).join(Session, Session.id == Run.session_id)
            .where(Session.conversation_id.in_(chats))))
        assert [r.status for r in runs] == ["queued"] * 3
        assert not await db.scalar(select(Legacy.id).where(Legacy.conversation_id.in_(chats)))
        assert await db.scalar(select(func.count()).select_from(Task).where(Task.session_id.in_(
            select(Session.id).where(Session.conversation_id.in_(chats))), Task.title != recovery.CAPACITY_ALERT_TITLE)) == 0
    assert len(await alerts()) == 1
    for cid in chats:
        assert ((await session_of(cid)).owner, (await session_of(cid)).status) == ("pilot", "active")
    assert await pilot.claim() is None and not pilot.sent


async def test_a_throttle_retries_the_same_turn_after_a_minute_without_alert_or_task(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    cid = await pilot.conversation()
    await pilot.incoming(cid, "How much is a metal card?")
    for attempt in range(1, recovery.RATE_LIMIT_RETRIES + 1):
        job = await pilot.claim()
        assert job
        at = live.now()
        assert (await fail(job, "model_rate_limited"))["status"] == "retry_queued"
        async with async_session_maker() as db:
            run = await db.get(Run, UUID(job["id"]))
            due = live.datetime.fromisoformat(run.proposal["_retry_due_at"])
            assert run.status == "queued" and run.proposal["_rate_limit_retries"] == attempt
            assert timedelta(seconds=55) < due - at < timedelta(seconds=65)
            assert not await db.scalar(select(Task.id).where(Task.session_id == run.session_id))
        assert await pilot.claim() is None  # not before the minute is up
        async with async_session_maker() as db:
            run = await db.get(Run, UUID(job["id"]))
            run.proposal = {**run.proposal, "_retry_due_at": (live.now() - timedelta(seconds=1)).isoformat()}
            await db.commit()
    assert not await alerts()
    assert ((await session_of(cid)).owner, (await session_of(cid)).status) == ("pilot", "active")
    # Bounded: after the throttle retries, the ordinary one-retry-then-team recovery takes over.
    job = await pilot.claim()
    assert (await fail(job, "model_rate_limited"))["status"] == "retry_queued"
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        assert run.proposal["_rate_limit_retries"] == recovery.RATE_LIMIT_RETRIES and run.proposal["_recovery"]


async def test_a_runtime_health_usage_limit_report_moves_no_chat_and_ready_closes_the_alert(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    chats = [await pilot.conversation() for _ in range(3)]
    for cid in chats:
        await pilot.incoming(cid, "Hello")
    async with async_session_maker() as db:
        row = await db.get(SystemSettings, 1)
        before = None if row is None else dict(row.customer_pilot or {})
        if row is None:
            db.add(SystemSettings(id=1, customer_pilot=dict(pilot.cfg)))
        else:
            row.customer_pilot = dict(pilot.cfg)
        await db.commit()
    try:
        exhausted(pilot)
        await pilot.incoming(chats[0], "Still there?")  # raises the one outage alert
        assert len(await alerts()) == 1
        async with async_session_maker() as db:
            quota = api.Quota(primary=api.QuotaWindow(used_percent=100, window_minutes=10080,
                resets_at=int((live.now()+timedelta(hours=3)).timestamp())))
            await api.runtime_health(api.RuntimeHealth(state="usage_limit", quota=quota,
                cooldown_until=int((live.now()+timedelta(hours=3)).timestamp())), db)
        for cid in chats:
            session = await session_of(cid)
            assert (session.owner, session.status) == ("pilot", "active")
        async with async_session_maker() as db:
            assert not await db.scalar(select(Legacy.id).where(Legacy.conversation_id.in_(chats)))
            queued = await db.scalar(select(func.count()).select_from(Run).join(Session, Session.id == Run.session_id)
                .where(Session.conversation_id.in_(chats), Run.status == "queued"))
            assert queued == 3
        async with async_session_maker() as db:
            await api.runtime_health(api.RuntimeHealth(state="ready", quota=api.Quota(primary=api.QuotaWindow(
                used_percent=2, window_minutes=10080, resets_at=int((live.now()+timedelta(days=7)).timestamp())))), db)
        assert not await alerts()
    finally:
        async with async_session_maker() as db:
            (await db.get(SystemSettings, 1)).customer_pilot = before or {}
            await db.commit()


async def fail_into_fallback(pilot):
    """The state the removed quota fallback left on a chat: production still has such parked chats."""
    cid = await pilot.conversation()
    _, mid = await pilot.incoming(cid, "How much is a metal card?")
    job = await pilot.claim()
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        run = await db.get(Run, UUID(job["id"]))
        run.status, run.lease_token, run.error = "cancelled", None, "subscription_usage_fallback"
        run.proposal = {"_source": "subscription_usage_fallback"}
        legacy = Legacy(id=uuid4(), conversation_id=cid, brand_id=pilot.brand_id, channel_id=pilot.channel_id,
            flow_version=flow.VERSION, status="active", state={**initial_state(uuid4().hex[:12], welcome_version="video-faq-v3"),
                "owner": "bot", "suppression": False, "handoff_reason": None, "_pilot_quota_fallback": True})
        db.add(legacy)
        session.status, session.owner, session.last_error = "fallback", "legacy", "subscription_usage_fallback"
        await db.commit()
    exhausted(pilot)  # as when the old fallback ran
    return cid, mid, job, legacy.id


@pytest.mark.parametrize("health", ["usage_limit", "stale_ready", "fresh_ready"])
async def test_a_parked_chat_comes_back_to_mira_on_its_next_message_whatever_the_runtime_says(pilot, monkeypatch, health):
    configure(pilot, monkeypatch)
    cid, mid, _, lid = await fail_into_fallback(pilot)
    async with async_session_maker() as db:
        row = LegacyOutbound(id=uuid4(), session_id=lid, source_message_id=mid, ordinal=0,
            status="pending", message={"body": "stale old flow reply"})
        db.add(row)
        await db.commit()
        oid = row.id
    if health == "fresh_ready":
        ready(pilot)
    elif health == "stale_ready":
        pilot.cfg["runtime_health"] = {"state": "ready", "updated_at": (live.now()-timedelta(minutes=10)).isoformat()}
    assert (await pilot.incoming(cid, "Please suggest a design"))[0] is True  # never routed to the old flow
    session = await session_of(cid)
    assert (session.owner, session.status) == ("pilot", "active")
    async with async_session_maker() as db:
        assert (await db.get(LegacyOutbound, oid)).status == "cancelled"
        assert (await db.get(Legacy, lid)).status == "paused"
        assert await db.scalar(select(Run.id).where(Run.session_id == session.id, Run.status == "queued"))
    if health == "usage_limit":
        assert await pilot.claim() is None
        ready(pilot)
    assert await pilot.claim()


async def test_a_parked_chat_during_a_sign_in_failure_still_goes_to_staff_review(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    cid, _, _, _ = await fail_into_fallback(pilot)
    pilot.cfg["runtime_health"] = {"state": "authentication", "updated_at": live.now().isoformat(),
        "cooldown_until": int((live.now()+timedelta(hours=1)).timestamp())}
    assert (await pilot.incoming(cid, "What are the service options?"))[0] is True
    session = await session_of(cid)
    assert (session.owner, session.last_error) == ("human", "quota_fallback_staff_review")
    assert await pilot.claim() is None


async def test_human_and_stop_are_not_reclaimed_during_a_usage_limit(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    async with async_session_maker() as db:
        await live.human_takeover(db, cid)
        await db.commit()
    exhausted(pilot)
    assert (await pilot.incoming(cid, "Hi again"))[0] is True
    cid2 = await pilot.conversation(allowed=False)
    assert (await pilot.incoming(cid2, "STOP"))[0] is True
    async with async_session_maker() as db:
        assert not await db.scalar(select(Legacy.id).where(Legacy.conversation_id.in_([cid, cid2])))
    assert (await session_of(cid)).owner == "human"


async def test_old_flow_cannot_send_without_declared_fallback_owner(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    cid = await pilot.conversation()
    _, mid = await pilot.incoming(cid)
    async with async_session_maker() as db:
        legacy = Legacy(id=uuid4(), conversation_id=cid, brand_id=pilot.brand_id,
            channel_id=pilot.channel_id, flow_version=flow.VERSION, status="active", state=initial_state("legacy"))
        db.add(legacy)
        await db.flush()
        row = LegacyOutbound(id=uuid4(), session_id=legacy.id, source_message_id=mid, ordinal=0,
            status="pending", message={"body": "old queued greeting"})
        db.add(row)
        await db.commit()
        lid, oid = legacy.id, row.id
    await flow.process_qualification_session_task({}, str(lid))
    async with async_session_maker() as db:
        assert (await db.get(LegacyOutbound, oid)).status == "cancelled"
    assert not pilot.sent
