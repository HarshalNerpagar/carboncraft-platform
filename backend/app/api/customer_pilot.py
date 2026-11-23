"""Narrow bearer-auth bridge for the isolated founder-pilot worker."""
import hashlib
import hmac
import json
import math
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.database import get_db
from app.services import customer_pilot as pilot

router = APIRouter(prefix="/internal/customer-pilot", tags=["Founder pilot worker"])


async def worker_db(db=Depends(get_db), authorization: Annotated[str | None, Header()] = None):
    cfg = await pilot.config(db)
    expected = cfg.get("token_sha256", "")
    token = authorization[7:] if authorization and authorization.startswith("Bearer ") and len(authorization) < 200 else ""
    actual = hashlib.sha256(token.encode()).hexdigest()
    if not token or not expected or not hmac.compare_digest(expected, actual):
        raise HTTPException(401, "Invalid pilot worker credential")
    return db


async def engineering_db(db=Depends(get_db), authorization: Annotated[str | None, Header()] = None):
    cfg = await pilot.config(db)
    expected = cfg.get('engineering_token_sha256', '')
    token = authorization[7:] if authorization and authorization.startswith('Bearer ') and len(authorization) < 200 else ''
    if not token or not expected or not hmac.compare_digest(expected, hashlib.sha256(token.encode()).hexdigest()):
        raise HTTPException(401, 'Invalid engineering worker credential')
    return db


class EngineeringProgress(BaseModel):
    model_config = ConfigDict(extra='forbid')
    lease_token: str = Field(min_length=32, max_length=64)
    phase: Literal['investigating', 'building', 'testing', 'reviewing', 'deploying', 'release_review', 'deployed', 'failed', 'needs_information', 'no_change']
    summary: str = Field(max_length=1800)
    changed_files: list[str] = Field(default_factory=list, max_length=20)
    tests: str = Field(default='', max_length=2400)
    risk: str = Field(default='', max_length=200)
    review_reason: str = Field(default='', max_length=1000)
    package_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    base_commit: str | None = Field(default=None, pattern=r'^[a-f0-9]{40}$')
    release_commit: str | None = Field(default=None, pattern=r'^[a-f0-9]{40}$')
    auto_release: bool = False
    patch: str | None = Field(default=None, max_length=120000)


@router.post('/engineering/claim')
async def engineering_claim(db=Depends(engineering_db)):
    from app.services.customer_pilot_engineering import claim
    return {'job': await claim(db)}


@router.post('/engineering/{job_id}/progress')
async def engineering_progress(job_id: UUID, body: EngineeringProgress, db=Depends(engineering_db)):
    from app.services.customer_pilot_engineering import progress
    return await progress(db, job_id, body.lease_token, body.model_dump(exclude_unset=True, exclude={'lease_token'}))


class Completion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=32, max_length=64)
    proposal: dict
    model: str = Field(max_length=80)
    latency_ms: int = Field(ge=0, le=150000)
    metrics: dict | None = None


class Failure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=32, max_length=64)
    error_code: str = Field(pattern=r"^[a-z0-9_]{1,64}$")
    metrics: dict | None = None


def safe_metrics(value):
    """Only bounded numeric counters and fixed categories can enter audit JSON."""
    result = {}
    for key in ("input_bytes", "elapsed_ms", "input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"):
        v = (value or {}).get(key)
        if type(v) is int and 0 <= v < 1_000_000_000:
            result[key] = v
    for key, choices in {"last_event": {"thread.started", "turn.started", "turn.completed", "turn.failed", "item.started", "item.completed", "error"},
                         "failure_category": {"usage_limit", "authentication", "connection"}}.items():
        if isinstance((value or {}).get(key), str) and value[key] in choices:
            result[key] = value[key]
    return result


@router.post("/claim")
async def claim(db=Depends(worker_db)):
    from app.services.customer_pilot_usage import issue_attempt
    from app.services import customer_pilot_collaboration as collaboration
    from app.services import order_payment_proofs as proofs
    proof = await proofs.claim(db)
    if proof:
        return {"job": await issue_attempt(db, proof, kind='payment_proof')}
    job = await pilot.claim(db)
    if job:
        issued = await issue_attempt(db, job)
        from app.services.customer_pilot_brain import VERSION as OWNER_PROMPT_VERSION
        if issued and issued.get('prompt_version') == OWNER_PROMPT_VERSION:
            from app.services import customer_pilot_typing as pilot_typing
            pilot_typing.start(issued['id'])  # owner brain only; fire and forget, never affects the turn
        return {"job": issued}
    job = await collaboration.claim(db)
    if job:
        return {"job": await issue_attempt(db, job, kind='staff')}
    from app.services import customer_pilot_learning_analysis as learning
    return {"job": await learning.claim(db)}


@router.post('/payment-proofs/{job_id}/complete')
async def complete_payment_proof(job_id: UUID, body: Completion, db=Depends(worker_db)):
    from app.services import order_payment_proofs as proofs
    return await proofs.complete(db, job_id, body.lease_token, body.proposal, body.model)


@router.post('/payment-proofs/{job_id}/fail')
async def fail_payment_proof(job_id: UUID, body: Failure, db=Depends(worker_db)):
    from app.services import order_payment_proofs as proofs
    return await proofs.fail(db, job_id, body.lease_token, body.error_code)


@router.post('/learning/{report_id}/complete')
async def complete_learning(report_id: str, body: Completion, db=Depends(worker_db)):
    from app.services import customer_pilot_learning_analysis as learning
    if len(report_id) != 20 or any(c not in '0123456789abcdef' for c in report_id):
        raise HTTPException(404, 'Learning review unavailable')
    if len(json.dumps(body.proposal, ensure_ascii=False).encode('utf-8')) > 64000:
        raise HTTPException(413, 'Learning review too large')
    return await learning.complete(db, report_id, body.lease_token, body.proposal,
        body.model, body.latency_ms, safe_metrics(body.metrics))


@router.post('/learning/{report_id}/fail')
async def fail_learning(report_id: str, body: Failure, db=Depends(worker_db)):
    from app.services import customer_pilot_learning_analysis as learning
    if len(report_id) != 20 or any(c not in '0123456789abcdef' for c in report_id):
        raise HTTPException(404, 'Learning review unavailable')
    return await learning.fail(db, report_id, body.lease_token, body.error_code, safe_metrics(body.metrics))


@router.post('/staff/{job_id}/complete')
async def complete_staff(job_id: UUID, body: Completion, db=Depends(worker_db)):
    from app.services import customer_pilot_collaboration as collaboration
    if len(json.dumps(body.proposal)) > 12000:
        raise HTTPException(413, 'Private reply too large')
    return await collaboration.complete(db, job_id, body.lease_token, body.proposal)


@router.post('/staff/{job_id}/fail')
async def fail_staff(job_id: UUID, body: Failure, db=Depends(worker_db)):
    from app.services import customer_pilot_collaboration as collaboration
    return await collaboration.fail(db, job_id, body.lease_token, body.error_code)


@router.post("/jobs/{job_id}/complete")
async def complete(job_id: UUID, body: Completion, db=Depends(worker_db)):
    if len(json.dumps(body.proposal)) > 24000:
        raise HTTPException(413, "Proposal too large")
    return await pilot.complete(db, job_id, body.lease_token, body.proposal, body.model, body.latency_ms, safe_metrics(body.metrics))


@router.post("/jobs/{job_id}/fail")
async def fail(job_id: UUID, body: Failure, db=Depends(worker_db)):
    return await pilot.fail_run(db, job_id, body.lease_token, body.error_code, safe_metrics(body.metrics))


class QuotaWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    used_percent: float = Field(ge=0, le=100)
    window_minutes: int = Field(ge=1, le=1000000)
    resets_at: int = Field(ge=0)


class Quota(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_type: str = Field(default="unknown", max_length=32, pattern=r"^[a-z0-9_-]+$")
    primary: QuotaWindow | None = None
    secondary: QuotaWindow | None = None


class RuntimeHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["ready", "usage_limit", "authentication", "bridge_unavailable"]
    cooldown_until: int | None = Field(default=None, ge=0)
    quota: Quota | None = None


@router.post("/runtime-health")
async def runtime_health(body: RuntimeHealth, db=Depends(worker_db)):
    from sqlalchemy import select
    from app.models import SystemSettings
    from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task
    from uuid import uuid4
    settings = await db.scalar(select(SystemSettings).where(SystemSettings.id == 1).with_for_update())
    cfg = dict(settings.customer_pilot or {})
    health = body.model_dump(exclude_none=True)
    health["updated_at"] = pilot.now().isoformat()
    if not body.quota and (cfg.get("runtime_health") or {}).get("quota"):
        health["quota"] = cfg["runtime_health"]["quota"]
    cfg["runtime_health"] = health
    settings.customer_pilot = cfg
    if body.quota:
        from app.services.customer_pilot_usage import record_quota
        await record_quota(db, body.quota.model_dump(exclude_none=True))
    await db.commit()
    from app.services.customer_pilot_fallback import quota_fallback, activate
    if quota_fallback(cfg):
        # Switch only AI-owned sales conversations. The helper preserves staff,
        # commercial state and uncertain sends and replays a genuine unanswered
        # inbound at most once through the old flow's durable deduplication.
        ids = (await db.scalars(select(Session.id).where(Session.owner == "pilot",
            Session.status == "active").order_by(Session.updated_at).limit(500))).all()
        legacy_ids = []
        for sid in ids:
            await db.commit()
            conv, session = await pilot.lock_session(db, sid)
            if session.owner != "pilot" or session.status != "active":
                continue
            legacy_id = await activate(db, cfg, conv, session)
            if legacy_id:
                legacy_ids.append(legacy_id)
        await db.commit()
        from app.services.qualification_live import enqueue_session
        for legacy_id in legacy_ids:
            await enqueue_session(legacy_id)
    elif pilot.runtime_blocked(cfg):
        # Account limits are operational failures, not a reason to silently leave
        # queued customer messages unanswered. Retire queued work into staff tasks.
        # A short sign-in cooldown is waited out: customer turns stay queued until they are 15 minutes old.
        waiting = pilot.short_auth_wait(cfg)
        rows = (await db.execute(select(Run.session_id, Run.id).where(Run.status == "queued")
            .order_by(Run.created_at).limit(100))).all()
        for sid, rid in rows:
            await db.commit()
            conv, session = await pilot.lock_session(db, sid)
            run = await db.get(Run, rid, populate_existing=True)
            if run.status != "queued" or not await pilot.scoped(db, cfg, conv):
                continue
            if (waiting and not (run.proposal or {}).get('_followup_v2')
                    and run.created_at > pilot.now() - pilot.AUTH_WAIT_LIMIT):
                continue
            if (run.proposal or {}).get('_followup_v2'):
                from app.services.customer_pilot_followups import finish_without_send
                await finish_without_send(db, run, 'runtime_unavailable')
                continue
            await pilot.cancel_pending(db, session, "runtime_unavailable")
            session.status, session.owner, conv.needs_attention = "paused", "human", True
            from app.services.customer_pilot_tasks import record_task
            await record_task(db, session, run, kind="other", title="Customer needs a staff reply",
                summary="Assistant capacity/authentication is unavailable. Please answer the queued customer message.")
        await db.commit()
    return {"status": "recorded"}


class DesignVisualReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    severity: str = Field(pattern='^(none|review|reject)$')
    issues: list[Annotated[str, Field(max_length=300)]] = Field(max_length=5)
    # A person in the source appears with a materially different face. Absent from older workers.
    face_changed: bool | None = None


def small_report(value):
    """A render report is a few plain numbers and labels from the studio, never free text or nesting."""
    if value is None:
        return value
    if (len(value) > 20 or any(not isinstance(k, str) or not 0 < len(k) <= 40 for k in value)
        or any(not (v is None or isinstance(v, (bool, int)) or (isinstance(v, float) and math.isfinite(v))
                    or (isinstance(v, str) and len(v) <= 80)) for v in value.values())
        or len(json.dumps(value)) > 2000):
        raise ValueError('render_report must be at most 20 small plain values')
    return value


class DesignCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=32, max_length=64)
    image_base64: str = Field(min_length=1, max_length=6_700_000)
    visual_review: DesignVisualReview | None = None
    render_report: dict | None = None

    @field_validator('render_report')
    @classmethod
    def bounded_report(cls, value):
        return small_report(value)

    def review(self):
        # Fields a worker did not send stay absent, so stored reviews are unchanged for older workers.
        return self.visual_review.model_dump(exclude_none=True) if self.visual_review else None


@router.post("/designs/claim")
async def claim_design(db=Depends(worker_db)):
    from app.services import customer_pilot_designs as designs, customer_pilot_staff_designs as staff_designs
    from app.services.customer_pilot_usage import issue_attempt
    job = await designs.claim(db)
    if job:
        return {"job": await issue_attempt(db, job, kind="design")}
    return {"job": await issue_attempt(db, await staff_designs.claim(db), kind="staff_design")}


@router.post('/staff-designs/{job_id}/complete')
async def complete_staff_design(job_id: UUID, body: DesignCompletion, db=Depends(worker_db)):
    from app.services import customer_pilot_staff_designs as designs
    return await designs.complete(db, job_id, body.lease_token, body.image_base64,
        visual_review=body.review(), render_report=body.render_report)


@router.post('/staff-designs/{job_id}/fail')
async def fail_staff_design(job_id: UUID, body: Failure, db=Depends(worker_db)):
    from app.services import customer_pilot_staff_designs as designs
    return await designs.fail(db, job_id, body.lease_token, body.error_code)


@router.post("/designs/{job_id}/complete")
async def complete_design(job_id: UUID, body: DesignCompletion, db=Depends(worker_db)):
    from app.services import customer_pilot_designs as designs
    return await designs.complete(db, job_id, body.lease_token, body.image_base64,
        visual_review=body.review(), render_report=body.render_report)


@router.post("/designs/{job_id}/fail")
async def fail_design(job_id: UUID, body: Failure, db=Depends(worker_db)):
    from app.services import customer_pilot_designs as designs
    return await designs.fail(db, job_id, body.lease_token, body.error_code)


class AttemptIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_token: str = Field(min_length=64, max_length=64)


@router.post("/attempts/{attempt_id}/status")
async def attempt_status(attempt_id: UUID, body: AttemptIdentity, db=Depends(worker_db)):
    from app.services.customer_pilot_usage import attempt_active
    return await attempt_active(db, attempt_id, body.attempt_token)


class AttemptUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_token: str = Field(min_length=64, max_length=64)
    outcome: Literal["completed", "failed"]
    metrics: dict = Field(default_factory=dict)


@router.post("/attempts/{attempt_id}/usage")
async def record_usage(attempt_id: UUID, body: AttemptUsage, db=Depends(worker_db)):
    from app.services.customer_pilot_usage import record_attempt
    if len(json.dumps(body.metrics)) > 8000:
        raise HTTPException(413, "Metrics too large")
    return await record_attempt(db, attempt_id, body.attempt_token, body.outcome, body.metrics)
