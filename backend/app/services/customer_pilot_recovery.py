"""Durable, bounded recovery of inference only. Never replay business effects."""
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from app.models.customer_pilot import PilotOutbound, PilotTask, PilotDesignJob, PilotRun

RETRYABLE = frozenset({'invalid_proposal', 'model_timeout', 'model_connection',
    'model_failed', 'model_start_failed', 'model_output_invalid', 'model_output_too_large'})
RETRY_DELAY_SECONDS = 8


async def clean_failed_reply(db, run):
    """Allow one explicit retry of a known pre-effect inference failure.

    The automatic retry is intentionally bounded. Once the runtime has been
    restored, an operator may request one fresh inference for the same genuine
    customer turn, but only while its failure is known to be pre-effect. Never
    retry a provider attempt, quote, payment, follow-up or design operation.
    """
    value = run.proposal or {}
    if (run.status != 'failed' or run.error not in RETRYABLE or run.quote
        or int(value.get('_operator_retry_count', 0) or 0) >= 1
        or any(not k.startswith('_') for k in value)
        or any(value.get(k) for k in ('_source', '_payment_id', '_payment_confirmation', '_followup_id'))):
        return False
    if (await db.scalar(select(PilotOutbound.id).where(PilotOutbound.run_id == run.id).limit(1))
        or await db.scalar(select(PilotDesignJob.id).where(PilotDesignJob.run_id == run.id).limit(1))):
        return False
    tasks = list(await db.scalars(select(PilotTask).where(PilotTask.run_id == run.id)))
    return all(t.kind == 'other' and t.title == 'Reply needs team attention' for t in tasks)


async def resumable_reply_failure(db, session):
    from app.services import customer_pilot_handback as handback
    from app.services.customer_pilot_staff_control import dispatch_pending
    if (session.owner != 'human' or session.status != 'paused' or session.last_error not in RETRYABLE
        or handback.mode(session) != 'blocked'
        or (session.handback_state or {}).get('reason') != session.last_error
        or (session.handback_state or {}).get('manual_send', {}).get('status') in {'sending', 'unknown'}):
        return False
    if await dispatch_pending(db, session) or await handback._uncertain(db, session):
        return False
    run = await db.scalar(select(PilotRun).where(PilotRun.session_id == session.id)
        .order_by(PilotRun.created_at.desc()).limit(1))
    return bool(run and await clean_failed_reply(db, run))


async def resolve_reply_incidents(db, session, note):
    """Resolve only this technical incident, never business/ownership tasks."""
    tasks = list(await db.scalars(select(PilotTask).where(PilotTask.session_id == session.id,
        PilotTask.kind == 'other', PilotTask.title == 'Reply needs team attention',
        PilotTask.status.in_(['open', 'in_progress']))))
    for task in tasks:
        run = await db.get(PilotRun, task.run_id)
        if run and await clean_failed_reply(db, run):
            task.status, task.resolution_note = 'resolved', note
            task.closed_at, task.closed_by = datetime.now(timezone.utc), 'recovery'


async def handoff(db, conv, session, run, code, *, status='failed', pause=True):
    from app.services import customer_pilot as pilot
    await pilot.cancel_pending(db, session, 'reply_recovery_handoff')
    if pause:
        session.owner, session.status, session.last_error = 'human', 'paused', code
    else:
        session.last_error = None
    from app.services import customer_pilot_handback as handback
    cfg = await pilot.config(db)
    if pause and handback.enabled(cfg):
        await handback.block(db, conv, session, cfg, reason=code)
    conv.needs_attention = True
    run.status, run.error, run.lease_token, run.leased_until = status, code, None, None
    exists = await db.scalar(select(PilotTask.id).where(PilotTask.run_id == run.id,
        PilotTask.title == 'Reply needs team attention').limit(1))
    if not exists:
        from app.services.customer_pilot_tasks import record_task
        await record_task(db, session, run, kind='other', title='Reply needs team attention',
            summary='Automatic reply could not finish (' + code + '). '
                + ('Mira is paused. ' if pause else 'Nothing was sent or changed. Mira remains available for new customer messages. ')
                + 'Review the latest customer messages and any delivery or payment records before replying. '
                'No automatic resend will be attempted.')


async def recover_or_handoff(db, conv, session, run, code, metrics):
    from app.services import customer_pilot as pilot
    previous = run.proposal or {}
    history = list(previous.get('_recovery', {}).get('failures', []))[:1]
    retry_already_used = bool(history)
    failed_at = pilot.now()
    history.append({'code': code, 'at': failed_at.isoformat(), 'metrics': metrics or {}})
    # An inference callback is safe to retry only before entering completion's
    # effect phase. Do not extend this to abandoned leases or provider failures:
    # those may have succeeded outside the transaction.
    clean = (not run.quote and not previous.get('_payment_confirmation')
        and not any(not k.startswith('_') for k in previous)
        and not await db.scalar(select(PilotOutbound.id).where(PilotOutbound.run_id == run.id).limit(1))
        and not await db.scalar(select(PilotDesignJob.id).where(PilotDesignJob.run_id == run.id).limit(1)))
    # Queue age is not attempt age. An old queued turn may have only just been
    # claimed. The active inference lease bounds this actual failure callback;
    # fail_run and the next claim separately enforce revision/owner/window checks.
    # Expired/abandoned attempts and any commercial effects remain non-retryable.
    active_attempt = bool(run.status == 'running' and run.leased_until and run.leased_until > failed_at)
    retry = code in RETRYABLE and not retry_already_used and clean and active_attempt
    run.proposal = {**previous, '_recovery': {'failures': history}, '_runtime': metrics or {}}
    run.error = code
    if not previous.get('_followup_v2'):
        session.last_error = code
    run.latency_ms = (metrics or {}).get('elapsed_ms')
    if retry:
        run.status, run.lease_token, run.leased_until = 'queued', None, None
        run.proposal = {**run.proposal,
            '_retry_due_at': (failed_at + timedelta(seconds=RETRY_DELAY_SECONDS)).isoformat()}
    elif previous.get('_followup_v2'):
        from app.services.customer_pilot_followups import finish_without_send
        await finish_without_send(db, run, code, status='failed')
    else:
        # Rejected preparation has no uncertain provider effects. Keep the
        # unanswered turn visible without disabling every future conversation.
        await handoff(db, conv, session, run, code, pause=not (code == 'invalid_proposal' and clean))
    await db.commit()
    return {'status': 'retry_queued' if retry else run.status}


def feedback(run):
    history = (run.proposal or {}).get('_recovery', {}).get('failures', []) if run else []
    if not history:
        return None
    last = history[-1]
    return {'attempt': 2, 'previous_error': last['code'],
        'validation_reason': last.get('metrics', {}).get('validation_reason'),
        'validation_errors': last.get('metrics', {}).get('validation_errors', [])}
