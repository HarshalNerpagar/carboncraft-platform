"""Durable private engineering jobs. No code or customer actions execute in the API.

Uses the existing staff-entry journal, with a separate worker credential and
lease. A deployed repair re-prepares the original instruction against fresh
context; it never replays a payment/send/identity approval.
"""
from datetime import timedelta
import hashlib
import hmac
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, func
from app.models import Agent, AgentRole
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as pilot

ACTIVE = {'eng_queued', 'eng_working', 'eng_release', 'eng_deploying'}
REPORT_STATES = {'testing', 'building', 'reviewing', 'release_review', 'deployed', 'failed', 'needs_information', 'no_change'}


def state(row):
    return dict((row.result or {}).get('engineering') or {})


def put(row, **changes):
    row.result = {**(row.result or {}), 'engineering': {**state(row), **changes, 'updated_at': pilot.now().isoformat()}}


async def enqueue(db, row, actor, cfg):
    """Only a current authenticated administrator's instruction commissions code."""
    if not cfg.get('engineering_enabled') or not actor or not actor.is_active or actor.role != AgentRole.ADMIN:
        return False
    if state(row):
        return False  # One engineering cycle per instruction; no recursive self-repair.
    issue = (row.result or {}).get('operation_issue') or {}
    if row.status == 'failed' and (row.result or {}).get('failure_stage') in {'reply_schema', 'reply_rendering', 'attachment', 'operation', 'design'}:
        stage = row.result['failure_stage']
        repeated = await db.scalar(select(Entry.id).where(Entry.id != row.id, Entry.actor_id == actor.id,
            Entry.created_at > pilot.now() - timedelta(days=1), Entry.status == 'failed',
            Entry.result['failure_stage'].astext == stage).limit(1))
        if repeated:
            issue = {'kind': 'capability_missing', 'summary': 'Investigate repeated private task preparation failures in '+stage+'. Error category: '+row.result.get('error', 'unknown')}
    if issue.get('kind') != 'capability_missing':
        return False
    row.status = 'eng_queued'
    put(row, phase='queued', summary=issue['summary'], attempts=0, requested_by=str(actor.id),
        requested_at=pilot.now().isoformat(), original_issue=issue, auto_release=False)
    row.result = {**row.result, 'answer': 'I have queued an engineering investigation for this capability. This request stays attached to the work; no customer action has been taken.', 'next_actions': []}
    return True


async def claim(db):
    cfg = await pilot.config(db)
    if not cfg.get('engineering_enabled') or pilot.runtime_blocked(cfg):
        return None
    if not await db.scalar(select(func.pg_try_advisory_xact_lock(74051005))):
        await db.rollback()
        return None
    # One engine globally; separate from conversational capacity. Expired build
    # leases may retry once. An uncertain deployment is never blindly repeated.
    rows = (await db.scalars(select(Entry).where(Entry.status.in_(ACTIVE))
        .order_by(Entry.created_at, Entry.id).with_for_update(skip_locked=True))).all()
    for row in rows:
        if row.status in {'eng_working', 'eng_deploying'}:
            if row.leased_until and row.leased_until > pilot.now():
                await db.commit()
                return None
            if row.status == 'eng_deploying':
                row.status = 'eng_failed'
                put(row, phase='failed', summary='Release was interrupted. Its saved release journal needs reconciliation before another deployment.')
            elif state(row).get('attempts', 0) >= 2:
                row.status = 'eng_failed'
                put(row, phase='failed', summary='Engineering stopped after two interrupted attempts. The diagnosis and original request are retained.')
            else:
                row.status = 'eng_queued'
            row.lease_token = None
    used = await db.scalar(select(func.count()).select_from(Entry).where(
        Entry.result['engineering']['started_at'].astext > (pilot.now() - timedelta(days=1)).isoformat()))
    for row in rows:
        if row.status not in {'eng_queued', 'eng_release'}:
            continue
        actor = await db.get(Agent, row.actor_id)
        if not actor or not actor.is_active or actor.role != AgentRole.ADMIN:
            row.status = 'eng_cancelled'
            put(row, phase='cancelled', summary='The commissioning administrator no longer has access.')
            continue
        release = row.status == 'eng_release'
        if not release and not state(row).get('started_at') and used >= int(cfg.get('engineering_daily_limit', 3)):
            continue
        from app.models.customer_pilot import PilotSession
        from app.models import Conversation
        session = await db.get(PilotSession, row.session_id)
        conv = await db.get(Conversation, session.conversation_id)
        if not await pilot.scoped(db, cfg, conv):
            row.status = 'eng_cancelled'
            put(row, phase='cancelled', summary='This chat is outside the enabled Mira scope.')
            continue
        row.lease_token = uuid4().hex
        row.leased_until = pilot.now() + timedelta(minutes=5)
        row.status = 'eng_deploying' if release else 'eng_working'
        put(row, phase='deploying' if release else 'investigating',
            attempts=state(row).get('attempts', 0) + (0 if release else 1),
            started_at=state(row).get('started_at') or pilot.now().isoformat())
        job = {'id': str(row.id), 'lease_token': row.lease_token, 'mode': 'release' if release else 'build',
            'instruction': row.content, 'issue': state(row).get('original_issue'),
            'package_id': state(row).get('package_id'), 'model': cfg['model']}
        await db.commit()
        return job
    await db.commit()
    return None


async def leased(db, identifier, token):
    row = await db.scalar(select(Entry).where(Entry.id == identifier).with_for_update())
    if not row or row.status not in {'eng_working', 'eng_deploying'} or not row.lease_token or not hmac.compare_digest(row.lease_token, token) or not row.leased_until or row.leased_until <= pilot.now():
        raise HTTPException(409, 'Engineering lease is no longer current')
    cfg = await pilot.config(db)
    actor = await db.get(Agent, row.actor_id)
    if not cfg.get('engineering_enabled') or not actor or not actor.is_active or actor.role != AgentRole.ADMIN:
        raise HTTPException(409, 'Engineering is disabled or its authority changed')
    return row


async def progress(db, identifier, token, report):
    row = await leased(db, identifier, token)
    phase = report['phase']
    if phase not in REPORT_STATES | {'investigating', 'deploying'}:
        raise HTTPException(422, 'Unknown engineering phase')
    # The trusted supervisor supplies these facts, never the chat model.
    details = {k: report[k] for k in ('summary', 'changed_files', 'tests', 'risk', 'package_id', 'base_commit', 'release_commit', 'auto_release', 'review_reason') if k in report}
    patch = report.get('patch')
    if patch is not None:
        if not report.get('package_id') or hashlib.sha256(patch.encode()).hexdigest() != report['package_id']:
            raise HTTPException(422, 'Release patch does not match its package identity')
        row.result = {**(row.result or {}), '_engineering_patch': patch}
    put(row, phase=phase, **details)
    if phase == 'release_review':
        if not state(row).get('package_id') or not (row.result or {}).get('_engineering_patch'):
            raise HTTPException(422, 'A release review needs its exact patch')
        row.status, row.lease_token = 'eng_review', None
    elif phase in {'failed', 'needs_information'}:
        row.status, row.lease_token = 'eng_failed', None
    elif phase in {'deployed', 'no_change'}:
        # Fresh preparation only. The old instruction is not execution consent.
        row.status, row.kind, row.lease_token, row.context_digest = 'queued', 'draft', None, None
        row.result = {'engineering': state(row), 'answer': 'Engineering finished. Mira is preparing the original request against the current conversation.'}
    else:
        if phase == 'deploying':
            row.status = 'eng_deploying'
        row.leased_until = pilot.now() + timedelta(minutes=5)
    await db.commit()
    return {'status': row.status}


async def decision(db, cid, actor, identifier, action, package_id=None):
    from app.services.customer_pilot_collaboration import access
    _, session, _ = await access(db, cid, actor, write=True)
    if actor.role != AgentRole.ADMIN:
        raise HTTPException(403, 'An administrator must review engineering releases')
    row = await db.scalar(select(Entry).where(Entry.id == identifier, Entry.session_id == session.id).with_for_update())
    if not row or not state(row):
        raise HTTPException(404, 'Engineering task unavailable')
    if action == 'cancel':
        if row.status == 'eng_deploying':
            raise HTTPException(409, 'Release has started. Wait for its verified result or rollback.')
        if row.status not in ACTIVE | {'eng_review', 'eng_failed'}:
            raise HTTPException(409, 'This engineering task is already finished')
        row.status, row.lease_token = 'eng_cancelled', None
        put(row, phase='cancelled', summary='Engineering cancelled by your team.', cancelled_by=str(actor.id))
    elif action == 'release':
        if not package_id or not hmac.compare_digest(state(row).get('package_id', ''), package_id):
            raise HTTPException(409, 'The release changed. Review the current patch.')
        if row.status in {'eng_release', 'eng_deploying'}:
            return {'status': row.status}
        if row.status != 'eng_review':
            raise HTTPException(409, 'No tested release is awaiting review')
        row.status = 'eng_release'
        put(row, phase='release_queued', approved_by=str(actor.id), approved_at=pilot.now().isoformat())
    await db.commit()
    return {'status': row.status}
