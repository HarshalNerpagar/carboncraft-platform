"""Durable guide-first onboarding; waiting never occupies a model worker."""
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.models import Message
from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound
from app.services import customer_pilot as pilot

SOURCE = "onboarding_guide"


async def state(db, cfg, session):
    """first_reply ignores our guide; pending_intro stays true until a real reply."""
    cutoff = pilot.context_start(cfg, session)
    conversational = (session.handback_state or {}).get('skip_onboarding') or await db.scalar(select(Run.id).where(Run.session_id == session.id,
        Run.created_at >= cutoff, Run.status == "sent",
        Run.proposal['_source'].astext.is_distinct_from(SOURCE)).limit(1))
    if not conversational:
        # A team-reviewed Mira answer is part of the same conversation. It must
        # not restart onboarding merely because its outbox is a private entry.
        from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
        conversational = await db.scalar(select(Message.id).join(Entry,
            Entry.sent_message_id == Message.id).where(Entry.session_id == session.id,
            Entry.status.in_(['sent', 'completed']), Message.created_at >= cutoff,
            Message.conversation_id == session.conversation_id,
            Message.failed_at.is_(None) | Message.delivered_at.is_not(None) | Message.read_at.is_not(None)
        ).limit(1))
    guide = await db.scalar(select(Message).join(Outbound,
        Message.whatsapp_message_id == Outbound.provider_id).join(Run, Run.id == Outbound.run_id).where(
        Run.session_id == session.id, Run.created_at >= cutoff,
        Run.proposal['_source'].astext == SOURCE, Outbound.status == 'sent',
        Outbound.payload['_resource'].astext == 'order_guide',
        Message.conversation_id == session.conversation_id).order_by(Message.created_at).limit(1))
    delay = cfg.get('welcome_delay_seconds', 0)
    from app.services.customer_pilot_orders import bypass_welcome
    support = await bypass_welcome(db, session, cfg)
    # Owner brain: no cold guide and no hold. Her first reply carries the guide card after her own words.
    from app.services.customer_pilot_brain import brain_for
    owner = brain_for(cfg, session.conversation_id, session) == 'owner'
    enabled = not owner and not support and cfg.get('welcome_video', True) and type(delay) is int and 0 < delay <= 600
    return {'enabled': bool(enabled), 'first_reply': not bool(conversational),
        'support': support,
        'pending_intro': bool(guide and not conversational),
        'guide_sent_at': guide.created_at if guide else None,
        'due_at': guide.created_at + timedelta(seconds=delay) if guide and enabled else None,
        'guide_message_id': guide.id if guide else None}


async def enqueue_intro(db, cfg, session):
    info = await state(db, cfg, session)
    if not info['enabled'] or not info['pending_intro']:
        return
    if await db.scalar(select(Run.id).where(Run.session_id == session.id,
        Run.status.in_(['queued', 'running', 'sending'])).limit(1)):
        return
    # The genuine outgoing guide is a durable source, never a fabricated inbound.
    # A prior cancelled/failed intro must not be automatically replayed.
    if await db.scalar(select(Run.id).where(Run.message_id == info['guide_message_id'])):
        return
    from app.services.customer_pilot_flow import first_burst_is_real
    # A customer who has already asked something real is answered at once; only a bare hello waits out the hold.
    due_at = pilot.now() if await first_burst_is_real(db, cfg, session) else info['due_at']
    db.add(Run(id=uuid4(), session_id=session.id, message_id=info['guide_message_id'],
        revision=session.revision, status='queued', proposal={'_onboarding_intro': True,
            '_onboarding_due_at': due_at.isoformat()}))


async def recover(db, cfg):
    """Recover a crash between committed guide delivery and queued introduction."""
    if not cfg.get('welcome_delay_seconds') or not cfg.get('welcome_video', True):
        return
    used_sources = select(Run.message_id)
    candidates = (await db.execute(select(Run.id, Run.session_id).join(Outbound, Outbound.run_id == Run.id)
        .join(Message, Message.whatsapp_message_id == Outbound.provider_id).where(
        Run.status == 'sent', Run.proposal['_source'].astext == SOURCE,
        Run.proposal['_onboarding_recovery_done'].astext.is_distinct_from('true'),
        Outbound.status == 'sent', Message.id.not_in(used_sources))
        .order_by(Run.created_at).limit(20))).all()
    for rid, sid in candidates:
        await db.commit()
        conv, session = await pilot.lock_session(db, sid)
        if session.owner == 'pilot' and session.status == 'active' and await pilot.scoped(db, cfg, conv):
            await enqueue_intro(db, cfg, session)
        guide = await db.get(Run, rid, populate_existing=True)
        guide.proposal = {**guide.proposal, '_onboarding_recovery_done': True}
        await db.commit()


async def prepare(db, cfg, conv, session, run):
    """Return True when this candidate waits or was handled without inference."""
    if not cfg.get('welcome_delay_seconds') or not cfg.get('welcome_video', True):
        return False
    info = await state(db, cfg, session)
    if not info['enabled'] or not info['first_reply']:
        return False
    if info['guide_sent_at']:
        from app.services.customer_pilot_flow import first_burst_is_real
        if pilot.now() < info['due_at'] and not await first_burst_is_real(db, cfg, session):
            # Persist scheduling data so waiting introductions cannot monopolize
            # the oldest candidate page on subsequent polls.
            run.proposal = {**(run.proposal or {}), '_onboarding_due_at': info['due_at'].isoformat()}
            return True
        return False
    # A payment/follow-up with a prior conversation must keep its existing path.
    if (run.proposal or {}).get('_payment_confirmation') or (run.proposal or {}).get('_followup_id'):
        return False
    run.status, run.leased_until = 'sending', pilot.now() + timedelta(seconds=180)
    run.proposal = {'_source': SOURCE, 'request_human': False,
        '_runtime': {'inference_skipped': True, 'reason': 'deterministic_order_guide'}}
    db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, status='pending',
        payload=pilot.tracked_resource_payload('order_guide')))
    await db.commit()
    await pilot.dispatch(db, run.id)
    conv, session = await pilot.lock_session(db, session.id)
    if session.owner == 'pilot' and session.status == 'active' and await pilot.scoped(db, cfg, conv):
        await enqueue_intro(db, cfg, session)
    run.proposal = {**run.proposal, '_onboarding_recovery_done': True}
    await db.commit()
    return True
