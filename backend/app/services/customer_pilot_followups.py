"""One contextual check-in per unanswered exchange, within the service window."""
from datetime import timedelta
from zoneinfo import ZoneInfo
from uuid import uuid4

from sqlalchemy import select, update

from app.models import Message
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotFollowup as Followup, PilotRun as Run, PilotSession as Session, PilotDesignJob as Design, PilotOutbound as Outbound, PilotTask as Task
from app.services import customer_pilot as pilot

IST = ZoneInfo("Asia/Kolkata")


def delivery_time(start, hours):
    due = (start + timedelta(hours=hours)).astimezone(IST)
    if due.hour < 9:
        due = due.replace(hour=9, minute=0, second=0, microsecond=0)
    elif due.hour >= 20:
        due = (due + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    return due


async def cancel(db, session):
    await db.execute(update(Followup).where(Followup.session_id == session.id,
        Followup.status.in_(["scheduled", "queued"])).values(status="cancelled"))


async def cancel_one(db, followup):
    from app.models.customer_pilot import PilotOutbound
    if followup.status in {"scheduled", "queued", "needs_review"}:
        if followup.delivered_run_id:
            run = await db.get(Run, followup.delivered_run_id)
            if run and run.status in {"sent", "unknown"}:
                followup.status = run.status
                return
            if run and run.status in {"queued", "running"}:
                run.status, run.lease_token = "cancelled", None
            await db.execute(update(PilotOutbound).where(PilotOutbound.run_id == followup.delivered_run_id,
                PilotOutbound.status == "pending").values(status="cancelled"))
        followup.status = "cancelled"


async def dispatch_allowed(db, cfg, conv, session, run):
    from uuid import UUID
    fid = (run.proposal or {}).get("_followup_id")
    if not fid:
        return True
    f = await db.get(Followup, UUID(fid), populate_existing=True)
    return bool(f and f.session_id == session.id and f.delivered_run_id == run.id
        and f.status == "queued" and await qualifies(db, cfg, conv, session))


async def qualifies(db, cfg, conv, session):
    from app.services.customer_pilot_payments import payment_context
    lead = session.lead or {}
    # A historical staff heat override cannot override a later customer decline
    # or a shift into support. Preserve the review, but veto sales outreach.
    latest = lead.get("model_suggestion") or {}
    if (cfg.get("followups_enabled") is not True or cfg.get("mode") != "production"
        or session.status != "active" or session.owner != "pilot" or conv.status == ConversationStatus.CLOSED
        or lead.get("heat") not in {"hot", "warm"} or lead.get("intent") not in {"buying", "browsing"}
        or latest.get("intent") in {"not_interested", "support"} or latest.get("heat") == "cold"
        or not session.last_inbound_at or session.last_inbound_at < pilot.now()-timedelta(hours=23)
        or not await pilot.scoped(db, cfg, conv)):
        return False
    # When we owe an answer, follow up with staff rather than nudge the buyer.
    if await db.scalar(select(Task.id).where(Task.session_id == session.id,
        Task.status.in_(["open", "in_progress"])).limit(1)):
        return False
    # Do not ask customers to choose from material they never received. Limit
    # this check to the last exchange so an old, corrected failure is not eternal.
    latest_run = await db.scalar(select(Run.id).where(Run.session_id == session.id,
        Run.status == "sent").order_by(Run.created_at.desc()).limit(1))
    if latest_run and await db.scalar(select(Message.id).join(Outbound,
        Message.whatsapp_message_id == Outbound.provider_id).where(Outbound.run_id == latest_run,
        Message.failed_at.is_not(None), Message.delivered_at.is_(None), Message.read_at.is_(None)).limit(1)):
        return False
    payment = await payment_context(db, conv) or {}
    # Paid orders need operational updates, not sales-recovery prompts.
    if payment.get("verified") or payment.get("existing_order"):
        return False
    if await db.scalar(select(Design.id).where(Design.session_id == session.id,
        Design.status.in_(["queued", "running", "ready", "sending"])).limit(1)):
        return False
    return True


async def schedule(db, sid, rid):
    cfg = await pilot.config(db)
    conv, session = await pilot.lock_session(db, sid)
    run = await db.get(Run, rid, populate_existing=True)
    if (run.status != "sent" or run.error or run.revision != session.revision
        or (run.proposal or {}).get("_followup_id") or (run.proposal or {}).get("_source")
        or not await qualifies(db, cfg, conv, session)):
        await db.commit()
        return
    if await db.scalar(select(Followup.id).where(Followup.source_run_id == rid)):
        await db.commit()
        return
    await cancel(db, session)
    due = delivery_time(pilot.now(), 2 if (session.lead or {}).get("heat") == "hot" else 6)
    inside = due < session.last_inbound_at + timedelta(hours=23)
    db.add(Followup(id=uuid4(), session_id=sid, source_run_id=rid,
        status="scheduled" if inside else "needs_review", due_at=due,
        reason=(session.lead or {}).get("next_action") or "Offer help with the customer's stated interest."))
    await db.commit()


async def enqueue_due(db, cfg):
    if not cfg.get("followups_enabled") or pilot.runtime_blocked(cfg):
        return
    candidates = (await db.execute(select(Followup.id, Followup.session_id).where(
        Followup.status.in_(["scheduled", "queued"])).order_by(Followup.due_at).limit(30))).all()
    for fid, sid in candidates:
        await db.commit()  # Never hold two conversations' locks in a batch.
        conv, session = await pilot.lock_session(db, sid)
        f = await db.get(Followup, fid, populate_existing=True)
        if f.status == "queued":
            delivery = await db.get(Run, f.delivered_run_id)
            if delivery.status in {"sent", "cancelled", "failed", "unknown"}:
                f.status = "needs_review" if delivery.error else delivery.status
            continue
        if f.status != "scheduled":
            continue
        source = await db.get(Run, f.source_run_id)
        if not await qualifies(db, cfg, conv, session) or source.revision != session.revision:
            f.status = "cancelled"
            continue
        if f.due_at > pilot.now():
            continue
        local_hour = pilot.now().astimezone(IST).hour
        if not 9 <= local_hour < 20:
            f.due_at = delivery_time(pilot.now(), 0)
            continue
        if await db.scalar(select(Run.id).where(Run.session_id == sid, Run.status.in_(["queued", "running", "sending"])).limit(1)):
            continue
        # A genuine sent message is the source; never fabricate a customer event.
        source_ids = select(Run.message_id)
        ack = await db.scalar(select(Message).join(Outbound, Message.whatsapp_message_id == Outbound.provider_id).where(Message.conversation_id == conv.id,
            Outbound.run_id == source.id, Outbound.status == "sent", Outbound.payload["type"].astext == "text",
            Message.whatsapp_message_id.is_not(None), Message.sender_type == "ai",
            Message.id.not_in(source_ids), Message.created_at >= source.created_at)
            .order_by(Message.created_at.desc()).limit(1))
        if not ack:
            f.status = "needs_review"
            continue
        delivery = Run(id=uuid4(), session_id=sid, message_id=ack.id, revision=session.revision, status="queued",
            proposal={"_followup_id": str(f.id), "_followup_reason": f.reason})
        db.add(delivery)
        await db.flush()
        f.status, f.delivered_run_id = "queued", delivery.id
    await db.commit()
