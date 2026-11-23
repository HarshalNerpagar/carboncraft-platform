"""Chats an earlier quota fallback parked with the old flow (legacy owner), and their return to Mira.

Since 2026-11-23 nothing parks a chat here any more: an account limit holds Mira's turns in her queue
(customer_pilot_recovery.hold_for_capacity) and the old menu bot never answers for her. What remains brings the
parked chats back and keeps a person's ownership intact.
"""
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update

from app.models import Conversation, Message, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotRun as Run, PilotSession as Session, PilotTask as Task
from app.models.qualification import QualificationSession as Legacy, QualificationOutbox as LegacyOutbound
from app.services import customer_pilot as pilot


def fresh_ready(cfg):
    health = cfg.get("runtime_health") or {}
    try:
        updated = datetime.fromisoformat(health["updated_at"])
        age = (pilot.now() - updated).total_seconds()
        return health.get("state") == "ready" and 0 <= age < 120
    except (KeyError, ValueError, TypeError):
        return False


def legacy_human(legacy):
    if not legacy:
        return False
    state = legacy.state or {}
    retired_by_pilot = state.get("handoff_reason") in {"founder_pilot", "agent_restored"}
    return bool(state.get("_agent_takeover") or state.get("stage") == "stopped"
        or legacy.status in {"stopped", "handoff", "resolved", "error"}
        or ((state.get("owner") == "human" or state.get("suppression") or legacy.status == "paused") and not retired_by_pilot))


async def retire_legacy(db, conv, reason="agent_restored"):
    """Caller holds Conversation lock; used by fresh-inbound and explicit resume."""
    legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == conv.id).with_for_update())
    if legacy:
        legacy.status = "paused"
        legacy.state = {**legacy.state, "owner": "human", "suppression": True, "handoff_reason": reason}
        await db.execute(update(LegacyOutbound).where(LegacyOutbound.session_id == legacy.id,
            LegacyOutbound.status == "pending").values(status="cancelled"))


async def latest_unanswered(db, conv):
    message = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER).order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    if not message:
        return None
    answered = await db.scalar(select(Message.id).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.created_at >= message.created_at).limit(1))
    return None if answered else message


async def staff_review(db, conv, session, message, reason):
    await pilot.cancel_pending(db, session, "quota_fallback_staff_review")
    await retire_legacy(db, conv, "quota_fallback_staff_review")
    session.status, session.owner, session.last_error = "paused", "human", "quota_fallback_staff_review"
    from app.services import customer_pilot_handback as handback
    cfg = await pilot.config(db)
    if handback.enabled(cfg):
        await handback.block(db, conv, session, cfg, reason='quota_fallback_staff_review')
    if not message:
        return
    conv.needs_attention = True
    exists = await db.scalar(select(Task.id).where(Task.session_id == session.id, Task.status == "open",
        Task.title == "Customer needs help during the usage limit").limit(1))
    if exists:
        return
    run = await db.scalar(select(Run).where(Run.message_id == message.id))
    if not run:
        run = Run(id=uuid4(), session_id=session.id, message_id=message.id, revision=session.revision,
            status="failed", error="quota_fallback_staff_review")
        db.add(run)
        await db.flush()
    from app.services.customer_pilot_tasks import record_task
    await record_task(db, session, run, kind="other", title="Customer needs help during the usage limit",
        summary="The existing flow was not restarted because " + reason + ". Please answer the latest customer message.")


# A legacy handoff that ended in one of these is a human exchange that already finished.
FINISHED_HUMAN_EXCHANGE = frozenset({'agent_reply', 'agent_assigned', 'agent_assign'})


async def park_for_human(db, cfg, conv, session, legacy):
    """The legacy flow says a person owns this chat. Every route out of here has an end."""
    session.status, session.owner = "paused", "human"
    from app.services import customer_pilot_handback as handback
    state = (legacy.state or {}) if legacy else {}
    stopped = bool(legacy and (legacy.status == 'stopped' or state.get('stage') == 'stopped'))
    requested = bool(state.get('human_requested'))
    session.last_error = None
    if stopped:
        session.status = 'stopped'
    if not handback.enabled(cfg):
        return
    if (not stopped and not requested and state.get('handoff_reason') in FINISHED_HUMAN_EXCHANGE
        and (legacy.status == 'handoff' or state.get('_agent_takeover'))):
        # The team already replied and the exchange ended: temporary control, then Mira rescues.
        await handback.takeover(db, conv, session, cfg, reason='legacy_agent_exchange')
    elif requested and not stopped:
        await handback.hold(db, conv, session, cfg, reason='customer_requested_human',
            until=handback.human_hold_until(cfg))
        from app.services.customer_pilot_owed import note_hold
        await note_hold(db, session, kind='callback', title='Customer requested an agent',
            summary='The customer asked for a person. Mira steps back for a few team hours, then returns.')
    else:
        await handback.block(db, conv, session, cfg,
            reason='customer_stop' if stopped else 'legacy_ownership_review')


async def restore_on_inbound(db, cfg, conv, session, legacy, *, require_ready=True):
    """A customer writing again takes a parked chat back from the old flow.

    record_inbound passes require_ready=False except during a sign-in failure: a limited account holds the turn in
    Mira's queue rather than letting the menu bot answer.
    """
    if session.owner != "legacy":
        return False
    from app.services.customer_pilot_handback import enabled as handback_enabled
    if (conv.assigned_to_id and not handback_enabled(cfg)) or legacy_human(legacy):
        await park_for_human(db, cfg, conv, session, legacy)
        return False
    if (session.status != "fallback" or cfg.get("mode") != "production"
            or cfg.get("production_enabled") is not True or not await pilot.scoped(db, cfg, conv)):
        return False
    if require_ready and not fresh_ready(cfg):
        return False
    await retire_legacy(db, conv)
    session.status, session.owner, session.last_error = "active", "pilot", None
    return True


async def sweep_fallback(db, cfg, limit=5, now_at=None):
    """Give every parked chat with a customer turn under 23 h its one attempt once Mira is ready.

    Callers check ``fresh_ready`` first. A chat leaves ``fallback`` as it is handled, so a second
    sweep never picks it again. The turn is queued through the same guarded path a returning
    human uses, so a bot FAQ answer or an answered turn queues nothing.
    """
    from app.services import customer_pilot_handback as handback
    if not handback.enabled(cfg) or not fresh_ready(cfg):
        return 0
    try:
        channel_id, brand_id = UUID(cfg['channel_id']), UUID(cfg['brand_id'])
    except (KeyError, TypeError, ValueError):
        return 0
    at = now_at or pilot.now()
    candidates = list(await db.execute(select(Session.conversation_id, Session.id)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .where(Session.owner == 'legacy', Session.status == 'fallback',
            Session.last_inbound_at >= at - timedelta(hours=23),
            Conversation.channel_id == channel_id, Conversation.brand_id == brand_id)
        .order_by(Session.last_inbound_at).limit(max(1, min(limit, 20)) * 4)))
    handled = 0
    for cid, sid in candidates:
        if handled >= limit:
            break
        conv = await db.scalar(select(Conversation).where(Conversation.id == cid)
            .with_for_update(skip_locked=True).execution_options(populate_existing=True))
        session = await db.scalar(select(Session).where(Session.id == sid)
            .with_for_update(skip_locked=True).execution_options(populate_existing=True)) if conv else None
        if not session or session.owner != 'legacy' or session.status != 'fallback':
            continue
        if conv.status == ConversationStatus.CLOSED or not await pilot.scoped(db, cfg, conv):
            continue
        legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == conv.id).with_for_update())
        handled += 1
        if legacy_human(legacy):
            await park_for_human(db, cfg, conv, session, legacy)
            continue
        if await handback._uncertain(db, session) or (legacy and await db.scalar(select(LegacyOutbound.id).where(
            LegacyOutbound.session_id == legacy.id, LegacyOutbound.status.in_(["attempting", "unknown"])).limit(1))):
            await handback.block(db, conv, session, cfg, reason='provider_outcome_review')
            continue
        await retire_legacy(db, conv)
        session.status, session.owner, session.last_error = 'active', 'pilot', None
        conv.ai_handled = True
        current = handback.state(session)
        await handback._seed_pending(db, conv, session, current)
        outcome = await handback._queue_pending(db, conv, session, current, at)
        if outcome == 'quiet':
            current.pop('waiting_since', None)
            current.pop('pending_message_id', None)
        session.handback_state = current
        if outcome not in {'quiet', 'queued'}:
            await handback.block(db, conv, session, cfg, reason=outcome)
    await db.flush()
    return handled
