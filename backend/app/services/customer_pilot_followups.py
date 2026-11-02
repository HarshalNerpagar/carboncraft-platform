"""Versioned, scoped discretionary outreach; inference never authorizes a send."""
from datetime import datetime, timedelta
import hashlib
import re
from zoneinfo import ZoneInfo
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, text, update

from app.models import Channel, Conversation, Customer, Message, SenderType, MessageType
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


async def cancel(db, session, reason='conversation_changed'):
    pending = list(await db.scalars(select(Followup).where(Followup.session_id == session.id,
        Followup.status.in_(["scheduled", "queued"]))))
    for followup in pending:
        await cancel_one(db, followup)
        if followup.status == 'cancelled':
            followup.terminal_reason = reason[:80]


async def cancel_one(db, followup):
    from app.models.customer_pilot import PilotOutbound
    if followup.status in {"scheduled", "queued", "needs_review"}:
        if followup.delivered_run_id:
            run = await db.get(Run, followup.delivered_run_id)
            attempts = list(await db.scalars(select(PilotOutbound).where(
                PilotOutbound.run_id == followup.delivered_run_id,
                PilotOutbound.status.in_(['attempting', 'unknown', 'sent']))))
            if attempts:
                followup.attempted_at = followup.attempted_at or min(o.created_at for o in attempts)
                followup.status = 'sent' if run and run.status == 'sent' else 'unknown'
                followup.terminal_reason = 'delivery_outcome_pending' if followup.status == 'unknown' else None
                return
            if run and run.status in {"sent", "unknown"}:
                followup.status = run.status
                return
            if run and run.status in {"queued", "running"}:
                run.status, run.lease_token = "cancelled", None
            await db.execute(update(PilotOutbound).where(PilotOutbound.run_id == followup.delivered_run_id,
                PilotOutbound.status == "pending").values(status="cancelled"))
        followup.status, followup.terminal_reason = "cancelled", 'staff_cancelled'


async def dispatch_allowed(db, cfg, conv, session, run):
    fid = (run.proposal or {}).get("_followup_id")
    if not fid:
        return True
    f = await db.get(Followup, UUID(fid), populate_existing=True)
    if f and f.policy_version == 'v2':
        if f.session_id != session.id or f.delivered_run_id != run.id or f.status != 'queued':
            return False
        reason = await eligibility_reason(db, cfg, conv, session, f)
        if reason:
            return False
        from app.services.customer_pilot_asset_context import dispatch_assets_current
        if not await dispatch_assets_current(db, cfg, conv, run):
            return False
        return await reserve_budget(db, conv, f, cfg)
    if cfg.get('followups_v2_enabled') is True:
        return False  # Never let an already queued v1 job bypass v2 reservations.
    return bool(f and f.session_id == session.id and f.delivered_run_id == run.id
        and f.status == "queued" and await qualifies(db, cfg, conv, session))


async def qualifies(db, cfg, conv, session):
    if cfg.get('followups_v2_enabled') is True:
        return await eligibility_reason(db, cfg, conv, session) is None
    return await _legacy_qualifies(db, cfg, conv, session)


async def _legacy_qualifies(db, cfg, conv, session):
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
    if cfg.get('followups_v2_enabled') is True:
        await plan_after_sent(db, cfg, conv, session, run)
        await db.commit()
        return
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


async def _legacy_enqueue_due(db, cfg):
    if not cfg.get("followups_enabled") or pilot.runtime_blocked(cfg):
        return
    candidates = (await db.execute(select(Followup.id, Followup.session_id).where(
        Followup.policy_version.is_(None), Followup.status.in_(["scheduled", "queued"])).order_by(Followup.due_at).limit(30))).all()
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


ACTIVE = ('scheduled', 'queued')
VERSION = 'v2'
WINDOW_HOURS = 23


def _time(value):
    try:
        parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
        return parsed if isinstance(parsed, datetime) and parsed.tzinfo else None
    except ValueError:
        return None


def _iso(value):
    return value.isoformat() if value else None


def _enabled(cfg):
    return cfg.get('followups_enabled') is True and cfg.get('followups_v2_enabled') is True and cfg.get('mode') == 'production'


async def _identity(db, conv):
    from app.utils.phone import to_wa_send_number
    customer, channel = await db.get(Customer, conv.customer_id), await db.get(Channel, conv.channel_id)
    try:
        phone = to_wa_send_number(customer.phone or '') if customer else None
    except ValueError:
        return None, None, None  # Legacy malformed identity is ineligible, never a scheduler crash.
    sender = channel.phone_number_id if channel else None
    if not phone or not sender:
        return None, None, None
    return hashlib.sha256(f'{sender}:{phone}'.encode()).hexdigest(), phone, sender


async def _human_state(db, conv):
    from app.models.customer_pilot_collaboration import PilotStaffEntry
    human = await db.scalar(select(func.max(Message.created_at)).where(
        Message.conversation_id == conv.id, Message.agent_id.is_not(None)))
    private = await db.scalar(select(func.max(PilotStaffEntry.created_at)).join(Session,
        Session.id == PilotStaffEntry.session_id).where(Session.conversation_id == conv.id))
    return {'assigned_to': str(conv.assigned_to_id) if conv.assigned_to_id else None,
        'last_agent_reply_at': _iso(conv.last_agent_reply_at), 'human_message_at': _iso(human),
        'private_request_at': _iso(private)}


async def _grant_allowed(db, cfg, conv, session, f):
    """Exact, revocable one-time grant; never mutates/resumes the session owner."""
    grant, evidence = cfg.get('followups_v2_one_time') or {}, f.authorization or {}
    approved = _time(grant.get('approved_at'))
    if not (_enabled(cfg) and grant.get('enabled') is True and approved
        and grant.get('id') and evidence.get('grant_id') == grant['id']
        and str(session.id) in grant.get('session_ids', [])
        and evidence.get('approved_at') == grant.get('approved_at')
        and session.owner == evidence.get('owner') and session.status == evidence.get('status')
        and session.revision == evidence.get('revision')
        and _iso(session.last_inbound_at) == evidence.get('last_inbound_at')
        and f.step == 1 and session.status not in {'stopped', 'fallback'}
        and session.owner != 'legacy'):
        return False
    return await _human_state(db, conv) == evidence.get('human_state')


async def authorization_for_run(db, cfg, conv, session, run):
    """Only the audited grant may bypass human ownership, never other guards."""
    fid = (run.proposal or {}).get('_followup_id')
    if not fid:
        return False
    try:
        f = await db.get(Followup, UUID(fid), populate_existing=True)
    except (ValueError, TypeError):
        return False
    return bool(f and f.policy_version == VERSION and f.status == 'queued'
        and f.delivered_run_id == run.id and f.session_id == session.id
        and f.source_revision == session.revision and f.expires_at and pilot.now() < f.expires_at
        and await _grant_allowed(db, cfg, conv, session, f))


def _opening(text_value):
    """Conservative greeting/general-prefill detection, never a buying score."""
    value = re.sub(r'\[ad:[^\]]+\]', '', text_value or '', flags=re.I).strip().casefold()
    value = re.sub(r'[^\w\s]', ' ', value)
    value = re.sub(r'\s+', ' ', value).strip()
    return bool(re.fullmatch(r'(?:hi+|hello+|hey+|hlo|hii|namaste|namaskar|नमस्ते|नमस्कार|good (?:morning|afternoon|evening))(?:\s+(?:sir|mam|maam|ji|bro|brother|bhai))?', value)
        or value in {'i am interested', 'i m interested', 'interested', 'need more information',
            'i want to know more', 'i would like to know more', 'can i get more information',
            'i want to know more about this', 'i would like more information',
            'hi i would like more information', 'hello i would like more information',
            'hi can i get more information about this', 'hello can i get more information about this',
            'hi i have a question about a carboncraft metal card',
            'hello i have a question about a carboncraft metal card',
            'i have a question about a carboncraft metal card'})


async def _silent_opening(db, session, source):
    from app.services.customer_pilot_onboarding import SOURCE
    guide = await db.scalar(select(Run).where(Run.session_id == session.id,
        Run.status == 'sent', Run.proposal['_source'].astext == SOURCE,
        Run.created_at <= source.created_at).order_by(Run.created_at.desc()).limit(1))
    if not guide:
        return False
    # The genuine greeting is the only non-guide conversation reply so far.
    earlier = await db.scalar(select(Run.id).where(Run.session_id == session.id,
        Run.status == 'sent', Run.id != source.id,
        Run.proposal['_source'].astext.is_distinct_from(SOURCE), Run.created_at <= source.created_at).limit(1))
    if earlier:
        return False
    rows = list(await db.scalars(select(Message).where(Message.conversation_id == session.conversation_id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at >= session.created_at,
        Message.created_at <= source.created_at).order_by(Message.created_at).limit(31)))
    return bool(rows and len(rows) <= 30 and all(m.message_type == MessageType.TEXT and _opening(m.content) for m in rows))


async def _source_delivery(db, f):
    if f.purpose == WILL_RETURN:
        anchor = await _will_return_anchor(db, f)
        if not anchor:
            return 'source_unavailable'
        if anchor.failed_at and not (anchor.delivered_at or anchor.read_at):
            return 'source_delivery_failed'
        return None if anchor.delivered_at or anchor.read_at else 'awaiting_source_delivery'
    ids = [f.source_run_id]
    if f.purpose == 'silent_welcome':
        guide = await db.scalar(select(Run.id).where(Run.session_id == f.session_id,
            Run.status == 'sent', Run.proposal['_source'].astext == 'onboarding_guide')
            .order_by(Run.created_at.desc()).limit(1))
        if not guide:
            return 'missing_guide'
        ids.append(guide)
    for rid in ids:
        messages = list(await db.scalars(select(Message).join(Outbound,
            Message.whatsapp_message_id == Outbound.provider_id).where(Outbound.run_id == rid, Outbound.status == 'sent')))
        if not messages:
            return 'source_unavailable'
        if any(m.failed_at and not (m.delivered_at or m.read_at) for m in messages):
            return 'source_delivery_failed'
        if not all(m.delivered_at or m.read_at for m in messages):
            return 'awaiting_source_delivery'
    return None


async def _payment_help_context(db, cfg, conv, session):
    """Only a real unchanged unpaid payment request supports payment assistance.

    This never creates/retries a request or verifies money. Reuse the existing
    ledger/binding validator rather than maintaining looser payment assumptions.
    """
    if cfg.get('followups_v2_accelerated') is not True or cfg.get('followups_v2_payment_help') is not True:
        return None
    from app.services.customer_pilot_payments import prior_payment, payment_dispatch_blocker, request_delivery_context
    from app.services.customer_pilot_payment_intent import latest_sent_quote
    from app.models.order import Order
    from app.models.payment import Payment, TransactionStatus
    payment = await prior_payment(db, conv)
    if not payment:
        return None
    meta = payment.gateway_response or {}
    from app.services.customer_pilot_direct_qr import active_presentation
    method = active_presentation(meta)
    qr = (meta.get('direct_qr') or {}) if method == 'direct_upi_qr' else {}
    if (method not in {'native', 'direct_upi_qr'} or (qr.get('image_state') if qr else meta.get('dispatch_state')) != 'sent'
        or (meta.get('pilot') or {}).get('fulfilment_hold')
        or payment.status != TransactionStatus.PENDING or payment.verified_at):
        return None
    # Any actual/unreconciled success or separately prepared receipt requires
    # resolution first; a pending native request cannot hide another payment.
    if await db.scalar(select(Payment.id).where(Payment.order_id == payment.order_id,
        Payment.id != payment.id, Payment.status != TransactionStatus.FAILED).limit(1)):
        return None
    current_order = await db.scalar(select(Order).where(Order.id == payment.order_id))
    if not current_order or current_order.flagged_for_review:
        return None
    delivery = await request_delivery_context(db, conv)
    if not delivery.get('request_sent'):
        return None
    outbound = await db.scalar(select(Outbound).where(Outbound.provider_id == (qr.get('image_provider_id') if qr else meta.get('whatsapp_message_id')),
        Outbound.payload['_payment_id'].astext == str(payment.id), Outbound.status == 'sent').limit(1))
    if not outbound:
        return None
    source = await db.get(Run, outbound.run_id)
    if not source or source.session_id != session.id:
        return None
    if await payment_dispatch_blocker(db, conv, session, source, outbound.payload, expected_state='sent'):
        return None
    latest = await latest_sent_quote(db, session)
    quote = meta.get('quote') or {}
    if (not latest or latest.get('failed') or not latest.get('disclosed') or not latest.get('current_prices')
        or latest.get('spec') != quote.get('spec')
        or any(latest.get(k) != quote.get(k) for k in ('total_paise', 'pay_now_paise', 'balance_paise'))):
        return None
    return {'delivery_confirmed': delivery['delivery_confirmed']}


async def eligibility_reason(db, cfg, conv, session, f=None):
    """Pure current-state decision; a scheduling decision never authorizes delivery."""
    if not _enabled(cfg):
        return 'disabled'
    if pilot.runtime_blocked(cfg):
        return 'runtime_unavailable'
    if not await pilot.scoped(db, cfg, conv):
        return 'outside_scope'
    if conv.status == ConversationStatus.CLOSED or session.status == 'stopped':
        return 'closed_or_stopped'
    if not session.last_inbound_at or pilot.now() >= session.last_inbound_at + timedelta(hours=WINDOW_HOURS):
        return 'window_expired'
    if f and (not f.expires_at or pilot.now() >= f.expires_at):
        return 'window_expired'
    if f and session.revision != f.source_revision:
        return 'conversation_changed'
    if f and f.step > 1 and not await _accelerated_episode(db, cfg, f):
        if f.step > 2 or cfg.get('followups_v2_second_step') is not True:
            return 'cadence_disabled'
    grant = bool(f and f.authorization)
    if grant:
        if not await _grant_allowed(db, cfg, conv, session, f):
            return 'grant_changed'
    elif session.owner != 'pilot' or session.status != 'active' or (
        conv.assigned_to_id and cfg.get('auto_handback_enabled') is not True):
        return 'human_ownership'
    state = session.outreach_state or {}
    if state.get('reason') in {'declined', 'customer_will_return', 'not_interested', 'support', 'staff_paused'}:
        # A genuine later inbound invalidates old deferral, never a sent follow-up.
        at = _time(state.get('last_inbound_at'))
        if state.get('reason') in {'declined', 'not_interested', 'staff_paused'} or not at or session.last_inbound_at <= at:
            # The single check-in planned for "I'll come back" is the answer to
            # that deferral, not a breach of it. Declines stay suppressed.
            if not (f and f.purpose == WILL_RETURN and f.step == 1 and state.get('reason') == 'customer_will_return'):
                return 'customer_deferred_or_declined'
    lead = session.lead or {}
    latest = lead.get('model_suggestion') or lead
    if latest.get('intent') in {'not_interested', 'support'}:
        return 'not_sales_intent'
    from app.services.customer_pilot_tasks import blocking_tasks
    if await blocking_tasks(db, session.id):
        return 'team_owes_answer'
    if await db.scalar(select(Design.id).where(Design.session_id == session.id,
        Design.status.in_(['queued', 'running', 'ready', 'sending'])).limit(1)):
        return 'design_in_progress'
    from app.services.customer_pilot_payments import payment_context
    payment = await payment_context(db, conv)
    if f and f.purpose == 'payment_help' and not payment:
        return 'payment_or_order_present'
    if payment:
        payment_help = await _payment_help_context(db, cfg, conv, session)
        if not payment_help:
            return 'payment_or_order_present'
        if f and f.purpose != 'payment_help':
            return 'payment_or_order_present'
        if f and not payment_help['delivery_confirmed']:
            return 'awaiting_source_delivery'
    # Even a receipt without a currently open order vetoes acquisition nudges.
    from app.models.order import Order
    from app.models.payment import Payment, TransactionStatus
    if await db.scalar(select(Payment.id).join(Order, Order.id == Payment.order_id).where(
        Order.customer_id == conv.customer_id, Order.brand_id == conv.brand_id,
        Payment.status == TransactionStatus.SUCCESS, Payment.verified_at.is_not(None)).limit(1)):
        return 'verified_buyer'
    if f:
        return await _source_delivery(db, f)
    return None


async def record_turn_completion(db, session, reason):
    if reason in {'declined', 'customer_will_return', 'not_interested', 'support'}:
        session.outreach_state = {'reason': reason, 'at': pilot.now().isoformat(),
            'last_inbound_at': _iso(session.last_inbound_at)}
    await cancel(db, session)


# "I'll confirm later" used to end outreach permanently: the reply was silence,
# so nothing was planned, and the deferral then vetoed every later check-in. A
# salesperson checks back once. This plans exactly one check-in inside the free
# service window; the composer still decides at due time and may defer to a
# time the customer named, or skip. Declined and not-interested are untouched.
WILL_RETURN = 'will_return_check'
WILL_RETURN_DELAY_HOURS = 4


async def _will_return_anchor(db, f):
    """Our latest text before the deferral: the reply the customer answered."""
    source = await db.get(Run, f.source_run_id)
    trigger = await db.get(Message, source.message_id) if source else None
    if not trigger:
        return None
    return await db.scalar(select(Message).where(Message.conversation_id == trigger.conversation_id,
        Message.sender_type == SenderType.AI, Message.message_type == MessageType.TEXT,
        Message.created_at < trigger.created_at).order_by(Message.created_at.desc()).limit(1))


async def plan_will_return(db, cfg, conv, session, run):
    """Call after recording a customer_will_return turn completion; no commit."""
    if not _enabled(cfg) or not run or not session.last_inbound_at:
        return None
    lead = session.lead or {}
    latest = lead.get('model_suggestion') or lead
    if latest.get('heat') not in {'hot', 'warm'} or latest.get('intent') not in {'buying', 'browsing'}:
        return None
    if session.owner != 'pilot' or session.status != 'active':
        return None
    if await db.scalar(select(Followup.id).where(Followup.source_run_id == run.id)):
        return None
    expiry = session.last_inbound_at + timedelta(hours=WINDOW_HOURS)
    due = delivery_time(pilot.now(), WILL_RETURN_DELAY_HOURS)
    if due >= expiry:
        return None
    key, _, _ = await _identity(db, conv)
    f = Followup(id=uuid4(), session_id=session.id, source_run_id=run.id, policy_version=VERSION,
        purpose=WILL_RETURN, episode_id=uuid4(), step=1, recipient_key=key, source_revision=session.revision,
        due_at=due, expires_at=expiry, status='scheduled',
        reason='The customer said they would come back. Check in once and make returning easy.')
    if not await _will_return_anchor(db, f):
        return None
    db.add(f)
    return f


async def record_sales_intent(db, session, assessment):
    """Only fresh explicit buying assessment can clear an older discretionary refusal."""
    intent = assessment.get('intent') if isinstance(assessment, dict) else None
    if intent in {'not_interested', 'support'}:
        await record_turn_completion(db, session, intent)
    elif intent == 'buying' and assessment.get('heat') == 'hot':
        state = session.outreach_state or {}
        previous = _time(state.get('last_inbound_at'))
        if state.get('reason') in {'declined', 'not_interested', 'customer_will_return', 'support'} and previous and session.last_inbound_at > previous:
            session.outreach_state = {'reason': 'fresh_buying_intent', 'at': pilot.now().isoformat(),
                'last_inbound_at': _iso(session.last_inbound_at)}


async def plan_after_sent(db, cfg, conv, session, run):
    """Call in the reply-finalization transaction; no commit and idempotent."""
    if not _enabled(cfg) or not run or run.status != 'sent' or run.error:
        return None
    if (run.proposal or {}).get('_followup_id'):
        first = await db.get(Followup, UUID(run.proposal['_followup_id']))
        if first and first.policy_version == VERSION and first.delivered_run_id == run.id:
            await _sync_delivery(db, first)
        return await _plan_second(db, cfg, conv, session, run)
    if (run.proposal or {}).get('_source') or (run.proposal or {}).get('_followup_plan_v2'):
        return None
    since = _time(cfg.get('followups_v2_since'))
    if not since or run.created_at < since:
        return None
    if await db.scalar(select(Followup.id).where(Followup.source_run_id == run.id)):
        run.proposal = {**(run.proposal or {}), '_followup_plan_v2': 'existing_plan'}
        return None
    reason = await eligibility_reason(db, cfg, conv, session)
    if run.revision != session.revision:
        reason = 'conversation_changed'
    silent = not reason and await _silent_opening(db, session, run)
    lead = session.lead or {}
    payment_help = await _payment_help_context(db, cfg, conv, session) if not reason else None
    purpose = 'payment_help' if payment_help else 'silent_welcome' if silent else 'consideration'
    if not reason and not silent and not payment_help and (lead.get('heat') not in {'hot', 'warm'} or lead.get('intent') not in {'buying', 'browsing'}):
        reason = 'no_contextual_sales_purpose'
    run.proposal = {**(run.proposal or {}), '_followup_plan_v2': reason or 'planned'}
    if reason:
        return None
    # Bind the new cadence to this fresh episode. A flag change never revives or
    # accelerates historical cancelled, skipped, or already-scheduled plans.
    accelerated = cfg.get('followups_v2_accelerated') is True
    run.proposal = {**run.proposal, '_followup_cadence_v2': 'accelerated' if accelerated else 'standard'}
    await cancel(db, session)
    await db.flush()
    source_time = await db.scalar(select(func.max(Message.created_at)).join(Outbound,
        Outbound.provider_id == Message.whatsapp_message_id).where(Outbound.run_id == run.id, Outbound.status == 'sent'))
    start = source_time or pilot.now()
    delay = 1 if accelerated else 2 if silent or lead.get('heat') == 'hot' else 6
    expiry = session.last_inbound_at + timedelta(hours=WINDOW_HOURS)
    key, _, _ = await _identity(db, conv)
    f = Followup(id=uuid4(), session_id=session.id, source_run_id=run.id, policy_version=VERSION,
        purpose=purpose, episode_id=uuid4(), step=1, recipient_key=key, source_revision=session.revision,
        due_at=start + timedelta(hours=delay), expires_at=expiry, status='scheduled',
        reason='Offer help using the existing delivered payment request; never ask for another payment.' if payment_help else
            'Offer an easy next step after the introduction.' if silent else
            pilot.redact_sensitive_text(lead.get('next_action') or 'Help with the last unresolved choice.')[:600])
    if f.due_at >= expiry:
        f.status, f.terminal_reason = 'expired', 'window_expired'
    db.add(f)
    return f


async def adopt_legacy_plan(db, cfg, conv, session, f):
    """Preserve an existing unattempted sales plan under v2; caller holds the conversation lock.

    The existing ID and due time are unchanged. Only rollout retirement is
    repairable; a customer/staff cancellation is never revived. No commit/send.
    """
    if (not _enabled(cfg) or not f or f.policy_version is not None
        or f.session_id != session.id or session.conversation_id != conv.id
        or f.delivered_run_id is not None or f.attempted_at or f.accepted_at
        or f.status != 'scheduled' and not (f.status == 'cancelled' and f.terminal_reason == 'policy_replaced')):
        return None
    lead = session.lead or {}
    latest = lead.get('model_suggestion') or lead
    if (lead.get('heat') not in {'hot', 'warm'} or lead.get('intent') not in {'buying', 'browsing'}
        or latest.get('heat') == 'cold' or latest.get('intent') in {'not_interested', 'support'}):
        if f.status == 'cancelled':
            f.terminal_reason = 'plan_changed'
        return None
    source = await db.get(Run, f.source_run_id)
    if (not source or source.session_id != session.id or source.status != 'sent' or source.error
        or source.revision != session.revision or (source.proposal or {}).get('_followup_id')
        or (source.proposal or {}).get('_source') or await eligibility_reason(db, cfg, conv, session)):
        return None
    if await db.scalar(select(Followup.id).where(Followup.session_id == session.id,
        Followup.id != f.id, Followup.policy_version == VERSION, Followup.status.in_(ACTIVE)).limit(1)):
        return None
    messages = list(await db.scalars(select(Message).join(Outbound,
        Message.whatsapp_message_id == Outbound.provider_id).where(Outbound.run_id == source.id,
        Outbound.status == 'sent', Message.conversation_id == conv.id, Message.sender_type == SenderType.AI)))
    if (not messages or not any(m.message_type == MessageType.TEXT for m in messages)
        or any(m.failed_at and not (m.delivered_at or m.read_at) for m in messages)
        or session.last_inbound_at > max(m.created_at for m in messages)):
        return None
    key, _, _ = await _identity(db, conv)
    if not key:
        return None
    f.policy_version, f.purpose, f.episode_id, f.step = VERSION, 'consideration', uuid4(), 1
    f.recipient_key, f.source_revision = key, session.revision
    f.expires_at = session.last_inbound_at + timedelta(hours=WINDOW_HOURS)
    f.status, f.terminal_reason, f.authorization = 'scheduled', None, None
    if f.due_at >= f.expires_at:
        f.status, f.terminal_reason = 'expired', 'window_expired'
    source.proposal = {**(source.proposal or {}), '_followup_plan_v2': 'adopted_legacy_plan'}
    return f


async def enroll_one_time(db, cfg, sid, source_run_id):
    """Audited exact-cohort exception; caller commits and logs the returned result."""
    conv, session = await pilot.lock_session(db, sid)
    grant = cfg.get('followups_v2_one_time') or {}
    approved = _time(grant.get('approved_at'))
    if not (_enabled(cfg) and grant.get('enabled') is True and approved and grant.get('id')
        and str(sid) in grant.get('session_ids', [])):
        raise ValueError('one_time_grant_required')
    old = await db.scalar(select(Followup).where(Followup.source_run_id == source_run_id))
    if old:
        return old
    source = await db.get(Run, source_run_id)
    if not source or source.session_id != sid or source.status != 'sent' or (source.proposal or {}).get('_followup_id'):
        raise ValueError('one_time_source_invalid')
    source_time = await db.scalar(select(func.max(Message.created_at)).join(Outbound,
        Outbound.provider_id == Message.whatsapp_message_id).where(Outbound.run_id == source.id, Outbound.status == 'sent'))
    if not source_time or (session.last_inbound_at and session.last_inbound_at > source_time):
        raise ValueError('customer_returned_after_source')
    human = await _human_state(db, conv)
    newer = any((_time(human.get(k)) or approved) > approved for k in ('last_agent_reply_at', 'human_message_at', 'private_request_at'))
    if newer or (session.last_inbound_at and session.last_inbound_at > approved):
        raise ValueError('activity_after_grant')
    await cancel(db, session)
    await db.flush()
    key, _, _ = await _identity(db, conv)
    f = Followup(id=uuid4(), session_id=sid, source_run_id=source.id, policy_version=VERSION,
        purpose='silent_welcome', episode_id=uuid4(), step=1, recipient_key=key,
        source_revision=session.revision, due_at=pilot.now(),
        expires_at=(session.last_inbound_at + timedelta(hours=WINDOW_HOURS)) if session.last_inbound_at else pilot.now(),
        status='scheduled', reason='One founder-authorized check-in for the audited silent-opening cohort.',
        authorization={'grant_id': grant['id'], 'approved_at': grant['approved_at'],
            'owner': session.owner, 'status': session.status, 'revision': session.revision,
            'last_inbound_at': _iso(session.last_inbound_at), 'human_state': human})
    db.add(f)
    reason = await eligibility_reason(db, cfg, conv, session, f)
    if reason and reason != 'awaiting_source_delivery':
        f.status = 'expired' if reason == 'window_expired' else 'skipped'
        f.terminal_reason = reason
    return f


async def _accelerated_episode(db, cfg, f):
    if cfg.get('followups_v2_accelerated') is not True or f.authorization or not f.episode_id:
        return False
    origin = await db.scalar(select(Run.proposal).join(Followup, Followup.source_run_id == Run.id).where(
        Followup.episode_id == f.episode_id, Followup.step == 1))
    return bool(origin and origin.get('_followup_cadence_v2') == 'accelerated')


async def _reserve_budget_result(db, conv, f, cfg):
    """Transaction-scoped recipient lock protects the cap across conversations."""
    key, phone, sender = await _identity(db, conv)
    if not key or key != f.recipient_key:
        return False, None
    await db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': int(key[:15], 16)})
    cutoff = pilot.now() - timedelta(days=7)
    # Existing unversioned sends count too; never reset the budget at rollout.
    legacy_time = select(Outbound.id).where(Outbound.run_id == Followup.delivered_run_id,
        Outbound.created_at >= cutoff).exists()
    others = list(await db.scalars(select(Followup).join(Session, Session.id == Followup.session_id)
        .join(Conversation, Conversation.id == Session.conversation_id).join(Customer, Customer.id == Conversation.customer_id)
        .join(Channel, Channel.id == Conversation.channel_id).where(Followup.id != f.id,
            or_(Followup.recipient_key == key, and_(Followup.policy_version.is_(None),
                Channel.phone_number_id == sender, func.regexp_replace(Customer.phone, '[^0-9]', '', 'g') == phone)),
            or_(Followup.attempted_at >= cutoff,
                and_(Followup.reserved_at >= cutoff, Followup.status.in_(['queued', 'sent', 'unknown'])),
                and_(Followup.policy_version.is_(None), or_(Followup.created_at >= cutoff, legacy_time),
                    Followup.status.in_(['queued', 'sent', 'unknown']))))))
    accelerated = await _accelerated_episode(db, cfg, f)
    if len(others) >= (6 if accelerated else 2):
        return False, None
    if accelerated:
        # Count uncertain attempts and reservations as spent. Old sends retain
        # their actual timestamp, including legacy sends without v2 metadata.
        touches = []
        for other in others:
            at = other.attempted_at or other.reserved_at or other.accepted_at
            if not at:
                at = await db.scalar(select(func.max(Outbound.created_at)).where(
                    Outbound.run_id == other.delivered_run_id)) or other.created_at
            touches.append(at)
        if sum(at >= pilot.now() - timedelta(hours=24) for at in touches) >= 3:
            return False, None
        if touches and max(touches) + timedelta(hours=1) > pilot.now():
            return False, max(touches) + timedelta(hours=1)
    if f.reserved_at is None:
        f.reserved_at = pilot.now()
    return True, None


async def reserve_budget(db, conv, f, cfg=None):
    allowed, _ = await _reserve_budget_result(db, conv, f, cfg or await pilot.config(db))
    return allowed


async def finish_without_send(db, run, reason, status='skipped'):
    fid = (run.proposal or {}).get('_followup_id')
    if not fid:
        return False
    await db.flush()
    f = await db.get(Followup, UUID(fid), populate_existing=True)
    if not f or f.delivered_run_id != run.id or f.status not in ACTIVE:
        return False
    # Never relabel a possibly sent message as skipped or release its reservation.
    if await db.scalar(select(Outbound.id).where(Outbound.run_id == run.id,
        Outbound.status.in_(['attempting', 'unknown', 'sent'])).limit(1)):
        return False
    f.status, f.terminal_reason = status, re.sub(r'[^a-z0-9_]', '_', reason.casefold())[:80]
    run.status, run.error, run.lease_token, run.leased_until = 'no_reply', None, None, None
    run.proposal = {**(run.proposal or {}), '_followup_outcome': f.terminal_reason}
    await db.execute(update(Outbound).where(Outbound.run_id == run.id, Outbound.status == 'pending').values(status='cancelled'))
    return True


async def mark_attempt(db, run):
    """Commit with the outbox's attempting marker, before calling the provider."""
    fid = (run.proposal or {}).get('_followup_id')
    if fid:
        f = await db.get(Followup, UUID(fid))
        if f and f.policy_version == VERSION and f.delivered_run_id == run.id:
            f.attempted_at = f.attempted_at or pilot.now()


async def _sync_delivery(db, f):
    if not f.delivered_run_id:
        return
    run = await db.get(Run, f.delivered_run_id)
    if not run:
        f.status, f.terminal_reason = 'failed', 'delivery_run_missing'
        return
    messages = list(await db.scalars(select(Message).join(Outbound,
        Message.whatsapp_message_id == Outbound.provider_id).where(Outbound.run_id == run.id)))
    outbounds = list(await db.scalars(select(Outbound).where(Outbound.run_id == run.id)))
    if any(o.status in {'attempting', 'unknown', 'sent'} for o in outbounds):
        f.attempted_at = f.attempted_at or min(o.created_at for o in outbounds)
    if messages:
        f.accepted_at = f.accepted_at or min(m.created_at for m in messages)
        delivered = [m.delivered_at or m.read_at for m in messages if m.delivered_at or m.read_at]
        read = [m.read_at for m in messages if m.read_at]
        # A follow-up may now contain several required assets. Text delivery
        # alone must never mean the catalogue/shortlist reached the customer.
        complete = bool(outbounds) and len(messages) == len(outbounds) and all(o.status == 'sent' for o in outbounds)
        f.delivered_at = max(delivered) if complete and len(delivered) == len(outbounds) else None
        f.read_at = max(read) if complete and len(read) == len(outbounds) else None
        if any(m.failed_at and not (m.delivered_at or m.read_at) for m in messages):
            f.terminal_reason = 'provider_delivery_failed'
    if run.status in {'sent', 'cancelled', 'failed', 'unknown', 'no_reply'}:
        f.status = 'skipped' if run.status == 'no_reply' else run.status
        if run.error:
            f.terminal_reason = run.error[:80]


async def _plan_second(db, cfg, conv, session, run):
    first = await db.get(Followup, UUID(run.proposal['_followup_id']))
    if (not first or first.policy_version != VERSION or first.authorization
        or first.source_revision != session.revision or run.revision != session.revision
        or first.delivered_run_id != run.id):
        return None
    accelerated = await _accelerated_episode(db, cfg, first)
    if not accelerated and cfg.get('followups_v2_second_step') is not True:
        return None
    if first.step >= (3 if accelerated else 2):
        return None
    await _sync_delivery(db, first)
    if first.status != 'sent' or not first.delivered_at or not first.accepted_at:
        return None
    if await db.scalar(select(Followup.id).where(Followup.source_run_id == run.id)):
        return None
    if await db.scalar(select(Followup.id).where(Followup.session_id == session.id,
        Followup.id != first.id, Followup.status.in_(ACTIVE)).limit(1)):
        return None
    if await eligibility_reason(db, cfg, conv, session):
        return None
    if accelerated:
        due = (first.accepted_at + timedelta(hours=3) if first.step == 1 else
            max(session.last_inbound_at + timedelta(hours=20), first.accepted_at + timedelta(hours=6)))
    else:
        due = max(session.last_inbound_at + timedelta(hours=20), first.accepted_at + timedelta(hours=8))
    if due >= first.expires_at:
        return None
    await db.flush()
    db.add(Followup(id=uuid4(), session_id=session.id, source_run_id=run.id, policy_version=VERSION,
        purpose=first.purpose, episode_id=first.episode_id, step=first.step+1, recipient_key=first.recipient_key,
        source_revision=session.revision, due_at=due, expires_at=first.expires_at, status='scheduled',
        reason='Offer a different useful next step only if it adds value; otherwise skip.'))


async def reconcile(db, cfg):
    """Bounded repair of prospective missed planning and independent transport state."""
    if not _enabled(cfg):
        return
    rows = (await db.execute(select(Followup.id, Followup.session_id).join(Run,
        Run.id == Followup.delivered_run_id).where(Followup.policy_version == VERSION,
        Followup.status == 'queued', Run.status.in_(['sent', 'cancelled', 'failed', 'unknown', 'no_reply']))
        .order_by(Followup.created_at).limit(30))).all()
    receipts = (await db.execute(select(Followup.id, Followup.session_id).join(Outbound,
        Outbound.run_id == Followup.delivered_run_id).join(Message, Message.whatsapp_message_id == Outbound.provider_id)
        .where(Followup.policy_version == VERSION, Followup.status == 'sent',
            or_(and_(Followup.read_at.is_(None), Message.read_at.is_not(None)),
                and_(Followup.delivered_at.is_(None), Message.delivered_at.is_not(None)),
                and_(Followup.terminal_reason.is_(None), Message.failed_at.is_not(None),
                    Message.delivered_at.is_(None), Message.read_at.is_(None))))
        .order_by(Followup.created_at).limit(30))).all()
    rows = list(dict.fromkeys(rows + receipts))
    for fid, sid in rows:
        await db.commit()
        conv, session = await pilot.lock_session(db, sid)
        f = await db.get(Followup, fid, populate_existing=True)
        await _sync_delivery(db, f)
        if f.status == 'sent' and (cfg.get('followups_v2_second_step') or cfg.get('followups_v2_accelerated')):
            await _plan_second(db, cfg, conv, session, await db.get(Run, f.delivered_run_id))
    await db.commit()
    since = _time(cfg.get('followups_v2_since'))
    if not since:
        return
    candidates = (await db.execute(select(Run.id, Run.session_id).where(Run.status == 'sent', Run.created_at >= since,
        Run.proposal['_source'].astext.is_(None), Run.proposal['_followup_id'].astext.is_(None),
        Run.proposal['_followup_plan_v2'].astext.is_(None)).order_by(Run.created_at).limit(30))).all()
    for rid, sid in candidates:
        await db.commit()
        conv, session = await pilot.lock_session(db, sid)
        await plan_after_sent(db, cfg, conv, session, await db.get(Run, rid, populate_existing=True))
    await db.commit()


async def enqueue_due(db, cfg):
    if cfg.get('followups_v2_enabled') is not True:
        return await _legacy_enqueue_due(db, cfg)
    if not _enabled(cfg) or pilot.runtime_blocked(cfg):
        return
    await reconcile(db, cfg)
    # Unversioned future jobs must not form a second uncapped outreach engine.
    legacy = (await db.execute(select(Followup.id, Followup.session_id).where(Followup.policy_version.is_(None),
        Followup.status.in_(ACTIVE)).order_by(Followup.due_at).limit(30))).all()
    for fid, sid in legacy:
        await db.commit()
        conv, session = await pilot.lock_session(db, sid)
        f = await db.get(Followup, fid, populate_existing=True)
        if await adopt_legacy_plan(db, cfg, conv, session, f):
            continue
        await cancel_one(db, f)
        if f.status == 'cancelled':
            f.terminal_reason = 'plan_changed' if not f.delivered_run_id else 'policy_replaced'
    await db.commit()
    candidates = (await db.execute(select(Followup.id, Followup.session_id).where(
        Followup.policy_version == VERSION, Followup.status == 'scheduled', Followup.due_at <= pilot.now())
        .order_by(Followup.due_at, Followup.id).limit(30))).all()
    for fid, sid in candidates:
        await db.commit()
        conv, session = await pilot.lock_session(db, sid)
        f = await db.get(Followup, fid, populate_existing=True)
        if f.status != 'scheduled':
            continue
        reason = await eligibility_reason(db, cfg, conv, session, f)
        if reason == 'awaiting_source_delivery':
            # Evidence may arrive later, but never renew the original expiry.
            f.due_at = min(pilot.now() + timedelta(minutes=5), f.expires_at)
            continue
        if reason:
            f.status, f.terminal_reason = ('expired' if reason == 'window_expired' else 'skipped'), reason
            continue
        if await db.scalar(select(Run.id).where(Run.session_id == sid, Run.status.in_(['queued', 'running', 'sending'])).limit(1)):
            continue
        reserved, wait_until = await _reserve_budget_result(db, conv, f, cfg)
        if not reserved and wait_until and wait_until < f.expires_at:
            f.due_at = wait_until
            continue
        if not reserved:
            f.status, f.terminal_reason = 'skipped', 'recipient_cap'
            continue
        if f.purpose == WILL_RETURN:
            ack = await _will_return_anchor(db, f)
            if ack and await db.scalar(select(Run.id).where(Run.message_id == ack.id).limit(1)):
                ack = None
        else:
            ack = await db.scalar(select(Message).join(Outbound, Message.whatsapp_message_id == Outbound.provider_id).where(
                Message.conversation_id == conv.id, Outbound.run_id == f.source_run_id, Outbound.status == 'sent',
                or_(Outbound.payload['type'].astext == 'text',
                    and_(f.step > 1, Outbound.payload['_resource'].astext.in_(['design_catalogue', 'self_transfer'])),
                    and_(f.purpose == 'payment_help',
                    Outbound.payload['_payment_id'].astext.is_not(None))), Message.sender_type == SenderType.AI,
                Message.id.not_in(select(Run.message_id))).order_by(Message.created_at.desc()).limit(1))
        if not ack:
            f.status, f.terminal_reason = 'skipped', 'source_trigger_unavailable'
            continue
        delivery = Run(id=uuid4(), session_id=sid, message_id=ack.id, revision=session.revision, status='queued',
            proposal={'_followup_id': str(f.id), '_followup_reason': f.reason, '_followup_v2': True})
        db.add(delivery)
        await db.flush()
        f.status, f.delivered_run_id = 'queued', delivery.id
    await db.commit()


async def composition_context(db, run):
    f = await db.get(Followup, UUID(run.proposal['_followup_id']))
    session = await db.get(Session, run.session_id)
    messages = list(await db.scalars(select(Message).where(Message.conversation_id == session.conversation_id)
        .order_by(func.coalesce(Message.provider_sent_at, Message.created_at).desc(), Message.created_at.desc()).limit(12)))
    from app.services.customer_pilot_collaboration import guidance
    notes = await guidance(db, session)
    from app.services.customer_pilot_tasks import background_tasks
    tasks = await background_tasks(db, session.id, limit=3)
    lead = session.lead or {}
    from app.services.customer_pilot_asset_context import followup_assets, delivery_status
    conv = await db.get(Conversation, session.conversation_id)
    quoted_ids = {m.reply_to_message_id for m in messages if m.reply_to_message_id}
    quoted = {m.id: m for m in await db.scalars(select(Message).where(
        Message.conversation_id == session.conversation_id, Message.id.in_(quoted_ids)))} if quoted_ids else {}
    def message_context(m):
        return {'id': str(m.id), 'speaker': m.sender_type.value, 'type': m.message_type.value,
            'text': pilot.clean_context_text(m.content or '')[:1000],
            'delivery_status': delivery_status(m) if m.sender_type != SenderType.CUSTOMER else None}
    turns = [dict(message_context(m), **({'reply_to': message_context(quoted[m.reply_to_message_id])}
        if m.reply_to_message_id in quoted else {})) for m in reversed(messages)]
    source = await db.get(Run, f.source_run_id)
    quote = (source.quote or {}).get('spec', {}) if source else {}
    assets = await followup_assets(db, conv, run, turns, f.purpose, await pilot.config(db))
    return {'available_assets': assets, 'purpose': f.purpose or 'consideration', 'step': f.step, 'reason': f.reason,
        'summary': pilot.redact_sensitive_text(session.summary or '')[:1200],
        'lead': {k: pilot.clean_context_text(str(lead[k]))[:350] for k in ('heat', 'intent', 'goal', 'next_action') if k in lead},
        'active_chat_guidance': [pilot.clean_context_text(n['guidance'])[:600] for n in notes[-4:]],
        'background_tasks': [{'kind': t.kind, 'title': pilot.clean_context_text(t.title)[:120],
            'summary': pilot.clean_context_text(t.summary)[:350], 'status': t.status} for t in tasks],
        'payment_help': {'request_delivery_confirmed': True, 'payment_verified': False,
            'may_send_payment_request': False} if f.purpose == 'payment_help' else None,
        'messages': turns,
        'current_offer': {k: quote[k] for k in ('design_id', 'design_name', 'custom', 'tier', 'service', 'mx_variant', 'extra_cards') if k in quote},
        'expires_at': _iso(f.expires_at), 'one_time': bool(f.authorization)}
