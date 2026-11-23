"""Authenticated sales/support desk. Display evidence separately from lead judgments."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task, PilotDesignJob as DesignJob, PilotFollowup as Followup
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.order import Order
from app.models.payment import Payment
from app.services import customer_pilot as pilot
from app.services import customer_pilot_lessons as lessons
from app.services.customer_pilot_followup_view import recent_by_session as recent_followups

router = APIRouter(prefix="/customer-pilot", tags=["Sales and support desk"], dependencies=[Depends(require_admin)])


@router.get('/handback-waiting')
async def handback_waiting(db=Depends(get_db)):
    """Read-only bounded ownership desk; no model work or historical replay."""
    from app.models import Agent
    from app.services import customer_pilot_handback as handback
    cfg = await pilot.config(db)
    rows = (await db.execute(select(Session, Conversation, Customer, Agent.name)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .join(Customer, Customer.id == Conversation.customer_id)
        .outerjoin(Agent, Agent.id == Conversation.assigned_to_id)
        .where(Conversation.brand_id == cfg.get('brand_id'),
            Conversation.channel_id == cfg.get('channel_id'),
            Session.owner == 'human', Session.status != 'stopped',
            Conversation.status != 'closed')
        .order_by(Session.handback_state['waiting_since'].astext.asc().nullslast(),
            Session.last_inbound_at.asc().nullslast()).limit(100))).all()
    items = []
    for session, conv, customer, assigned in rows:
        if not await pilot.scoped(db, cfg, conv):
            continue
        items.append({'conversation_id': str(conv.id), 'customer_name': customer.name,
            'owner': session.owner, 'session_status': session.status,
            'assigned_to': assigned, 'handling': handback.view(session, cfg),
            'last_inbound_at': session.last_inbound_at, 'needs_attention': conv.needs_attention})
    return {'enabled': handback.enabled(cfg), 'limit': 100, 'items': items}


@router.get('/pickups')
async def pickups(db=Depends(get_db)):
    from app.models.order_pickup import OrderPickupTask
    cfg = await pilot.config(db)
    rows = (await db.execute(select(OrderPickupTask, Order, Customer)
        .join(Order, Order.id == OrderPickupTask.order_id).join(Customer, Customer.id == Order.customer_id)
        .where(Order.brand_id == cfg.get('brand_id'), OrderPickupTask.status.notin_(['completed', 'cancelled']))
        .order_by(OrderPickupTask.created_at).limit(100))).all()
    from app.models.shiprocket_pickup import ShiprocketPickupIntent
    from app.services.shiprocket_pickup_service import view as pickup_view
    order_ids = [o.id for t, o, c in rows]
    forward = {intent.order_id: pickup_view(intent) for intent in await db.scalars(
        select(ShiprocketPickupIntent).where(ShiprocketPickupIntent.order_id.in_(order_ids)))} if order_ids else {}
    return [{'id': t.id, 'order_id': o.id, 'order_number': o.order_number,
        'customer_name': c.name, 'phone': c.phone, 'status': t.status,
        'notice_state': t.notice_state, 'created_at': t.created_at,
        'note': t.resolution_note, 'forward_intent': forward.get(o.id)} for t, o, c in rows]


class PickupAction(BaseModel):
    action: Literal['verify_address', 'complete', 'cancel']
    note: str = Field(min_length=5, max_length=1200)


@router.post('/pickups/{task_id}')
async def pickup_action(task_id: UUID, body: PickupAction, db=Depends(get_db)):
    from app.models.order_pickup import OrderPickupTask
    from app.services.order_pickup_workflow import sync_order, address_digest, eligible
    cfg = await pilot.config(db)
    if len(body.note.strip()) < 5:
        raise HTTPException(422, 'Record the call outcome or courier reference')
    row = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.id == task_id))
    if not row:
        raise HTTPException(404, 'Pickup request not found')
    order = await db.scalar(select(Order).where(Order.id == row.order_id,
        Order.brand_id == cfg.get('brand_id')).with_for_update())
    if not order:
        raise HTTPException(404, 'Pickup request not found')
    from app.models.shiprocket_pickup import ShiprocketPickupIntent
    if await db.scalar(select(ShiprocketPickupIntent.id).where(ShiprocketPickupIntent.order_id == order.id)):
        raise HTTPException(409, 'This pickup has an automatic collection record. Review its current status before another booking.')
    original_digest = row.address_digest
    task = await sync_order(db, order)
    if body.action != 'cancel' and (not eligible(order) or not address_digest(order)):
        raise HTTPException(409, 'Verified payment and a complete saved address are required')
    if body.action == 'verify_address':
        if task.status != 'verify_address' or original_digest != address_digest(order):
            raise HTTPException(409, 'Address changed or request is no longer awaiting verification. Refresh and review.')
        task.status = 'ready_for_booking'
    elif body.action == 'complete':
        if task.status != 'ready_for_booking':
            raise HTTPException(409, 'Verify the pickup address first')
        task.status = 'completed'
    else:
        task.status = 'cancelled'
    task.resolution_note = pilot.redact_sensitive_text(body.note.strip())
    await db.commit()
    return {'status': task.status}


def safe_text(value):
    return pilot.redact_sensitive_text(str(value)) if value else None


def safe_lead(value):
    if not isinstance(value, dict):
        return None
    result = {key: value.get(key) for key in ("heat", "intent", "source", "updated_at")}
    for key in ("goal", "reason", "next_action"):
        result[key] = safe_text(value.get(key))
    if isinstance(value.get("model_suggestion"), dict):
        # One level only; suggestions are descriptive, never executable.
        suggestion = {k: v for k, v in value["model_suggestion"].items() if k != "model_suggestion"}
        result["model_suggestion"] = safe_lead(suggestion)
    return result


def usage_summary(rows):
    """Recorded text-inference usage; cached input is a subset, not extra tokens."""
    usage = {"runs": len(rows), "measured_runs": 0, "input_tokens": 0, "cached_input_tokens": 0,
             "output_tokens": 0, "failed_runs": 0, "average_latency_ms": None}
    latencies = []
    for metrics, latency, status in rows:
        metrics = metrics if isinstance(metrics, dict) else {}
        if type(metrics.get("input_tokens")) is int:
            usage["measured_runs"] += 1
        for key in ("input_tokens", "cached_input_tokens", "output_tokens"):
            value = metrics.get(key)
            if type(value) is int and 0 <= value < 1_000_000_000:
                usage[key] += value
        if status in {"failed", "error", "unknown"}:
            usage["failed_runs"] += 1
        if latency is not None:
            latencies.append(latency)
    if latencies:
        usage["average_latency_ms"] = round(sum(latencies) / len(latencies))
    return usage


@router.get("")
async def overview(offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100), db=Depends(get_db)):
    cfg = await pilot.config(db)
    # Never blend another brand/channel's sessions into the active desk.
    filters = [Conversation.channel_id == cfg.get("channel_id"), Conversation.brand_id == cfg.get("brand_id")]
    base = select(Session, Conversation, Customer).join(Conversation, Conversation.id == Session.conversation_id).join(Customer, Customer.id == Conversation.customer_id).where(*filters)
    total = await db.scalar(select(func.count()).select_from(Session).join(Conversation, Conversation.id == Session.conversation_id).where(*filters))
    rows = (await db.execute(base.order_by(Session.updated_at.desc(), Session.id).offset(offset).limit(limit))).all()
    ids = [s.id for s, _, _ in rows]
    conv_ids = [c.id for _, c, _ in rows]
    tasks = (await db.execute(select(Task).where(Task.session_id.in_(ids)).order_by(case((Task.status.in_(["resolved", "cancelled"]), 1), else_=0), Task.created_at.desc()).limit(500))).scalars().all()
    task_counts = dict((await db.execute(select(Task.session_id, func.count()).where(Task.session_id.in_(ids), Task.status.notin_(["resolved", "cancelled"])).group_by(Task.session_id))).all())
    followups = await recent_followups(db, ids)
    runs = (await db.execute(select(Run).where(Run.session_id.in_(ids)).order_by(Run.created_at.desc()).limit(100))).scalars().all()
    latest = (await db.execute(select(Run).where(Run.session_id.in_(ids)).distinct(Run.session_id).order_by(Run.session_id, Run.created_at.desc()))).scalars().all()
    latest_by_session = {r.session_id: r for r in latest}
    designs = (await db.execute(select(DesignJob).where(DesignJob.session_id.in_(ids)).order_by(DesignJob.created_at.desc()).limit(200))).scalars().all()
    orders = (await db.execute(select(Order).where(Order.conversation_id.in_(conv_ids), Order.brand_id == cfg.get("brand_id")).order_by(Order.created_at.desc()).limit(500))).scalars().all()
    payments = (await db.execute(select(Payment).where(Payment.order_id.in_([o.id for o in orders]), Payment.verified_at.is_not(None)))).scalars().all()
    verified_orders = {p.order_id for p in payments if p.status.value == "success"}
    assets = {item["id"]: item for item in pilot.catalogue()}
    today = datetime.now(ZoneInfo("Asia/Kolkata")).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    usage_rows = (await db.execute(select(Run.proposal["_runtime"], Run.latency_ms, Run.status).join(Session, Session.id == Run.session_id).join(Conversation, Conversation.id == Session.conversation_id).where(*filters, Run.created_at >= today).order_by(Run.created_at.desc()).limit(10000))).all()
    from app.models.customer_pilot_usage import PilotInferenceAttempt as Attempt, PilotQuotaSnapshot as QuotaSnapshot
    from app.services.customer_pilot_usage import summarize as summarize_attempts
    attempts = (await db.scalars(select(Attempt).join(Session, Session.id == Attempt.session_id)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .where(*filters, Attempt.created_at >= today).order_by(Attempt.created_at.desc()).limit(10000))).all()
    snapshots = (await db.scalars(select(QuotaSnapshot).order_by(QuotaSnapshot.created_at.desc()).limit(100))).all()
    attempt_usage = {**summarize_attempts(attempts), "since": today, "sample_capped": len(attempts) == 10000,
        "scope": "service_attempts_only", "legacy_usage_overlaps": True,
        "subscription_billing_conversion_known": False}
    sessions = []
    for s, conv, customer in rows:
        last = latest_by_session.get(s.id)
        record = {key: getattr(s, key) for key in ("id", "conversation_id", "status", "owner", "updated_at", "last_error", "last_inbound_at", "last_reply_at")}
        record.update({"summary": safe_text(s.summary), "customer_name": safe_text(customer.name) or "WhatsApp customer",
            "phone_masked": "•••• " + (customer.phone or "")[-4:], "needs_attention": bool(conv.needs_attention),
            "lead": safe_lead(getattr(s, "lead", None)),
            "open_task_count": task_counts.get(s.id, 0),
            "followups": followups.get(s.id, []),
            "last_action": {"status": last.status, "reply": safe_text((last.proposal or {}).get("rendered_reply", (last.proposal or {}).get("reply"))), "created_at": last.created_at} if last else None,
            "design_jobs": [{"id": d.id, "status": d.status, "brief": safe_text(d.brief), "finish_id": d.finish_id, "error": d.error, "created_at": d.created_at} for d in designs if d.session_id == s.id],
            "orders": [{"id": o.id, "order_number": o.order_number, "status": o.status.value, "payment_status": o.payment_status.value,
                "amount_inr": str(o.amount), "advance_paid_inr": str(o.advance_paid), "balance_paid_inr": str(o.balance_paid),
                "payment_verified": o.id in verified_orders, "details_received": o.card_details_submitted_at is not None,
                "address_received": bool(o.shipping_address), "needs_review": o.flagged_for_review} for o in orders if o.conversation_id == conv.id and o.customer_id == customer.id]})
        sessions.append(record)
    production = cfg.get("mode") == "production"
    mechanism = cfg.get("payment_mechanism", "native")
    from app.services.customer_pilot_learning import review_view
    from app.services.customer_pilot_review_store import review_state
    return {"enabled": cfg.get("enabled") is True, "configured": bool(cfg.get("channel_id") and (production or cfg.get("recipient"))),
        "learning_review": review_view(cfg, await review_state(db, cfg)),
        "recipient_masked": "•••• " + cfg["recipient"][-4:] if cfg.get("recipient") else None,
        "model": cfg.get("model"), "mode": "production" if production else "founder_pilot",
        "real_payments": bool(cfg.get("real_payments")), "native_payment_ready": bool(cfg.get("native_payment", {}).get("ready")),
        "payment_mechanism": mechanism, "payment_ready": bool(cfg.get("hosted_payment" if mechanism == "hosted_link" else "native_payment", {}).get("ready")),
        "sessions": sessions, "total_sessions": total, "offset": offset, "limit": limit,
        "usage_today": {**usage_summary(usage_rows), "since": today, "sample_capped": len(usage_rows) == 10000},
        "attempt_usage_today": attempt_usage,
        "quota_history": [{"at": q.created_at, "quota": q.quota} for q in snapshots],
        "runtime_health": cfg.get("runtime_health"),
        "subscription_tier": cfg.get("subscription_tier"),
        "tasks": [{key: safe_text(getattr(t, key)) if key in {"title", "summary", "resolution_note"} else getattr(t, key) for key in ("id", "session_id", "kind", "title", "summary", "status", "created_at", "resolution_note")} for t in tasks],
        "recent_runs": [{"id": r.id, "session_id": r.session_id, "status": r.status, "created_at": r.created_at,
            "reply": safe_text((r.proposal or {}).get("rendered_reply", (r.proposal or {}).get("reply"))), "quote": r.quote,
            "metrics": (r.proposal or {}).get("_runtime"),
            "designs": [assets.get(d, {"id": d}) for d in (r.proposal or {}).get("design_ids", [])],
            "tasks": (r.proposal or {}).get("tasks", []), "error": r.error, "latency_ms": r.latency_ms} for r in runs]}


class Control(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["pause", "resume"]


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=1, max_length=1200)


class LeadReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    heat: Literal["hot", "warm", "cold", "unknown"]
    intent: Literal["buying", "browsing", "support", "not_interested", "other"]
    reason: str = Field(min_length=1, max_length=400)


@router.post("/sessions/{session_id}/lead")
async def review_lead(session_id: UUID, body: LeadReview, db=Depends(get_db), agent=Depends(require_admin)):
    _, session = await pilot.lock_session(db, session_id)
    if not body.reason.strip():
        raise HTTPException(422, "A review reason is required")
    previous = dict(session.lead or {})
    latest_run = await db.scalar(select(Run).where(Run.session_id == session.id).order_by(Run.created_at.desc()).limit(1))
    if not latest_run:
        raise HTTPException(409, "A conversation run is required before reviewing its lead assessment")
    session.lead = {**previous, **body.model_dump(), "reason": safe_text(body.reason.strip()), "source": "staff_review",
        "reviewed_by": str(agent.id), "updated_at": datetime.now(timezone.utc).isoformat()}
    if body.heat not in {"hot", "warm"} or body.intent not in {"buying", "browsing"}:
        from app.services.customer_pilot_followups import cancel_one
        plans = (await db.execute(select(Followup).where(Followup.session_id == session.id,
            Followup.status.in_(["scheduled", "queued", "needs_review"])).with_for_update())).scalars().all()
        for plan in plans:
            await cancel_one(db, plan)
    # Durable internal audit evidence. Resolving a lead review sends no customer message.
    from app.services.customer_pilot_tasks import record_task
    await record_task(db, session, latest_run, kind="lead_review", title="Lead assessment reviewed", summary=f"Staff {agent.id} changed {previous.get('heat', 'unknown')}/{previous.get('intent', 'other')} to {body.heat}/{body.intent}.",
                status="resolved", resolution_note=safe_text(body.reason.strip()))
    await db.commit()
    return {"lead": safe_lead(session.lead)}


@router.post("/followups/{followup_id}/cancel")
async def cancel_followup(followup_id: UUID, db=Depends(get_db)):
    followup = await db.get(Followup, followup_id)
    if not followup:
        raise HTTPException(404, "Follow-up not found")
    await pilot.lock_session(db, followup.session_id)
    # Same conversation/session lock order as admission and delivery.
    followup = await db.scalar(select(Followup).where(Followup.id == followup_id).with_for_update().execution_options(populate_existing=True))
    if followup.status == "sent":
        raise HTTPException(409, "This follow-up was already sent")
    from app.services.customer_pilot_followups import cancel_one
    await cancel_one(db, followup)
    await db.commit()
    return {"status": followup.status}


@router.post("/sessions/{session_id}/control")
async def control(session_id: UUID, body: Control, db=Depends(get_db)):
    conv, session = await pilot.lock_session(db, session_id)
    from app.services import customer_pilot_handback as handback
    cfg = await pilot.config(db)
    if handback.enabled(cfg):
        if body.action == 'resume':
            if (session.status == 'stopped' or conv.status == 'closed' or pilot.runtime_blocked(cfg)
                or (cfg.get('runtime_health') or {}).get('state') in {'usage_limit', 'authentication'}
                or session.owner == 'legacy' or not await pilot.scoped(db, cfg, conv)):
                raise HTTPException(409, 'This conversation cannot resume automatically. Review its current state.')
            if not await handback.resume(db, conv, session, cfg, reason='admin_resume', recover_pending=True):
                raise HTTPException(409, 'A previous action needs delivery review before Mira can continue.')
        else:
            await handback.hold(db, conv, session, cfg, reason='Explicit pause from Agent Pilot')
        await db.commit()
        return {'status': session.status}
    if body.action == "resume":
        cfg = await pilot.config(db)
        if session.owner == "legacy" or session.status == "fallback":
            raise HTTPException(409, "The existing WhatsApp flow returns to Mira on a fresh customer message after capacity is ready")
        if pilot.runtime_blocked(cfg) or (cfg.get("runtime_health") or {}).get("state") in {"usage_limit", "authentication"}:
            raise HTTPException(409, "Mira is waiting for subscription capacity or authentication to recover")
        if not await pilot.scoped(db, cfg, conv):
            raise HTTPException(409, "Agent is disabled or its sender/recipient scope changed")
        await pilot.cancel_pending(db, session, "admin_resume")
        session.status, session.owner, session.last_error = "active", "pilot", None
    else:
        await pilot.cancel_pending(db, session, "admin_pause")
        session.status, session.owner = "paused", "human"
        if session.last_error == "subscription_usage_fallback":
            session.last_error = None
    await db.commit()
    return {"status": session.status}


@router.post("/tasks/{task_id}/resolve")
async def resolve(task_id: UUID, body: Resolution, db=Depends(get_db)):
    task = await db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Agent task not found")
    if not body.note.strip():
        raise HTTPException(422, "A staff outcome is required")
    task.status, task.resolution_note = "resolved", pilot.redact_sensitive_text(body.note.strip())
    task.closed_at, task.closed_by = datetime.now(timezone.utc), "staff"
    await db.commit()
    return {"status": "resolved"}


@router.get("/stuck")
async def stuck(db=Depends(get_db)):
    """Counts of chats nobody is responsible for. No customer data."""
    from app.services.customer_pilot_owed import stuck_snapshot
    return await stuck_snapshot(db, await pilot.config(db))


class NotDelivered(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=400)


@router.post("/outbound/{outbound_id}/mark-not-delivered")
async def mark_not_delivered(outbound_id: UUID, body: NotDelivered, db=Depends(get_db), agent=Depends(require_admin)):
    """An uncertain send with no provider id never reached WhatsApp. One audited action clears it."""
    from app.services.customer_pilot_recovery import mark_not_delivered as clear
    return await clear(db, outbound_id, agent, safe_text(body.reason.strip()))


@router.get("/lessons")
async def list_lessons(db=Depends(get_db)):
    return await lessons.listing(db)


@router.post("/lessons")
async def add_lesson(body: lessons.LessonText, db=Depends(get_db), agent=Depends(require_admin)):
    return await lessons.add(db, body, agent)


@router.patch("/lessons/{lesson_id}")
async def edit_lesson(lesson_id: UUID, body: lessons.LessonText, db=Depends(get_db), agent=Depends(require_admin)):
    return await lessons.edit(db, lesson_id, body, agent)


@router.post("/lessons/{lesson_id}/approve")
async def approve_lesson(lesson_id: UUID, db=Depends(get_db), agent=Depends(require_admin)):
    return await lessons.approve(db, lesson_id, agent)


@router.post("/lessons/{lesson_id}/retire")
async def retire_lesson(lesson_id: UUID, body: lessons.Retirement, db=Depends(get_db), agent=Depends(require_admin)):
    return await lessons.retire(db, lesson_id, body, agent)
