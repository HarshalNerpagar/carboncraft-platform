"""Private collaboration coordinates effects without taking over the chat."""
from fastapi import HTTPException
from sqlalchemy import select, delete

from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound, PilotTask as Task, PilotDesignJob as DesignJob
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry


def control_stamp(conv, session):
    return {'owner': session.owner, 'status': session.status,
            'assigned_to': str(conv.assigned_to_id), 'revision': session.revision}


def control_current(row, conv, session):
    saved = (row.result or {}).get('execution_control')
    if saved:
        return saved == control_stamp(conv, session)
    # Pre-release actions were explicitly paused and cannot acquire new rights.
    return session.owner == 'human' and session.status == 'paused'


async def dispatch_pending(db, session, *, excluding=None):
    from app.services.order_payment_continuation import active_send
    if await active_send(db, session.conversation_id):
        return True
    query = select(Entry).where(Entry.session_id == session.id,
        Entry.status.in_(['sending', 'executing', 'unknown', 'action_review_needed']))
    if excluding:
        query = query.where(Entry.id != excluding)
    for entry in await db.scalars(query):
        if entry.status in {'sending', 'executing', 'unknown'}:
            return True
        if any(s.get('status') in {'sending', 'unknown'}
               for s in (entry.result or {}).get('notifications', [])):
            return True
    return False


async def sent_resources(db, session, cutoff):
    from sqlalchemy import or_
    from app.models import Message
    return list(await db.scalars(select(Entry.result['resource_id'].astext)
        .join(Message, Message.id == Entry.sent_message_id)
        .where(Entry.session_id == session.id, Entry.status.in_(['sent', 'completed']),
            Message.conversation_id == session.conversation_id, Message.created_at >= cutoff,
            Message.whatsapp_message_id.is_not(None), Entry.result['resource_id'].astext.is_not(None),
            or_(Message.failed_at.is_(None), Message.delivered_at.is_not(None), Message.read_at.is_not(None)))))


async def begin_action(db, conv, session, row):
    """Caller owns the conversation lock; persist this stamp with the outbox."""
    from app.services import customer_pilot as pilot
    if await dispatch_pending(db, session, excluding=row.id):
        raise HTTPException(409, 'Another customer action is still sending or needs delivery review.')
    await pilot.cancel_pending(db, session, 'staff_approved_action')
    row.result = {**(row.result or {}), 'execution_control': control_stamp(conv, session)}


async def refresh_context(db, conv, session):
    """Replace an obsolete inference, retaining the unanswered customer turn.

    Does not replay cancelled/historical work or effects, or resume a human chat.
    Follow-ups are optional and are invalidated by staff context changes.
    """
    from app.services import customer_pilot as pilot
    if session.owner != 'pilot' or session.status != 'active':
        return
    if await dispatch_pending(db, session):
        return  # Guidance applies to the next turn, not an already approved effect.
    sending = list(await db.scalars(select(Run).where(Run.session_id == session.id,
        Run.revision == session.revision, Run.status == 'sending')))
    for current in sending:
        value = current.proposal or {}
        effects = any(value.get(k) for k in ('_source', '_payment_id', '_payment_confirmation',
            'payment_offer', 'payment_decision', 'order_change', 'shipping_address',
            'design_request', 'tasks', 'request_human'))
        outputs = list(await db.scalars(select(Outbound).where(Outbound.run_id == current.id)))
        if (effects or any(o.status != 'pending' or o.provider_id for o in outputs)
            or await db.scalar(select(Task.id).where(Task.run_id == current.id).limit(1))
            or await db.scalar(select(DesignJob.id).where(DesignJob.run_id == current.id).limit(1))):
            return  # Finish recorded effects; never replay them for a wording change.
    run = await db.scalar(select(Run).where(Run.session_id == session.id,
        Run.revision == session.revision, Run.status.in_(['queued', 'running', 'sending']))
        .order_by(Run.created_at.desc()).limit(1))
    proposal = dict(run.proposal or {}) if run else {}
    resumable = run and not any(proposal.get(k) for k in
        ('_followup_id', '_source', '_payment_id'))
    await pilot.cancel_pending(db, session, 'staff_context_changed')
    if resumable:
        # These rows were proved unattempted under the conversation lock. Remove
        # obsolete ordinals before completing the replacement of the same turn.
        await db.execute(delete(Outbound).where(Outbound.run_id == run.id, Outbound.status == 'cancelled'))
        run.status, run.error, run.lease_token, run.leased_until = 'queued', None, None, None
        run.revision = session.revision
        # Keep onboarding due time, not a failed inference's retry bookkeeping.
        run.proposal = {k: v for k, v in proposal.items()
                        if k.startswith('_onboarding_') or k == '_payment_confirmation'} or None
