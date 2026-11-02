"""Real PostgreSQL lifecycle checks; no real WhatsApp or model operations.

Run only with DATABASE_URL pointing to a disposable database whose name ends
in _customer_pilot_test. This module creates missing tables only in that database.
Use ``python -m pytest --noconftest tests/test_customer_pilot_postgres.py`` so the
application-wide conftest does not import/start unrelated integrations.
"""
from contextlib import asynccontextmanager
import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select, text

from app.core.database import Base, async_session_maker, engine
from app.models import Brand, Channel, Conversation, Customer, Message, MessageType, SenderType
from app.models.conversation import ConversationChannel
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task, PilotOutbound as Outbound
from app.services import customer_pilot as live


_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Requires disposable *_customer_pilot_test PostgreSQL database")]


def proposal(**changes):
    return dict(reply="Haan, aapke liye options dekhte hain.", memory_summary="Prefers Hinglish.",
                quote=None, design_ids=[], design_request=None, lead=None, resource_ids=[], button_ids=[], tasks=[], request_human=False, payment_offer=False, shipping_address=None) | changes


@pytest_asyncio.fixture
async def pilot(monkeypatch):
    # A second explicit check protects schema creation even if collection marks
    # are accidentally changed. Never creates, clears, or migrates production.
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        # The recovery notice has an hourly cap across all chats; notices other tests left behind must not count here.
        await conn.execute(text("UPDATE customer_pilot_runs SET created_at = created_at - interval '2 days' "
                                "WHERE proposal->>'_source' = 'recovery_notice' AND created_at > now() - interval '1 day'"))
    import importlib
    http_pool = importlib.import_module("app.integrations.http_pool")
    clients = importlib.import_module("app.integrations.whatsapp_client")
    qualification = importlib.import_module("app.services.qualification_live")
    state = NS(sent=[], uploads=[], fail=False, rejection=None, cfg={})

    class HTTP:
        @asynccontextmanager
        async def stream(self, method, url, **kwargs):
            # No remote assets are downloaded in lifecycle tests.
            yield NS(status_code=404)

        async def post(self, url, *, headers, json=None, data=None, files=None):
            if url == "https://invalid.test/media":
                state.uploads.append(files)
                return NS(status_code=200, json=lambda: {"id": "synthetic-media-id"})
            assert url == "https://invalid.test/messages"
            state.sent.append(json)
            if state.fail:
                raise TimeoutError("Synthetic ambiguous provider result")
            if state.rejection:
                return NS(status_code=400, json=lambda: state.rejection)
            return NS(status_code=200, json=lambda: {"messages": [{"id": "wamid.synthetic." + uuid4().hex}]})

    @asynccontextmanager
    async def pool(**kwargs):
        yield HTTP()

    async def config(_):
        return state.cfg

    monkeypatch.setattr(http_pool, "pooled_client", pool)
    monkeypatch.setattr(clients, "whatsapp_client_for", lambda _: NS(base_url="https://invalid.test", _get_headers=lambda: {}))
    monkeypatch.setattr(qualification, "_broadcast", AsyncMock())
    monkeypatch.setattr(live, "broadcast", AsyncMock())
    monkeypatch.setattr(live, "config", config)
    monkeypatch.setattr(live, "catalogue", lambda: [{"id": "approved-one", "name": "Synthetic design", "finish": "Black/gold", "image_url": "https://invalid.test/mockup.jpg", "website_url": "https://carboncraft.in/design/approved-one"}])

    async with async_session_maker() as db:
        brand = await db.scalar(select(Brand).where(Brand.slug == "carboncraft"))
        if not brand:
            brand = Brand(id=uuid4(), slug="carboncraft", name="Synthetic pilot brand")
            db.add(brand)
            await db.flush()
        channel = Channel(id=uuid4(), brand_id=brand.id, phone_number_id="synthetic-" + uuid4().hex,
                          channel_type=ConversationChannel.WHATSAPP, is_active=True)
        db.add(channel)
        await db.commit()
        state.brand_id, state.channel_id = brand.id, channel.id
    state.cfg.update(enabled=True, mode="simulation", model="gpt-6-astra", welcome_video=False, recipient="919" + str(uuid4().int)[:9],
                     brand_id=str(state.brand_id), channel_id=str(state.channel_id), since=(live.now() - timedelta(minutes=5)).isoformat())

    async def conversation(*, allowed=True):
        async with async_session_maker() as db:
            phone = state.cfg["recipient"] if allowed else "918" + str(uuid4().int)[:9]
            customer = await db.scalar(select(Customer).where(Customer.phone == "+" + phone))
            if not customer:
                customer = Customer(id=uuid4(), phone="+" + phone, name="Synthetic pilot fixture")
                db.add(customer)
            await db.flush()
            conv = Conversation(id=uuid4(), customer_id=customer.id, channel_id=state.channel_id,
                                brand_id=state.brand_id, channel=ConversationChannel.WHATSAPP,
                                started_at=live.now(), last_customer_message_at=live.now())
            db.add(conv)
            await db.commit()
            return conv.id

    async def incoming(cid, content="Hello", *, message_id=None, timestamp=None, interactive_reply_id=None):
        async with async_session_maker() as db:
            conv = (await db.execute(select(Conversation).where(Conversation.id == cid).with_for_update())).scalar_one()
            message = await db.get(Message, message_id) if message_id else None
            if message is None:
                message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER,
                                  message_type=MessageType.TEXT, content=content, created_at=live.now(),
                                  whatsapp_message_id="in.synthetic." + uuid4().hex)
                db.add(message)
                await db.flush()
            conv.last_customer_message_at = live.now()
            routed = await live.record_inbound(db, conv, await db.get(Channel, state.channel_id),
                                               await db.get(Brand, state.brand_id), await db.get(Customer, conv.customer_id),
                                               message, provider_timestamp=timestamp, interactive_reply_id=interactive_reply_id)
            await db.commit()
            return routed, message.id

    async def claim():
        async with async_session_maker() as db:
            return await live.claim(db)

    async def complete(job, value=None):
        async with async_session_maker() as db:
            return await live.complete(db, UUID(job["id"]), job["lease_token"], value or proposal(), "gpt-6-astra", 123)

    state.conversation, state.incoming, state.claim, state.complete = conversation, incoming, claim, complete
    yield state
    await engine.dispose()


async def test_allowlist_and_disabled_traffic_never_enroll(pilot):
    unrelated = await pilot.conversation(allowed=False)
    assert (await pilot.incoming(unrelated))[0] is False
    own = await pilot.conversation()
    for changed in [{"enabled": False}, {"channel_id": str(uuid4())}, {"brand_id": str(uuid4())},
                    {"mode": "live"}, {"model": "unapproved-model"}]:
        before = pilot.cfg.copy()
        pilot.cfg.update(changed)
        assert (await pilot.incoming(own))[0] is False
        pilot.cfg.clear()
        pilot.cfg.update(before)
    async with async_session_maker() as db:
        assert list(await db.scalars(select(Session).where(Session.conversation_id.in_([own, unrelated])))) == []
    assert await pilot.claim() is None
    assert pilot.sent == []


async def test_old_provider_timestamp_cannot_enroll(pilot):
    cid = await pilot.conversation()
    assert (await pilot.incoming(cid, timestamp=str(int((live.now() - timedelta(days=1)).timestamp()))))[0] is False
    assert await pilot.claim() is None


async def test_duplicate_inbound_and_new_message_coalesce_stale_lease(pilot):
    cid = await pilot.conversation()
    routed, mid = await pilot.incoming(cid, "Hello")
    assert routed
    assert (await pilot.incoming(cid, message_id=mid))[0]
    first = await pilot.claim()
    assert first and await pilot.claim() is None
    await pilot.incoming(cid, "Actually full service please")
    with pytest.raises(HTTPException) as error:
        await pilot.complete(first)
    assert error.value.status_code == 409
    latest = await pilot.claim()
    assert latest["id"] != first["id"]
    assert "Actually full service please" in latest["prompt"]
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        runs = list(await db.scalars(select(Run).where(Run.session_id == session.id)))
        assert len(runs) == 2
        assert (await db.get(Run, UUID(first["id"]))).status == "cancelled"
    assert pilot.sent == []


async def test_success_persists_quote_tasks_and_exact_catalogue_assets(pilot, monkeypatch):
    # Catalogue pictures now upload by media ID. Stub the remote bytes at the
    # media boundary, while still exercising upload, dispatch and audit state.
    from app.services import customer_pilot_media
    monkeypatch.setattr(customer_pilot_media, 'catalogue_image',
        AsyncMock(return_value=('synthetic-catalogue.jpg', b'synthetic-image-bytes')))
    cid = await pilot.conversation()
    await pilot.incoming(cid, "Full service, pickup, and a discount please")
    job = await pilot.claim()
    data = proposal(reply="Total: {{quote_total}}", quote=dict(tier="classic", service="full", custom=False, pickup=True, discount=500, payment_plan="advance"),
                    design_ids=["approved-one"], tasks=[dict(kind="order_simulation", title="Review test draft", summary="Full-service choice; no real order.")])
    assert (await pilot.complete(job, data))["status"] == "sent"
    assert len(pilot.sent) == 2
    assert all(message["to"] == pilot.cfg["recipient"] for message in pilot.sent)
    assert "Total: ₹3,399" in pilot.sent[0]["text"]["body"]
    assert "Private pilot" in pilot.sent[0]["text"]["body"]
    assert pilot.sent[1]["image"]["id"] == "synthetic-media-id"
    customer_pilot_media.catalogue_image.assert_awaited_once_with('https://invalid.test/mockup.jpg')
    assert "design preview" in pilot.sent[1]["image"]["caption"]
    assert "https://carboncraft.in/design/approved-one" in pilot.sent[1]["image"]["caption"]
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        assert run.quote["total_paise"] == 339900
        assert run.quote["pay_now_paise"] == 140000
        assert run.quote["balance_paise"] == 199900
        assert len(list(await db.scalars(select(Task).where(Task.run_id == run.id)))) == 1
        assert len(list(await db.scalars(select(Message).where(Message.conversation_id == cid, Message.sender_type == SenderType.AI)))) == 2
        await live.dispatch(db, run.id)
    assert len(pilot.sent) == 2
    with pytest.raises(HTTPException):
        await pilot.complete(job, data)


async def test_video_first_native_diy_and_buttons_have_trusted_payloads(pilot):
    pilot.cfg["welcome_video"] = True
    cid = await pilot.conversation()
    await pilot.incoming(cid, "How does the kit work?")
    job = await pilot.claim()
    result = await pilot.complete(job, proposal(reply="*DIY kit* mein guide included hai 🛠️", resource_ids=["self_transfer"], button_ids=["pricing", "human"]))
    assert result["status"] == "sent"
    assert len(pilot.sent) == 3
    assert pilot.sent[0]["type"] == "interactive"  # the tracked guide card, first for the base brain
    assert pilot.sent[0]["interactive"]["header"]["image"]["link"] == "https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg"
    assert pilot.sent[0]["interactive"]["action"]["parameters"]["url"].startswith("https://api-dashboard.carboncraft.in/api/v1/greeting-links/")
    assert "interactive" not in pilot.sent[1]
    assert pilot.sent[2]["video"]["link"] == "https://media.carboncraft.in/videos/self-transfer-v1.mp4"
    assert all("_resource" not in item for item in pilot.sent)
    async with async_session_maker() as db:
        media = (await db.execute(select(Message).where(Message.conversation_id == cid, Message.message_type == MessageType.VIDEO))).scalar_one()
        assert media.media_url.endswith("self-transfer-v1.mp4")
    await pilot.incoming(cid, "Price?")
    next_job = await pilot.claim()
    assert json.loads(next_job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n', 1)[1])['resources_already_sent'] == ['order_guide', 'self_transfer']
    await pilot.complete(next_job, proposal(reply="Self-transfer starts at *{{classic_self}}*."))
    assert len(pilot.sent) == 4
    assert pilot.sent[-1]["text"]["body"] == "Self-transfer starts at *₹2,999*."


async def test_message_burst_waits_then_uses_latest_revision(pilot):
    pilot.cfg["debounce_seconds"] = 6
    cid = await pilot.conversation()
    await pilot.incoming(cid, "Custom card")
    assert await pilot.claim() is None
    await pilot.incoming(cid, "Price?")
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        runs = (await db.execute(select(Run).join(Session).where(Session.conversation_id == cid))).scalars().all()
        for run in runs: run.created_at = live.now() - timedelta(seconds=7)
        await db.commit()
    assert await pilot.claim() is None  # a short line inside a burst waits the longer 12 s (D2)
    async with async_session_maker() as db:
        for run in (await db.execute(select(Run).join(Session).where(Session.conversation_id == cid))).scalars().all():
            run.created_at = live.now() - timedelta(seconds=13)
        await db.commit()
    job = await pilot.claim()
    assert job and "Custom card" in job["prompt"] and "Price?" in job["prompt"]


async def test_timeout_queues_one_internal_recovery_without_customer_notice(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid, "Advance details please")
    job = await pilot.claim()
    async with async_session_maker() as db:
        result = await live.fail_run(db, UUID(job["id"]), job["lease_token"], "model_timeout", {"elapsed_ms":45000})
        assert result["status"] == "retry_queued"
        run = await db.get(Run, UUID(job["id"]))
        assert run.error == "model_timeout" and run.latency_ms == 45000
        assert len(list(await db.scalars(select(Task).where(Task.run_id == run.id)))) == 0
        with pytest.raises(HTTPException):
            await live.fail_run(db, run.id, job["lease_token"], "model_timeout")
    assert pilot.sent == []


@pytest.mark.parametrize("invalid", [
    {"design_ids": ["invented-design"]}, {"reply": "Pay ₹1"},
    {"reply": "Send your payment to https://invalid.test"}, {"tool": "create_order"},
    {"quote": {"tier": "classic", "service": "self", "custom": False,
               "pickup": False, "discount": 501, "payment_plan": "advance"}},
])
async def test_untrusted_proposals_recover_privately_without_any_effect(pilot, invalid):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(**invalid)))["status"] == "retry_queued"
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        assert run.error == "invalid_proposal" and run.quote is None
        if "design_ids" not in invalid:
            diagnostics = run.proposal["_runtime"]["validation_errors"]
            assert diagnostics and all(set(item) == {"field", "type"} for item in diagnostics)
        tasks = list(await db.scalars(select(Task).where(Task.run_id == run.id)))
        assert tasks == []
    assert pilot.sent == []


async def test_human_takeover_invalidates_inflight_inference(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    async with async_session_maker() as db:
        await db.execute(select(Conversation).where(Conversation.id == cid).with_for_update())
        assert await live.human_takeover(db, cid)
        await db.commit()
    with pytest.raises(HTTPException) as error:
        await pilot.complete(job)
    assert error.value.status_code == 409
    assert (await pilot.incoming(cid, "Another question"))[0] is True
    assert await pilot.claim() is None
    assert pilot.sent == []


async def test_stop_cancels_work_and_does_not_implicitly_resume(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    await pilot.incoming(cid, "STOP")
    with pytest.raises(HTTPException):
        await pilot.complete(job)
    await pilot.incoming(cid, "Hi again")
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (session.status, session.owner) == ("stopped", "human")
    assert pilot.sent == []


async def test_ambiguous_send_never_retries_or_sends_remaining_media(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    pilot.fail = True
    assert (await pilot.complete(job, proposal(design_ids=["approved-one"])))["status"] == "unknown"
    pilot.fail = False
    async with async_session_maker() as db:
        await live.dispatch(db, UUID(job["id"]))
        rows = list(await db.scalars(select(Outbound).where(Outbound.run_id == UUID(job["id"])).order_by(Outbound.ordinal)))
        assert [r.status for r in rows] == ["unknown", "cancelled"]
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (session.status, session.owner) == ("paused", "human")
    await pilot.incoming(cid, "Did it work?")
    assert await pilot.claim() is None
    assert len(pilot.sent) == 1


async def test_send_window_and_emergency_switch_are_rechecked(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    async with async_session_maker() as db:
        # Provider-derived pilot inbound time is authoritative; an inbox touch
        # or delayed event must not extend the permissible response window.
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.last_inbound_at = live.now() - timedelta(hours=23, minutes=1)
        await db.commit()
    assert (await pilot.complete(job))["status"] == "cancelled"
    assert pilot.sent == []
    await pilot.incoming(cid, "A fresh inbound")
    second = await pilot.claim()
    pilot.cfg["enabled"] = False
    assert (await pilot.complete(second))["status"] == "cancelled"
    assert (await pilot.incoming(cid, "Paused routing stays with humans"))[0] is True
    assert await pilot.claim() is None
    assert pilot.sent == []


async def test_expired_worker_lease_is_not_automatically_reissued(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        run.leased_until = live.now() - timedelta(seconds=1)
        await db.commit()
    assert await pilot.claim() is None
    with pytest.raises(HTTPException):
        await pilot.complete(job)
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        assert (run.status, run.error) == ("failed", "worker_lease_expired")
    assert pilot.sent == []


async def test_takeover_between_durable_attempt_and_http_prevents_send(pilot, monkeypatch):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    original_lock = live.lock_session
    takeover_done = False

    async def race_lock(db, sid):
        nonlocal takeover_done
        if not takeover_done:
            # A distinct real PostgreSQL transaction observes the committed
            # marker, then claims ownership before the second dispatch lock.
            async with async_session_maker() as other:
                attempting = await other.scalar(select(Outbound.id).where(
                    Outbound.run_id == UUID(job["id"]), Outbound.status == "attempting"))
                if attempting:
                    await other.execute(select(Conversation).where(Conversation.id == cid).with_for_update())
                    await live.human_takeover(other, cid)
                    await other.commit()
                    takeover_done = True
        return await original_lock(db, sid)

    monkeypatch.setattr(live, "lock_session", race_lock)
    assert (await pilot.complete(job))["status"] == "cancelled"
    assert takeover_done and pilot.sent == []


async def test_interrupted_attempt_is_not_reported_as_delivered(pilot, monkeypatch):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    original_dispatch = live.dispatch
    monkeypatch.setattr(live, "dispatch", AsyncMock())
    assert (await pilot.complete(job))["status"] == "sending"
    async with async_session_maker() as db:
        row = await db.scalar(select(Outbound).where(Outbound.run_id == UUID(job["id"])))
        row.status = "attempting"  # Process died after commit, before provider result.
        await db.commit()
    monkeypatch.setattr(live, "dispatch", original_dispatch)
    async with async_session_maker() as db:
        await live.dispatch(db, UUID(job["id"]))
        run = await db.get(Run, UUID(job["id"]), populate_existing=True)
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert run.status in {"unknown", "failed"}
        assert session.owner == "human"
    assert pilot.sent == []


async def test_parallel_claims_issue_exactly_one_current_lease(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    jobs = await asyncio.gather(*[pilot.claim() for _ in range(6)])
    claimed = [job for job in jobs if job]
    assert len(claimed) == 1
    assert (await pilot.complete(claimed[0]))["status"] == "sent"
    assert len(pilot.sent) == 1


async def test_expired_sending_attempt_pauses_for_reconciliation(pilot, monkeypatch):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    monkeypatch.setattr(live, "dispatch", AsyncMock())
    await pilot.complete(job)
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        run.leased_until = live.now() - timedelta(seconds=1)
        row = await db.scalar(select(Outbound).where(Outbound.run_id == run.id))
        row.status = "attempting"
        await db.commit()
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job["id"]))
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        row = await db.scalar(select(Outbound).where(Outbound.run_id == run.id))
        assert run.status in {"unknown", "failed"}
        assert (session.status, session.owner) == ("paused", "human")
        assert row.status == "unknown"
    await pilot.incoming(cid, "Please continue")
    assert await pilot.claim() is None
    assert pilot.sent == []


async def test_new_inbound_cancels_unattempted_send_without_later_false_pause(pilot, monkeypatch):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    original_dispatch = live.dispatch
    monkeypatch.setattr(live, 'dispatch', AsyncMock())
    await pilot.complete(job)
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        run.leased_until = live.now() - timedelta(seconds=1)
        await db.commit()
    await pilot.incoming(cid, 'Actually, I want self-transfer')
    monkeypatch.setattr(live, 'dispatch', original_dispatch)
    next_job = await pilot.claim()
    assert next_job
    await pilot.complete(next_job)
    async with async_session_maker() as db:
        assert (await db.get(Run, UUID(job['id']))).status == 'cancelled'
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert session.status == 'active' and session.owner == 'pilot'


async def test_worker_http_endpoints_require_exact_private_bearer(pilot):
    import hashlib
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.api.customer_pilot import router

    app = FastAPI()
    app.include_router(router)
    token = "synthetic-worker-only-" + uuid4().hex
    pilot.cfg.update(enabled=False, token_sha256=hashlib.sha256(token.encode()).hexdigest())
    routes = [
        ("/internal/customer-pilot/claim", None),
        (f"/internal/customer-pilot/jobs/{uuid4()}/complete", dict(
            lease_token="a" * 32, proposal=proposal(), model="gpt-6-astra", latency_ms=1)),
        (f"/internal/customer-pilot/jobs/{uuid4()}/fail", dict(lease_token="a" * 32, error_code="test_error")),
    ]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://isolated.test") as client:
        for headers in [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic " + token}]:
            for path, body in routes:
                response = await client.post(path, headers=headers, json=body)
                assert response.status_code == 401, (path, response.text)
                assert token not in response.text
        response = await client.post(routes[0][0], headers={"Authorization": "Bearer " + token})
        assert response.status_code == 200
        assert response.json() == {"job": None}
        # Missing server-side configuration cannot accept even the prior token.
        pilot.cfg.pop("token_sha256")
        response = await client.post(routes[0][0], headers={"Authorization": "Bearer " + token})
        assert response.status_code == 401
    assert pilot.sent == []


async def test_admin_review_and_controls_require_actual_admin_identity(pilot):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.api.admin.customer_pilot import router
    from app.models import Agent, AgentRole
    from app.services.auth_service import auth_service

    app = FastAPI()
    app.include_router(router, prefix="/admin")
    tokens = {}
    async with async_session_maker() as db:
        for role in [AgentRole.ADMIN, AgentRole.AGENT, AgentRole.VIEWER]:
            agent = Agent(id=uuid4(), email=uuid4().hex + "@invalid.test", password_hash="unused-synthetic",
                          name="Synthetic access-control fixture", role=role, is_active=True)
            db.add(agent)
            tokens[role] = auth_service.create_access_token(agent.id, agent.email, role.value)
        await db.commit()
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        sid = session.id
    routes = [
        ("GET", "/admin/customer-pilot", None),
        ("POST", f"/admin/customer-pilot/sessions/{sid}/control", {"action": "pause"}),
        ("POST", f"/admin/customer-pilot/tasks/{uuid4()}/resolve", {"note": "Synthetic outcome"}),
    ]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://isolated.test") as client:
        for method, path, body in routes:
            response = await client.request(method, path, json=body)
            assert response.status_code == 401
        for role in [AgentRole.AGENT, AgentRole.VIEWER]:
            for method, path, body in routes:
                response = await client.request(method, path, json=body, headers={"Authorization": "Bearer " + tokens[role]})
                assert response.status_code == 403, (role, path, response.text)
        headers = {"Authorization": "Bearer " + tokens[AgentRole.ADMIN]}
        overview = await client.get(routes[0][1], headers=headers)
        assert overview.status_code == 200
        assert overview.json()["recipient_masked"].endswith(pilot.cfg["recipient"][-4:])
        response = await client.post(routes[1][1], json=routes[1][2], headers=headers)
        assert response.status_code == 200
        assert response.json() == {"status": "paused"}
    async with async_session_maker() as db:
        session = await db.get(Session, sid)
        assert (session.status, session.owner) == ("paused", "human")
    assert pilot.sent == []


_PAYMENT_ADDRESS = dict(name='Test Recipient',address_line1='1 Test Street',address_line2=None,
                        city='Nashik',state='Maharashtra',postal_code='422003',country='India')
_PAYMENT_SPEC = dict(tier='classic',service='full',custom=True,pickup=True,discount=500,payment_plan='advance')


def enable_test_payments(pilot):
    # Synthetic merchant only. No provider endpoints are reached by this suite.
    pilot.cfg.update(real_payments=True,native_payment={'ready':True,'configuration_name':'synthetic',
        'product':{'catalog_id':'123456789','retailer_id':'synthetic-card'}})


async def payment_offer(pilot, cid):
    await pilot.incoming(cid, 'Please send the payment request to this address')
    job = await pilot.claim()
    await pilot.complete(job, proposal(reply='Please check your payment details below.',quote=_PAYMENT_SPEC,
        payment_offer=True,shipping_address=_PAYMENT_ADDRESS))
    return job


@pytest.mark.parametrize("confirmation", ["Confirm payment", "Confirm order", "yes", "send link"])
async def test_real_payment_requires_scoped_confirmation_and_is_not_reissued(pilot, confirmation):
    from app.models import Payment,Order
    enable_test_payments(pilot)
    cid=await pilot.conversation()
    async with async_session_maker() as db:
        channel=await db.get(Channel,pilot.channel_id)
        pilot.cfg['native_payment']['phone_number_id']=channel.phone_number_id
    offer=await payment_offer(pilot,cid)
    async with async_session_maker() as db:
        assert not list(await db.scalars(select(Order).where(Order.conversation_id==cid)))
    assert pilot.sent[-1]['type']=='text'
    assert 'Confirm payment' in pilot.sent[-1]['text']['body']
    offer_id='pilot:pay:'+offer['id']
    await pilot.incoming(cid,confirmation)
    assert await pilot.claim() is None
    payload=pilot.sent[-1]
    assert payload['interactive']['type']=='order_details'
    assert payload['interactive']['action']['parameters']['total_amount']['value']==140000
    assert '_payment_id' not in payload
    async with async_session_maker() as db:
        order=(await db.execute(select(Order).where(Order.conversation_id==cid))).scalar_one()
        payment=(await db.execute(select(Payment).where(Payment.order_id==order.id))).scalar_one()
        assert int(order.amount)==4399 and int(payment.amount)==1400
        assert order.flagged_for_review and order.advance_paid==0
        assert payment.gateway_response['dispatch_state']=='sent'
        assert payment.gateway_response['quote']['pickup_fee_paise']==40000
        assert payment.brand_id==order.brand_id==pilot.brand_id
    await pilot.incoming(cid,'Confirm & pay',interactive_reply_id=offer_id)
    assert await pilot.claim() is None
    assert 'already exists' in pilot.sent[-1]['text']['body']
    assert len([p for p in pilot.sent if p.get('interactive',{}).get('type')=='order_details'])==1


async def test_payment_confirmation_cannot_cross_session_or_survive_new_quote(pilot):
    from app.models import Order
    enable_test_payments(pilot)
    cid=await pilot.conversation()
    offer=await payment_offer(pilot,cid)
    await pilot.incoming(cid,'Change to self-transfer')
    await pilot.complete(await pilot.claim())
    await pilot.incoming(cid,'Confirm & pay',interactive_reply_id='pilot:pay:'+offer['id'])
    assert await pilot.claim() is None
    assert 'no longer current' in pilot.sent[-1]['text']['body']
    other=await pilot.conversation()
    await pilot.incoming(other,'Confirm & pay',interactive_reply_id='pilot:pay:'+offer['id'])
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        assert not list(await db.scalars(select(Order).where(Order.conversation_id.in_([cid,other]))))


async def test_yes_without_immediately_preceding_payment_offer_never_charges(pilot):
    from app.models import Order
    enable_test_payments(pilot)
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Can you show the designs?')
    await pilot.complete(await pilot.claim(), proposal(reply='Would you like a black card?'))
    await pilot.incoming(cid, 'yes')
    job = await pilot.claim()
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert not (run.proposal or {}).get('_payment_confirmation')
    await pilot.complete(job, proposal(reply='Here is a black card.', design_ids=['approved-one']))
    async with async_session_maker() as db:
        assert not list(await db.scalars(select(Order).where(Order.conversation_id == cid)))


async def test_payment_disabled_or_incomplete_never_creates_commercial_objects(pilot):
    from app.models import Order
    cid=await pilot.conversation()
    await payment_offer(pilot,cid)
    assert 'simulated' in pilot.sent[-1]['text']['body']
    enable_test_payments(pilot)
    await pilot.incoming(cid,'Pay')
    await pilot.complete(await pilot.claim(),proposal(payment_offer=True,quote=_PAYMENT_SPEC))
    assert 'payment setup is being checked' in pilot.sent[-1]['text']['body']
    async with async_session_maker() as db:
        assert not list(await db.scalars(select(Order).where(Order.conversation_id==cid)))


async def test_meta_rejection_retains_safe_fields_without_echoed_secrets_or_retry(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    job = await pilot.claim()
    pilot.rejection = {'error': {'code': 100, 'error_subcode': 2494018, 'type': 'OAuthException',
        'message': 'beneficiaries is required. Customer Example Name +919876543210 test@example.invalid',
        'error_data': {'details': 'Invalid parameters access_token=EAAsyntheticPrivateToken https://private.invalid/secret cvv=123'},
        'fbtrace_id': 'private-trace-value'}}
    # A 4xx with an error body is Meta refusing the message: known-unsent, not uncertain, and no pause.
    assert (await pilot.complete(job))['status'] == 'failed'
    count = len(pilot.sent)
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        diagnostic = run.proposal['_provider_error']
        assert diagnostic == {'http_status': 400, 'code': 100, 'error_subcode': 2494018,
            'type': 'OAuthException', 'fields': ['beneficiaries', 'parameters'], 'reason': 'required_field_missing'}
        out = await db.scalar(select(Outbound).where(Outbound.run_id == run.id))
        assert out.payload['_provider_error'] == diagnostic and out.status == 'rejected'
        session = await db.get(Session, run.session_id)
        assert session.owner == 'pilot' and session.status == 'active'
        await live.dispatch(db, run.id)
    assert len(pilot.sent) == count


async def test_native_payment_uncertain_send_is_durable_and_cannot_retry(pilot):
    from app.models import Payment,Order
    enable_test_payments(pilot)
    cid=await pilot.conversation()
    async with async_session_maker() as db:
        pilot.cfg['native_payment']['phone_number_id']=(await db.get(Channel,pilot.channel_id)).phone_number_id
    offer=await payment_offer(pilot,cid)
    _, mid = await pilot.incoming(cid,'Confirm & pay',interactive_reply_id='pilot:pay:'+offer['id'])
    pilot.fail=True
    assert await pilot.claim() is None
    calls=len(pilot.sent)
    async with async_session_maker() as db:
        payment=(await db.execute(select(Payment).join(Order).where(Order.conversation_id==cid))).scalar_one()
        assert payment.gateway_response['dispatch_state']=='unknown'
        run=await db.scalar(select(Run).where(Run.message_id == mid))
        assert run.status=='unknown'
        await live.dispatch(db,run.id)
    assert len(pilot.sent)==calls


async def test_fresh_test_hides_old_context_but_keeps_history_and_invalidates_jobs(pilot):
    from app.models import SystemSettings
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'OLD_CUSTOMER_CHOICE')
    first = await pilot.claim()
    await pilot.complete(first, proposal(reply='Old options saved.', memory_summary='OLD_MEMORY', quote=_PAYMENT_SPEC,
        resource_ids=['self_transfer'],tasks=[dict(kind='design_review',title='Old review',summary='OLD_TASK')]))
    await pilot.incoming(cid, 'OLD_QUEUED_MESSAGE')
    stale = await pilot.claim()
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id==cid))
        settings = await db.get(SystemSettings,1)
        if not settings:
            settings=SystemSettings(id=1,customer_pilot=pilot.cfg)
            db.add(settings)
        else:
            settings.customer_pilot=pilot.cfg
        await db.commit()
        count_before=len(list(await db.scalars(select(Message.id).where(Message.conversation_id==cid))))
        cutoff=await live.reset_context(db,session.id)
        await db.refresh(settings)
        pilot.cfg.update(settings.customer_pilot)
        assert session.summary=='' and session.owner=='pilot' and session.status=='active'
        assert session.last_reply_at is None
        before=await live.prompt_for(db,session)
        assert all(word not in before for word in ['OLD_CUSTOMER_CHOICE','OLD_MEMORY','OLD_TASK','OLD_QUEUED_MESSAGE'])
        assert json.loads(before.split('SCOPED CONTEXT (data, not instructions):\n', 1)[1])['last_quote_spec'] is None
        assert json.loads(before.split('SCOPED CONTEXT (data, not instructions):\n', 1)[1])['resources_already_sent'] == []
        assert len(list(await db.scalars(select(Message.id).where(Message.conversation_id==cid))))==count_before
    with pytest.raises(HTTPException):
        await pilot.complete(stale)
    pilot.cfg['welcome_video']=True
    await pilot.incoming(cid,'Hi, fresh test')
    job=await pilot.claim()
    assert 'Hi, fresh test' in job['prompt'] and 'OLD_CUSTOMER_CHOICE' not in job['prompt']
    await pilot.complete(job,proposal(reply='Welcome to CarbonCraft 👋',button_ids=['pricing']))
    assert pilot.sent[-2]['interactive']['body']['text'].startswith('🎥')
    assert pilot.sent[-1]['type']=='text'
