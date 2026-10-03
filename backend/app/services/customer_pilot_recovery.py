"""Durable, bounded recovery of inference only. Never replay business effects."""
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.models.customer_pilot import PilotOutbound, PilotTask, PilotDesignJob

RETRYABLE = frozenset({'invalid_proposal', 'model_timeout', 'model_connection',
    'model_failed', 'model_start_failed', 'model_output_invalid', 'model_output_too_large'})
RETRY_DELAY_SECONDS = 8


async def handoff(db, conv, session, run, code, *, status='failed'):
    from app.services import customer_pilot as pilot
    await pilot.cancel_pending(db, session, 'reply_recovery_handoff')
    session.owner, session.status, session.last_error = 'human', 'paused', code
    from app.services import customer_pilot_handback as handback
    cfg = await pilot.config(db)
    if handback.enabled(cfg):
        await handback.block(db, conv, session, cfg, reason=code)
    conv.needs_attention = True
    run.status, run.error, run.lease_token, run.leased_until = status, code, None, None
    exists = await db.scalar(select(PilotTask.id).where(PilotTask.run_id == run.id,
        PilotTask.title == 'Reply needs team attention').limit(1))
    if not exists:
        db.add(PilotTask(id=uuid4(), session_id=session.id, run_id=run.id, kind='other', status='open',
            title='Reply needs team attention',
            summary='Automatic reply could not finish (' + code + '). Mira is paused. '
                'Review the latest customer messages and any delivery or payment records before replying. '
                'No automatic resend will be attempted.'))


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
        await handoff(db, conv, session, run, code)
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
