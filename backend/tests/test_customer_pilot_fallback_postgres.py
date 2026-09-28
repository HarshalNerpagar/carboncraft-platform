"""Quota fallback uses the existing flow without replaying commercial actions."""
from datetime import timedelta
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

from sqlalchemy import select, func
import pytest

from tests.test_customer_pilot_postgres import pilot, _ISOLATED
from app.core.database import async_session_maker
from app.models import Conversation, Message
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task, PilotOutbound as Outbound
from app.models.qualification import QualificationSession as Legacy, QualificationEvent as Event, QualificationOutbox as LegacyOutbound
from app.services import customer_pilot as live, customer_pilot_fallback as fallback, qualification_live as flow
from app.services.qualification_flow import initial_state

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable pilot database required")]


def configure(pilot, monkeypatch):
    pilot.cfg.update(mode="production", production_enabled=True, quota_fallback_enabled=True,
        runtime_health={"state": "ready", "updated_at": live.now().isoformat()})
    async def config(_):
        return {"enabled": True, "channel_id": str(pilot.channel_id),
            "cutover_at": (live.now()-timedelta(days=1)).isoformat(), "excluded_phones": [pilot.cfg["recipient"]]}
    monkeypatch.setattr(flow, "live_config", config)
    monkeypatch.setattr(flow, "enqueue_session", AsyncMock())


def exhausted(pilot):
    pilot.cfg["runtime_health"] = {"state": "usage_limit", "updated_at": live.now().isoformat(),
        "cooldown_until": int((live.now()+timedelta(hours=3)).timestamp())}


async def fail_into_fallback(pilot):
    cid = await pilot.conversation()
    _, mid = await pilot.incoming(cid, "How much is a metal card?")
    job = await pilot.claim()
    exhausted(pilot)
    async with async_session_maker() as db:
        result = await live.fail_run(db, UUID(job["id"]), job["lease_token"], "model_usage_limit", {"input_tokens": 100})
        assert result["status"] == "fallback"
        legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == cid))
        return cid, mid, job, legacy.id


async def test_mid_run_quota_replays_genuine_inbound_once_through_existing_flow(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    import importlib
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    clients = importlib.import_module("app.integrations.whatsapp_client")
    http_pool = importlib.import_module("app.integrations.http_pool")
    original_pool = http_pool.pooled_client
    monkeypatch.setattr(clients, "whatsapp_client_for", lambda _: SimpleNamespace(
        base_url="https://graph.facebook.com/v18.0/synthetic-sender", _get_headers=lambda: {}))
    @asynccontextmanager
    async def version_checked_pool(**kwargs):
        async with original_pool(**kwargs) as http:
            post = http.post
            async def checked_post(url, **request):
                assert url == "https://graph.facebook.com/v21.0/synthetic-sender/messages"
                return await post("https://invalid.test/messages", **request)
            http.post = checked_post
            yield http
    monkeypatch.setattr(http_pool, "pooled_client", version_checked_pool)
    cid, mid, job, lid = await fail_into_fallback(pilot)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        before = session.last_inbound_at
        assert session.owner == "legacy" and session.status == "fallback"
        assert (await db.get(Run, UUID(job["id"]))).status == "cancelled"
        events = (await db.scalars(select(Event).where(Event.session_id == lid, Event.kind == "inbound"))).all()
        assert len(events) == 1 and events[0].details["input_message_id"] == str(mid)
        assert await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid)) == 1
        conv, session = await live.lock_session(db, session.id)
        await fallback.activate(db, pilot.cfg, conv, session)
        await db.commit()
        assert session.last_inbound_at == before
        assert await db.scalar(select(func.count()).select_from(Event).where(Event.session_id == lid, Event.kind == "inbound")) == 1
    assert not pilot.sent
    await flow.process_qualification_session_task({}, str(lid))
    sent = len(pilot.sent)
    assert sent > 0  # Historical founder exclusion is bypassed only for this scoped fallback.
    await flow.process_qualification_session_task({}, str(lid))
    assert len(pilot.sent) == sent


async def test_new_message_routes_to_legacy_without_model_during_quota(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    exhausted(pilot)
    cid = await pilot.conversation()
    assert (await pilot.incoming(cid, "Hi"))[0] is False
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert session.owner == "legacy"


@pytest.mark.parametrize("health", ["authentication", "stale_ready", "expired_quota"])
async def test_no_automatic_ai_reclaim_without_fresh_ready(pilot, monkeypatch, health):
    configure(pilot, monkeypatch)
    cid, _, _, _ = await fail_into_fallback(pilot)
    if health == "authentication":
        pilot.cfg["runtime_health"]["state"] = "authentication"
    elif health == "stale_ready":
        pilot.cfg["runtime_health"] = {"state": "ready", "updated_at": (live.now()-timedelta(minutes=10)).isoformat()}
    else:
        pilot.cfg["runtime_health"]["cooldown_until"] = int((live.now()-timedelta(minutes=1)).timestamp())
    routed, _ = await pilot.incoming(cid, "What are the service options?")
    assert routed is (health == "authentication")
    assert await pilot.claim() is None


async def test_fresh_inbound_after_recovery_cancels_legacy_and_restores_ai(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    cid, mid, _, lid = await fail_into_fallback(pilot)
    async with async_session_maker() as db:
        row = LegacyOutbound(id=uuid4(), session_id=lid, source_message_id=mid, ordinal=0,
            status="pending", message={"body": "stale old flow reply"})
        db.add(row)
        await db.commit()
        oid = row.id
    pilot.cfg["runtime_health"] = {"state": "ready", "updated_at": live.now().isoformat()}
    assert (await pilot.incoming(cid, "Please suggest a design"))[0] is True
    async with async_session_maker() as db:
        assert (await db.get(LegacyOutbound, oid)).status == "cancelled"
        assert (await db.get(Legacy, lid)).status == "paused"
    assert await pilot.claim()


@pytest.mark.parametrize("commercial", [{"status": "pending"}, {"verified": True}, {"existing_order": True}])
async def test_payment_or_order_never_restarts_legacy_checkout(pilot, monkeypatch, commercial):
    configure(pilot, monkeypatch)
    from app.services import customer_pilot_payments as payments
    monkeypatch.setattr(payments, "payment_context", AsyncMock(return_value=commercial))
    exhausted(pilot)
    cid = await pilot.conversation()
    assert (await pilot.incoming(cid, "Can you check my payment?"))[0] is True
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert session.owner == "human"
        assert await db.scalar(select(Task.id).where(Task.session_id == session.id))
        assert not await db.scalar(select(Legacy.id).where(Legacy.conversation_id == cid))


async def test_human_and_stop_are_not_reclaimed_by_quota_fallback(pilot, monkeypatch):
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


async def test_uncertain_ai_send_prevents_fallback(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        run.status = "sending"
        db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, status="unknown",
            payload={"type": "text", "text": {"body": "uncertain"}}))
        await db.commit()
        conv, session = await live.lock_session(db, run.session_id)
        exhausted(pilot)
        assert await fallback.activate(db, pilot.cfg, conv, session) is None
        await db.commit()
        assert session.owner == "human"
        assert not await db.scalar(select(Legacy.id).where(Legacy.conversation_id == cid))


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
