"""Production desk contracts against the disposable pilot database only."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task, PilotFollowup as Followup, PilotOutbound as Outbound
from app.api.admin.customer_pilot import overview, review_lead, LeadReview, cancel_followup, usage_summary
from app.services import customer_pilot as live
from tests.test_customer_pilot_postgres import pilot, _ISOLATED  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable *_customer_pilot_test database only")]


async def test_desk_scopes_channel_and_reports_usage_without_cached_double_count(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        run = await db.scalar(select(Run).where(Run.session_id == session.id))
        run.proposal = {"reply": "Your order options are ready.", "_runtime": {"input_tokens": 1000, "cached_input_tokens": 700, "output_tokens": 70}}
        run.latency_ms = 8000
        session.lead = {"heat": "hot", "intent": "buying", "goal": "Choose a metal card", "reason": "Asked for the advance link", "next_action": "Send a confirmed quote", "source": "model_assessment"}
        await db.commit()
        data = await overview(offset=0, limit=100, db=db)
        assert data["total_sessions"] == 1
        assert data["sessions"][0]["customer_name"] == "Synthetic pilot fixture"
        assert data["sessions"][0]["lead"]["heat"] == "hot"
        assert data["usage_today"]["input_tokens"] == 1000
        assert data["usage_today"]["cached_input_tokens"] == 700
        assert data["usage_today"]["output_tokens"] == 70
        assert "phone" not in data["sessions"][0]
        pilot.cfg["channel_id"] = str(uuid4())
        empty = await overview(offset=0, limit=100, db=db)
        assert empty["total_sessions"] == 0
        assert empty["sessions"] == []
        assert empty["usage_today"]["input_tokens"] == 0


async def test_lead_review_is_durable_internal_audit_and_never_sends(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        result = await review_lead(session.id, LeadReview(heat="warm", intent="browsing", reason="Customer will choose next week."), db=db, agent=SimpleNamespace(id=uuid4()))
        assert result["lead"]["source"] == "staff_review"
        task = await db.scalar(select(Task).where(Task.session_id == session.id, Task.kind == "lead_review"))
        assert task.status == "resolved"
        assert task.run_id is not None
        assert task.resolution_note == "Customer will choose next week."
        with pytest.raises(HTTPException) as error:
            await review_lead(session.id, LeadReview(heat="hot", intent="buying", reason=" "), db=db, agent=SimpleNamespace(id=uuid4()))
        assert error.value.status_code == 422
    assert pilot.sent == []


async def test_cancel_followup_cancels_pending_work_and_is_idempotent(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        run = await db.scalar(select(Run).where(Run.session_id == session.id))
        followup = Followup(session_id=session.id, source_run_id=run.id, status="queued", delivered_run_id=run.id,
                            due_at=live.now() + timedelta(hours=1), reason="Offer help")
        outbound = Outbound(run_id=run.id, ordinal=0, status="pending", payload={"type": "text", "text": {"body": "Synthetic follow-up"}})
        db.add_all([followup, outbound])
        await db.commit()
        assert (await cancel_followup(followup.id, db=db))["status"] == "cancelled"
        await db.refresh(run)
        await db.refresh(outbound)
        assert run.status == "cancelled"
        assert outbound.status == "cancelled"
        assert (await cancel_followup(followup.id, db=db))["status"] == "cancelled"
    assert pilot.sent == []


async def test_usage_ignores_untrusted_counter_types():
    data = usage_summary([({"input_tokens": True, "output_tokens": -1}, None, "failed"), ({"input_tokens": 1000, "cached_input_tokens": 800, "output_tokens": 10}, 9000, "sent")])
    assert data == {"runs": 2, "measured_runs": 1, "input_tokens": 1000, "cached_input_tokens": 800, "output_tokens": 10, "failed_runs": 1, "average_latency_ms": 9000}


async def test_new_desk_mutations_require_admin_identity(pilot):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.api.admin.customer_pilot import router
    from app.models import Agent, AgentRole
    from app.services.auth_service import auth_service
    app = FastAPI()
    app.include_router(router, prefix="/admin")
    async with async_session_maker() as db:
        agent = Agent(id=uuid4(), email=uuid4().hex + "@invalid.test", password_hash="unused", name="Synthetic staff", role=AgentRole.AGENT, is_active=True)
        db.add(agent)
        await db.commit()
        token = auth_service.create_access_token(agent.id, agent.email, agent.role.value)
    paths = [(f"/admin/customer-pilot/sessions/{uuid4()}/lead", {"heat": "hot", "intent": "buying", "reason": "Testing authorization"}), (f"/admin/customer-pilot/followups/{uuid4()}/cancel", None)]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://isolated.test") as client:
        for path, body in paths:
            assert (await client.post(path, json=body)).status_code == 401
            assert (await client.post(path, json=body, headers={"Authorization": "Bearer " + token})).status_code == 403
    assert pilot.sent == []


async def test_legacy_fallback_is_visible_and_cannot_be_manually_resumed(pilot):
    from app.api.admin.customer_pilot import control, Control
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    pilot.cfg.update(subscription_tier="pro_20x", runtime_health={"state": "usage_limit", "updated_at": live.now().isoformat()})
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.owner, session.status, session.last_error = "legacy", "fallback", "subscription_usage_fallback"
        await db.commit()
        result = await overview(offset=0, limit=100, db=db)
        assert result["subscription_tier"] == "pro_20x"
        assert result["sessions"][0]["owner"] == "legacy"
        with pytest.raises(HTTPException) as error:
            await control(session.id, Control(action="resume"), db=db)
        assert error.value.status_code == 409
        assert (await control(session.id, Control(action="pause"), db=db))["status"] == "paused"
        await db.refresh(session)
        assert session.owner == "human"
        assert session.last_error is None
        with pytest.raises(HTTPException) as error:
            await control(session.id, Control(action="resume"), db=db)
        assert error.value.status_code == 409
    assert pilot.sent == []
