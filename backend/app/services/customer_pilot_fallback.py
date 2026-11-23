"""Quota fallback: during a CONFIRMED usage limit, chats go to the old WhatsApp flow; they return to Mira after.

Founder ruling 2026-11-23: "whenever the quota hits, we redirect to our WhatsApp messages flow". Confirmed means the
worker circuit is in usage_limit, which since the runtime guard needs an account read at 99%+ or 3 limit errors over
2+ minutes; a 429 or rate limit (state rate_limited) never parks a chat. Gated by customer_pilot.quota_fallback_enabled
(absent = on); off, a usage limit holds Mira's turns in her queue instead (customer_pilot_recovery.hold_for_capacity).

Unlike the pre-council version, the fleet move is not done inside /runtime-health: sweep_quota_fallback runs from a
queue-worker cron in small batches, skips locked rows, moves only chats with an unanswered customer message under
23 hours old, and never touches a chat a person owns or one that would need staff review. sweep_fallback brings parked
chats back as soon as the worker reports ready again.
"""
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import structlog
from sqlalchemy import func, or_, select, update

from app.models import Brand, Channel, Conversation, Customer, Message, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound, PilotSession as Session, PilotTask as Task, PilotDesignJob as Design
from app.models.qualification import QualificationSession as Legacy, QualificationOutbox as LegacyOutbound, QualificationEvent as LegacyEvent
from app.services import customer_pilot as pilot

logger = structlog.get_logger(__name__)
QUOTA_SWEEP_BATCH = 25      # chats moved per tick (every 15 s): the old sweep did 500 inside one request
QUOTA_SWEEP_SCAN = 200      # candidates looked at per tick


def quota_fallback(cfg):
    # A stale quota signal never silently restores AI ownership merely because
    # its predicted reset time passed. A fresh ready heartbeat is required.
    return bool(cfg.get("quota_fallback_enabled", True) is True and cfg.get("mode") == "production"
        and cfg.get("production_enabled") is True
        and (cfg.get("runtime_health") or {}).get("state") == "usage_limit")


def replay_enabled(cfg):
    """Parked chats return to Mira by themselves once she is ready (absent = on)."""
    return cfg.get("fallback_replay_enabled", True) is True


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


async def activate(db, cfg, conv, session, message=None, *, replay=True, staff_review_allowed=True):
    """Return a legacy session ID when safe, otherwise preserve human control.

    The background sweep passes staff_review_allowed=False: a chat that would need staff review (a person owns it, a
    payment, order, promised preview or uncertain send) is left exactly as it is, with Mira, rather than opening a task
    for every such chat (the old sweep's junk tasks). A customer who writes during the outage still gets the review.

    Caller holds Conversation -> PilotSession locks and owns commit/enqueue.
    No message is fabricated; provider windows are never extended.
    """
    from app.services import qualification_live as flow
    from app.services.qualification_flow import initial_state
    from app.services.customer_pilot_payments import payment_context
    if not quota_fallback(cfg) or not await pilot.scoped(db, cfg, conv):
        return None

    async def review(reason):
        if staff_review_allowed:
            await staff_review(db, conv, session, message, reason)

    if session.owner not in {"pilot", "legacy"} or session.status not in {"active", "fallback"}:
        return None
    legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == conv.id).with_for_update())
    message = message or await latest_unanswered(db, conv)
    # This is an established, explicitly scoped pilot/fallback session. Reviewed
    # staff sends also set last_agent_reply_at while retaining its owner; direct
    # human replies transfer ownership before sending and are rejected above.
    from app.services.customer_pilot_handback import enabled as handback_enabled
    if ((conv.assigned_to_id and not handback_enabled(cfg))
        or conv.status == ConversationStatus.CLOSED or legacy_human(legacy)):
        await review("this conversation belongs to staff or was stopped")
        return None
    if await payment_context(db, conv):
        if message:
            await review("there is an existing payment or order")
        return None
    if await db.scalar(select(Design.id).where(Design.session_id == session.id,
        Design.status.in_(["queued", "running", "ready", "sending"])).limit(1)):
        if message:
            await review("a promised design preview needs review")
        return None
    uncertain = await db.scalar(select(Outbound.id).join(Run, Run.id == Outbound.run_id).where(
        Run.session_id == session.id, Outbound.status.in_(["attempting", "unknown"])).limit(1))
    legacy_uncertain = legacy and await db.scalar(select(LegacyOutbound.id).where(
        LegacyOutbound.session_id == legacy.id, LegacyOutbound.status.in_(["attempting", "unknown"])).limit(1))
    if uncertain or legacy_uncertain:
        await review("an earlier message has an uncertain delivery result")
        return None
    flow_cfg = await flow.live_config(db)
    if flow_cfg.get("enabled") is not True or flow_cfg.get("channel_id") != str(conv.channel_id):
        await review("the existing flow is unavailable for this channel")
        return None
    first = session.owner != "legacy"
    if first:
        await pilot.cancel_pending(db, session, "subscription_usage_fallback")
    if not legacy:
        legacy = Legacy(id=uuid4(), conversation_id=conv.id, brand_id=conv.brand_id,
            channel_id=conv.channel_id, flow_version=flow.VERSION, status="active",
            state=initial_state(uuid4().hex[:12], welcome_version="video-faq-v3"))
        db.add(legacy)
        await db.flush()
        flow.evidence(db, legacy, "enrolled", flow_version=flow.VERSION, reason="subscription_usage_fallback")
    elif first:
        await db.execute(update(LegacyOutbound).where(LegacyOutbound.session_id == legacy.id,
            LegacyOutbound.status == "pending").values(status="cancelled"))
        pending = (await db.scalars(select(LegacyEvent).where(LegacyEvent.session_id == legacy.id,
            LegacyEvent.kind == "inbound", LegacyEvent.details["processed"].as_boolean() == False))).all()
        for event in pending:
            event.details = {**event.details, "processed": True, "suppressed": "subscription_usage_fallback"}
    legacy.status = "active"
    legacy.state = {**legacy.state, "owner": "bot", "suppression": False,
        "handoff_reason": None, "_pilot_quota_fallback": True}
    session.status, session.owner, session.last_error = "fallback", "legacy", "subscription_usage_fallback"
    await db.flush()
    if replay and message and session.last_inbound_at and session.last_inbound_at > pilot.now() - timedelta(hours=23):
        await flow.record_inbound(db, conv, await db.get(Channel, conv.channel_id),
            await db.get(Brand, conv.brand_id), await db.get(Customer, conv.customer_id), message,
            provider_timestamp=int(session.last_inbound_at.timestamp()))
    return legacy.id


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


async def sweep_quota_fallback(db, cfg=None, limit=QUOTA_SWEEP_BATCH, now_at=None):
    """Move Mira's chats that are owed a reply to the old flow while a confirmed usage limit lasts.

    Runs from the queue-worker cron, never inside /runtime-health. One small batch per tick; a row another request
    holds is skipped (picked up next tick); a moved chat is no longer pilot/active, so a second tick never picks it
    again. Only chats with an unanswered customer message under 23 hours old: anyone else reaches the old flow on their
    next message through record_inbound. Chats a person owns, or that would need staff review, stay as they are.
    Returns the number of chats moved (each one's unanswered message is replayed once to the old flow).
    """
    cfg = cfg if cfg is not None else await pilot.config(db)
    if not quota_fallback(cfg):
        return 0
    try:
        channel_id, brand_id = UUID(cfg['channel_id']), UUID(cfg['brand_id'])
    except (KeyError, TypeError, ValueError):
        return 0
    at = now_at or pilot.now()
    last_customer = (select(func.max(Message.created_at)).where(Message.conversation_id == Conversation.id,
        Message.sender_type == SenderType.CUSTOMER).correlate(Conversation).scalar_subquery())
    last_other = (select(func.max(Message.created_at)).where(Message.conversation_id == Conversation.id,
        Message.sender_type != SenderType.CUSTOMER).correlate(Conversation).scalar_subquery())
    candidates = list(await db.scalars(select(Session.id)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .where(Session.owner == 'pilot', Session.status == 'active',
            Session.last_inbound_at >= at - timedelta(hours=23),
            Conversation.assigned_to_id.is_(None), Conversation.status != ConversationStatus.CLOSED,
            Conversation.channel_id == channel_id, Conversation.brand_id == brand_id,
            last_customer.is_not(None), or_(last_other.is_(None), last_other < last_customer))
        .order_by(Session.last_inbound_at.desc()).limit(QUOTA_SWEEP_SCAN)))
    await db.commit()
    moved, legacy_ids = [], []
    for sid in candidates:
        if len(moved) >= limit:
            break
        locked = await pilot.try_lock_session(db, sid)
        if not locked:
            continue
        conv, session = locked
        if session.owner != 'pilot' or session.status != 'active' or conv.assigned_to_id:
            await db.commit()
            continue
        message = await latest_unanswered(db, conv)
        legacy_id = message and await activate(db, cfg, conv, session, message, staff_review_allowed=False)
        if legacy_id:
            moved.append(session)
            legacy_ids.append(legacy_id)
            # Mark the turn the move cancelled as quota preparation, as fail_run does, so the return to Mira
            # (sweep_fallback / handback) may queue it again instead of blocking it for effect review.
            run = await db.scalar(select(Run).where(Run.message_id == message.id))
            if run and run.status == 'cancelled' and run.error == 'subscription_usage_fallback':
                run.proposal = {**(run.proposal or {}), '_source': 'subscription_usage_fallback'}
        await db.commit()  # one chat per transaction: locks are held only while that chat moves
    if moved:
        run = await db.scalar(select(Run).where(Run.session_id == moved[0].id).order_by(Run.created_at.desc()).limit(1))
        if run:
            from app.services.customer_pilot_recovery import capacity_alert
            await capacity_alert(db, cfg, moved[0], run)
            await db.commit()
        logger.info('quota_fallback_moved', chats=len(moved))
    from app.services.qualification_live import enqueue_session
    for legacy_id in legacy_ids:
        await enqueue_session(legacy_id)
    return len(moved)


async def quota_fallback_tick_task(ctx):
    """Queue-worker cron: move owed chats to the old flow during a confirmed limit; bring parked chats back after."""
    from app.core.database import async_session_maker
    async with async_session_maker() as db:
        cfg = await pilot.config(db)
        if quota_fallback(cfg):
            await sweep_quota_fallback(db, cfg)
        elif fresh_ready(cfg) and replay_enabled(cfg):
            await sweep_fallback(db, cfg, limit=QUOTA_SWEEP_BATCH)
            await db.commit()
