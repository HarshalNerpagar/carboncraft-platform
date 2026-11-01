"""Sanitized accounting separate from commercial actions and cancelled leases."""
import hashlib
import hmac
import math
from datetime import datetime, timezone, timedelta
from uuid import UUID, uuid4
from fastapi import HTTPException
from sqlalchemy import select, delete
from app.models.customer_pilot_usage import PilotInferenceAttempt as Attempt, PilotQuotaSnapshot as Snapshot
from app.models.payment_proof_capture import PaymentProofCapture as ProofCapture
from app.models.customer_pilot import PilotRun as Run, PilotDesignJob as Design, PilotSession as Session
from app.models.customer_pilot_collaboration import PilotStaffEntry as StaffJob
from app.models import Conversation, Customer
from app.utils.phone import to_wa_send_number

COUNTERS = ('input_bytes', 'elapsed_ms', 'input_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_output_tokens', 'image_count', 'policy_bytes', 'context_bytes', 'schema_bytes')
MAX_SNAPSHOTS = 4096


def clean_metrics(value):
    value = value if isinstance(value, dict) else {}
    result = {k: value[k] for k in COUNTERS if type(value.get(k)) is int and 0 <= value[k] < 1_000_000_000}
    if result.get('cached_input_tokens', 0) > result.get('input_tokens', 0):
        result.pop('cached_input_tokens', None)
    if result.get('image_count', 0) > 4:
        result.pop('image_count', None)
    return result


async def issue_attempt(db, job, *, kind='chat'):
    """Called once by the claim route. A lost response records issued, not spent."""
    if job is None or job.get('attempt_id'):
        return job
    row = await db.get(ProofCapture if kind == 'payment_proof' else StaffJob if kind in {'staff', 'staff_design'} else Design if kind == 'design' else Run, UUID(job['id']))
    if not row or row.status != 'running' or not row.lease_token or not hmac.compare_digest(row.lease_token, job['lease_token']):
        return None
    session = await db.get(Session, row.session_id)
    conv = await db.get(Conversation, session.conversation_id)
    customer = await db.get(Customer, conv.customer_id)
    from app.services import customer_pilot as pilot
    cfg = await pilot.config(db)
    workload = kind if kind in {'staff', 'staff_design', 'payment_proof'} else 'design' if kind == 'design' else ('founder' if to_wa_send_number(customer.phone or '') == cfg.get('recipient') else ('followup' if (row.proposal or {}).get('_followup_id') else 'chat'))
    token = uuid4().hex + uuid4().hex
    attempt = Attempt(id=uuid4(), session_id=row.session_id,
        run_id=None if kind in {'staff', 'staff_design', 'payment_proof'} else row.run_id if kind == 'design' else row.id,
        design_job_id=row.id if kind == 'design' else None,
        staff_job_id=row.id if kind in {'staff', 'staff_design'} else None,
        proof_capture_id=row.id if kind == 'payment_proof' else None,
        token_sha256=hashlib.sha256(token.encode()).hexdigest(), model=job['model'],
        workload=workload, outcome='issued')
    db.add(attempt)
    await db.commit()
    return {**job, 'attempt_id': str(attempt.id), 'attempt_token': token}


async def record_attempt(db, identifier, token, outcome, metrics):
    # This independent row can be written even after STOP, takeover, cancellation,
    # or lease expiry. It cannot authorize model output or commercial actions.
    row = await db.scalar(select(Attempt).where(Attempt.id == identifier).with_for_update())
    if not row or not hmac.compare_digest(row.token_sha256, hashlib.sha256(token.encode()).hexdigest()):
        raise HTTPException(404, 'Inference attempt unavailable')
    if row.outcome != 'issued':
        return {'status': 'recorded'}
    if outcome not in {'completed', 'failed'}:
        raise HTTPException(422, 'Invalid accounting outcome')
    row.metrics = clean_metrics(metrics)
    row.outcome = outcome
    row.reported_at = datetime.now(timezone.utc)
    await db.commit()
    return {'status': 'recorded'}


async def attempt_active(db, identifier, token):
    attempt = await db.get(Attempt, identifier)
    if not attempt or not hmac.compare_digest(attempt.token_sha256, hashlib.sha256(token.encode()).hexdigest()):
        raise HTTPException(404, 'Inference attempt unavailable')
    if attempt.proof_capture_id:
        from app.services import order_payment_proofs as proofs, customer_pilot as pilot
        job = await db.get(ProofCapture, attempt.proof_capture_id)
        cfg = await pilot.config(db)
        return {'active': bool(attempt.outcome == 'issued' and job and job.status == 'running'
            and job.leased_until and job.leased_until > pilot.now() and not pilot.runtime_blocked(cfg)
            and await proofs.in_scope(db, cfg, job))}
    if attempt.staff_job_id:
        from app.services import customer_pilot_collaboration as collaboration, customer_pilot as pilot
        from app.models import Agent
        entry = await db.get(StaffJob, attempt.staff_job_id)
        session = await db.get(Session, attempt.session_id)
        conv = await db.get(Conversation, session.conversation_id)
        cfg = await pilot.config(db)
        actor = await db.get(Agent, entry.actor_id) if entry else None
        active = (attempt.outcome == 'issued' and entry and entry.status == 'running'
            and entry.leased_until and entry.leased_until > pilot.now()
            and actor and collaboration.can_edit(conv, actor)
            and not pilot.runtime_blocked(cfg) and await pilot.scoped(db, cfg, conv)
            and (not (entry.result or {}).get('_receipt_scan') or await collaboration.current(db, entry, conv, session, cfg)))
        return {'active': bool(active)}
    run = await db.get(Design if attempt.design_job_id else Run, attempt.design_job_id or attempt.run_id)
    session = await db.get(Session, attempt.session_id)
    from app.services import customer_pilot as pilot
    cfg = await pilot.config(db)
    conv = await db.get(Conversation, session.conversation_id)
    active = (attempt.outcome == 'issued' and run and run.status == 'running'
        and run.leased_until and run.leased_until > pilot.now()
        and not pilot.runtime_blocked(cfg) and await pilot.scoped(db, cfg, conv))
    if attempt.design_job_id:
        active = active and session.status == 'active' and session.owner == 'pilot'
    else:
        active = active and run.revision == session.revision and await pilot.run_owner_allowed(db, cfg, conv, session, run)
        if active:
            from app.services import customer_pilot_typing as pilot_typing
            pilot_typing.start(run.id)  # refresh at most every 20 s while this run is active; fire and forget
    return {'active': bool(active)}


def clean_quota(value):
    if not isinstance(value, dict):
        return {}
    result = {}
    if value.get('plan_type') in {'free','go','plus','pro','team','business','enterprise','edu'}:
        result['plan_type'] = value['plan_type']
    for name in ('primary','secondary'):
        w = value.get(name)
        if not isinstance(w, dict): continue
        u, m, r = w.get('used_percent'), w.get('window_minutes'), w.get('resets_at')
        if type(u) in (int,float) and math.isfinite(u) and 0 <= u <= 100 and type(m) is int and 0 < m <= 1000000 and type(r) is int and r >= 0:
            result[name] = {'used_percent':u,'window_minutes':m,'resets_at':r}
    return result if any(k in result for k in ('primary','secondary')) else {}


async def record_quota(db, quota):
    """Caller holds settings lock. Unchanged heartbeats create <=1 point/5min."""
    quota = clean_quota(quota)
    if not quota: return
    latest = await db.scalar(select(Snapshot).order_by(Snapshot.created_at.desc()).limit(1))
    now = datetime.now(timezone.utc)
    if latest and latest.quota == quota and now - latest.created_at < timedelta(minutes=5):
        return
    db.add(Snapshot(id=uuid4(), quota=quota, created_at=now))
    await db.flush()
    stale = select(Snapshot.id).order_by(Snapshot.created_at.desc(),Snapshot.id.desc()).offset(MAX_SNAPSHOTS)
    await db.execute(delete(Snapshot).where(Snapshot.id.in_(stale)))


def summarize(attempts):
    result = {'attempts':len(attempts),'reported_attempts':0,'measured_attempts':0,'input_tokens':0,'cached_input_tokens':0,'output_tokens':0,'reasoning_output_tokens':0,'image_attachments':0,'by_workload':{},'by_model':{}}
    for row in attempts:
        metrics = clean_metrics(row.metrics)
        result['reported_attempts'] += row.outcome != 'issued'
        result['measured_attempts'] += 'input_tokens' in metrics
        for key in ('input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens'):
            result[key] += metrics.get(key,0)
        result['image_attachments'] += metrics.get('image_count',0)
        for key, group in [('by_workload',row.workload),('by_model',row.model)]:
            item = result[key].setdefault(group, {'attempts':0,'measured_attempts':0,'input_tokens':0,'cached_input_tokens':0,'output_tokens':0})
            item['attempts'] += 1
            item['measured_attempts'] += 'input_tokens' in metrics
            for field in ('input_tokens','cached_input_tokens','output_tokens'):item[field] += metrics.get(field,0)
    result['unreported_attempts'] = result['attempts'] - result['reported_attempts']
    return result
