"""The ops brain's model provider: Claude Code on the founder's subscription, through a job queue.

Founder ruling (23 Nov): no Anthropic API key. The backend runs in Docker without the Claude Code CLI, so it writes an
``ops_brain_jobs`` row and the host worker (``ops/brain-runner/runner.py``) claims it over ``/internal/ops/brain``,
runs ``claude -p`` (all tools off, strict JSON schema, fixed system prompt) and posts the result back.

Two ways to use a result, neither blocks the Telegram webhook:
- **continuation** (what the agent uses): ``submit(..., continuation={"type": "intent", ...})`` returns at once; when the
  worker completes the job, ``complete_job`` runs the registered continuation (``register_continuation``) in the API
  request of the worker, which writes proposals and outbox rows. No arq job sits waiting.
- **run** (for workers/ticks that can wait): ``await provider.run(db, kind, input, model=...)`` submits and polls with
  its own short sessions until done or timeout. Never call it from a webhook handler.

Gates (``BrainUnavailable``): brain.enabled off; the worker paused (usage limit / daily cap / auth) or not seen for
3 minutes; today's call count or recorded cost over ``brain.daily_call_cap`` / ``brain.daily_cost_cap_usd``.

``FakeProvider`` is the test double (no DB, no worker). Tests set it with ``set_provider``.
"""
from __future__ import annotations

import asyncio
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Mapping, Optional, Protocol
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops_brain import OpsBrainJob
from app.services.ops import config
from app.services.ops.brain import prompts

logger = structlog.get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")
KINDS = tuple(prompts.KIND_SCHEMA)
LEASE_S = 240                  # a running job older than this is failed by the next claim (worker died); no replay
RUNNER_STALE_S = 180           # no heartbeat for this long = worker offline: do not queue
DEFAULT_TTL_S = {"intent": 120, "answer": 120, "digest": 900, "rule_extract": 1800}
RUNNER_KEY = "brain_runner"    # ops_config row the worker heartbeat writes
BRAIN_EXTRA_DEFAULTS = {"daily_call_cap": 300, "rule_extract": False, "answer_llm": True}

# CLI --model values the worker accepts. Config may hold either an alias or a full model id.
_ALIASES = ("haiku", "sonnet", "opus")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def cli_model(name: Optional[str], default: str = "haiku") -> str:
    """Config value -> claude --model value. 'claude-haiku-5-5' / 'haiku' -> 'haiku' (aliases follow the CLI's
    current model of that family); anything unrecognised falls back to `default`."""
    n = (name or "").strip().lower()
    for a in _ALIASES:
        if n == a or (n.startswith("claude-") and a in n):
            return a
    return default


class BrainUnavailable(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason       # disabled | runner_offline | runner_paused | daily_cap | cost_cap


@dataclass(frozen=True)
class JobResult:
    id: UUID
    status: str                    # queued running done failed expired timeout
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    usage: Optional[dict[str, Any]] = None

    @property
    def ok(self) -> bool:
        return self.status == "done" and isinstance(self.result, dict)


async def brain_settings(db: AsyncSession) -> dict[str, Any]:
    """ops_config.brain merged with the brain-only extras (daily_call_cap, rule_extract, answer_llm)."""
    v = dict(BRAIN_EXTRA_DEFAULTS)
    v.update(await config.get(db, "brain"))
    return v


def ist_day_start(now: Optional[datetime] = None) -> datetime:
    n = (now or utcnow()).astimezone(IST)
    return n.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


async def usage_today(db: AsyncSession, now: Optional[datetime] = None) -> dict[str, Any]:
    since = ist_day_start(now)
    rows = (await db.execute(select(OpsBrainJob.status, func.count(), func.coalesce(func.sum(
        func.coalesce((OpsBrainJob.usage["cost_usd"]).as_float(), 0.0)), 0.0))
        .where(OpsBrainJob.created_at >= since).group_by(OpsBrainJob.status))).all()
    by = {s: int(n) for s, n, _ in rows}
    return {"since": since.isoformat(), "by_status": by, "calls": sum(by.values()),
            "cost_usd": round(float(sum(c for _, _, c in rows)), 4)}


async def runner_status(db: AsyncSession, now: Optional[datetime] = None) -> dict[str, Any]:
    """Last heartbeat of the host worker, plus derived 'online'/'paused'."""
    now = now or utcnow()
    v = dict(await config.get(db, RUNNER_KEY, fresh=True))
    seen = v.get("seen_at")
    try:
        seen_dt = datetime.fromisoformat(seen) if seen else None
    except ValueError:
        seen_dt = None
    v["online"] = bool(seen_dt and (now - seen_dt).total_seconds() < RUNNER_STALE_S)
    cool = v.get("cooldown_until")
    v["paused"] = bool(v.get("state") not in (None, "ready") and cool and float(cool) > now.timestamp())
    return v


async def check_gate(db: AsyncSession, kind: str, *, now: Optional[datetime] = None) -> None:
    """Raise BrainUnavailable when a job of `kind` should not be queued right now."""
    s = await brain_settings(db)
    if not s.get("enabled"):
        raise BrainUnavailable("disabled")
    r = await runner_status(db, now)
    if not r["online"]:
        raise BrainUnavailable("runner_offline")
    if r["paused"]:
        raise BrainUnavailable("runner_paused")
    u = await usage_today(db, now)
    if u["calls"] >= int(s.get("daily_call_cap") or 0):
        raise BrainUnavailable("daily_cap")
    if u["cost_usd"] >= float(s.get("daily_cost_cap_usd") or 0):
        raise BrainUnavailable("cost_cap")


# ---------------------------------------------------------------- continuations
Continuation = Callable[[AsyncSession, OpsBrainJob], Awaitable[None]]
_CONTINUATIONS: dict[str, Continuation] = {}


def register_continuation(name: str, fn: Continuation) -> Continuation:
    """fn(db, job) runs after the validated result is committed (in the worker's API request). It may commit; on an
    exception its uncommitted writes roll back and the job records continuation_failed. It writes proposals / memory /
    outbox rows; Telegram is reached only through the outbox."""
    _CONTINUATIONS[name] = fn
    return fn


def clear_continuations() -> None:
    _CONTINUATIONS.clear()


# ---------------------------------------------------------------- provider interface
class Provider(Protocol):
    async def submit(self, db: AsyncSession, kind: str, input: Mapping[str, Any], *, model: str,
                     continuation: Optional[Mapping[str, Any]] = None, ttl_s: Optional[int] = None,
                     commit: bool = True) -> UUID: ...

    async def get(self, db: AsyncSession, job_id: UUID) -> Optional[JobResult]: ...

    async def run(self, db: AsyncSession, kind: str, input: Mapping[str, Any], *, model: str,
                  timeout_s: float = 90.0) -> JobResult: ...


class ClaudeCodeJobsProvider:
    """Queue-backed provider (the real one). `session_factory` gives the polling sessions for run()."""

    def __init__(self, session_factory: Optional[Callable[[], Any]] = None, poll_s: float = 0.5) -> None:
        self._sessions = session_factory
        self.poll_s = poll_s

    async def submit(self, db: AsyncSession, kind: str, input: Mapping[str, Any], *, model: str,
                     continuation: Optional[Mapping[str, Any]] = None, ttl_s: Optional[int] = None,
                     commit: bool = True, now: Optional[datetime] = None, gate: bool = True) -> UUID:
        if kind not in prompts.KIND_SCHEMA:
            raise ValueError(f"unknown brain job kind {kind!r}")
        now = now or utcnow()
        if gate:
            await check_gate(db, kind, now=now)
        job = OpsBrainJob(id=uuid4(), kind=kind, input={"v": prompts.PROMPT_VERSION, **dict(input)},
                          schema_name=prompts.KIND_SCHEMA[kind], status="queued", model=cli_model(model),
                          continuation=dict(continuation or {}), attempts=0, created_at=now,
                          expires_at=now + timedelta(seconds=ttl_s or DEFAULT_TTL_S[kind]))
        db.add(job)
        await db.flush()
        if commit:
            await db.commit()
        return job.id

    async def get(self, db: AsyncSession, job_id: UUID) -> Optional[JobResult]:
        job = await db.get(OpsBrainJob, job_id, populate_existing=True)
        if job is None:
            return None
        return JobResult(job.id, job.status, job.result, job.error, job.usage)

    async def run(self, db: AsyncSession, kind: str, input: Mapping[str, Any], *, model: str,
                  timeout_s: float = 90.0) -> JobResult:
        job_id = await self.submit(db, kind, input, model=model, ttl_s=int(timeout_s) + 5)
        sessions = self._sessions or _default_sessions()
        deadline = asyncio.get_running_loop().time() + timeout_s
        while True:
            async with sessions() as s:
                res = await self.get(s, job_id)
            if res is not None and res.status in ("done", "failed", "expired"):
                return res
            if asyncio.get_running_loop().time() >= deadline:
                async with sessions() as s:
                    await s.execute(update(OpsBrainJob).where(OpsBrainJob.id == job_id, OpsBrainJob.status == "queued")
                                    .values(status="expired", finished_at=utcnow(), error="timeout"))
                    await s.commit()
                return JobResult(job_id, "timeout", None, "timeout")
            await asyncio.sleep(self.poll_s)


def _default_sessions() -> Callable[[], Any]:
    from app.core.database import async_session_maker
    return async_session_maker


@dataclass
class FakeProvider:
    """Test double: records submissions; run() returns scripted results. No DB rows, no worker, no model.

        fake = FakeProvider(results={"intent": {"kind": "made", ...}})
        set_provider(fake)
    """
    results: dict[str, Any] = field(default_factory=dict)      # kind -> dict | Exception | callable(input) -> dict
    unavailable: Optional[str] = None                          # raise BrainUnavailable(reason) on submit
    submissions: list[dict[str, Any]] = field(default_factory=list)

    async def submit(self, db: AsyncSession, kind: str, input: Mapping[str, Any], *, model: str,
                     continuation: Optional[Mapping[str, Any]] = None, ttl_s: Optional[int] = None,
                     commit: bool = True, **_: Any) -> UUID:
        if self.unavailable:
            raise BrainUnavailable(self.unavailable)
        jid = uuid4()
        self.submissions.append({"id": jid, "kind": kind, "input": dict(input), "model": cli_model(model),
                                 "continuation": dict(continuation or {})})
        return jid

    async def get(self, db: AsyncSession, job_id: UUID) -> Optional[JobResult]:
        for s in self.submissions:
            if s["id"] == job_id:
                return self._result(s["kind"], s["input"], job_id)
        return None

    async def run(self, db: AsyncSession, kind: str, input: Mapping[str, Any], *, model: str,
                  timeout_s: float = 90.0) -> JobResult:
        jid = await self.submit(db, kind, input, model=model)
        return self._result(kind, dict(input), jid)

    def _result(self, kind: str, input: dict[str, Any], jid: UUID) -> JobResult:
        r = self.results.get(kind)
        if r is None:
            return JobResult(jid, "queued")
        if isinstance(r, BaseException):
            return JobResult(jid, "failed", None, type(r).__name__)
        value = r(input) if callable(r) else r
        errs = prompts.schema_errors(value, prompts.schema_for(kind))
        if errs:
            return JobResult(jid, "failed", None, "invalid_output: " + "; ".join(errs[:3]))
        return JobResult(jid, "done", value, None, {"cost_usd": 0.0})


_provider: Optional[Provider] = None


def get_provider() -> Provider:
    global _provider
    if _provider is None:
        _provider = ClaudeCodeJobsProvider()
    return _provider


def set_provider(p: Optional[Provider]) -> None:
    """Tests: set_provider(FakeProvider(...)); set_provider(None) restores the default."""
    global _provider
    _provider = p


# ---------------------------------------------------------------- the worker side of the queue (api/ops_internal.py)
def job_payload(job: OpsBrainJob) -> dict[str, Any]:
    """What the host worker gets: everything it needs to run one `claude -p`, and nothing about where it goes."""
    import json
    timeout_s, budget = prompts.LIMITS[job.kind]
    return {"id": str(job.id), "kind": job.kind, "model": job.model, "schema_name": job.schema_name,
            "schema": prompts.SCHEMAS[job.schema_name], "system_prompt": prompts.SYSTEM_PROMPTS[job.kind],
            "prompt": json.dumps(job.input, ensure_ascii=False, default=str), "timeout_s": timeout_s,
            "budget_usd": budget, "lease_token": job.lease_token}


async def sweep(db: AsyncSession, now: Optional[datetime] = None) -> dict[str, int]:
    """Expire queued jobs past their deadline; fail running jobs whose lease ran out (no replay). No commit."""
    now = now or utcnow()
    expired = (await db.execute(update(OpsBrainJob).where(OpsBrainJob.status == "queued", OpsBrainJob.expires_at < now)
                                .values(status="expired", finished_at=now, error="not claimed in time"))).rowcount
    reaped = (await db.execute(update(OpsBrainJob).where(OpsBrainJob.status == "running",
                                                         OpsBrainJob.started_at < now - timedelta(seconds=LEASE_S))
                               .values(status="failed", finished_at=now, error="lease_expired"))).rowcount
    return {"expired": int(expired or 0), "reaped": int(reaped or 0)}


async def claim_next(db: AsyncSession, *, kinds: Optional[list[str]] = None,
                     now: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """Lease the oldest queued job (SKIP LOCKED) or None. Commits."""
    now = now or utcnow()
    await sweep(db, now)
    if not (await brain_settings(db)).get("enabled"):
        await db.commit()
        return None
    q = select(OpsBrainJob).where(OpsBrainJob.status == "queued")
    if kinds:
        q = q.where(OpsBrainJob.kind.in_([k for k in kinds if k in KINDS]))
    job = await db.scalar(q.order_by(OpsBrainJob.created_at).limit(1).with_for_update(skip_locked=True))
    if job is None:
        await db.commit()
        return None
    job.status, job.started_at = "running", now
    job.lease_token = secrets.token_hex(24)
    job.attempts = (job.attempts or 0) + 1
    payload = job_payload(job)
    await db.commit()
    return payload


class LeaseError(Exception):
    pass


async def _leased(db: AsyncSession, job_id: UUID, lease_token: str) -> OpsBrainJob:
    job = await db.scalar(select(OpsBrainJob).where(OpsBrainJob.id == job_id).with_for_update()
                          .execution_options(populate_existing=True))
    if job is None or job.status != "running" or not job.lease_token or \
            not hmac.compare_digest(job.lease_token, lease_token or ""):
        await db.rollback()
        raise LeaseError("unknown job or lease")
    return job


def _clean_usage(usage: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    """Numbers only (cost, duration, token counts per model): never model text."""
    out: dict[str, Any] = {}
    for k, v in dict(usage or {}).items():
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)) and k in ("cost_usd", "duration_ms", "duration_api_ms", "num_turns"):
            out[k] = v
        elif k == "model_usage" and isinstance(v, Mapping):
            out[k] = {str(m)[:48]: {kk: vv for kk, vv in (u or {}).items() if isinstance(vv, (int, float))}
                      for m, u in list(v.items())[:4] if isinstance(u, Mapping)}
    return out


async def complete_job(db: AsyncSession, job_id: UUID, lease_token: str, result: Any, *,
                       usage: Optional[Mapping[str, Any]] = None, now: Optional[datetime] = None) -> dict[str, Any]:
    """Validate and store a result (committed), then run its continuation (a continuation failure is recorded on the
    job but never undoes the result). Raises LeaseError for a wrong/finished lease."""
    now = now or utcnow()
    job = await _leased(db, job_id, lease_token)
    job.usage, job.finished_at = _clean_usage(usage), now
    errs = prompts.schema_errors(result, prompts.SCHEMAS[job.schema_name])
    if errs:
        job.status, job.error = "failed", ("invalid_output: " + "; ".join(errs[:4]))[:500]
        await db.commit()
        return {"ok": False, "status": "failed", "errors": errs[:4]}
    job.status, job.result, job.error = "done", result, None
    cont = (job.continuation or {}).get("type")
    await db.commit()                                   # the result is kept whatever the continuation does
    fn = _CONTINUATIONS.get(cont) if cont else None
    if cont and fn is None:
        _load_continuations()
        fn = _CONTINUATIONS.get(cont)
    if fn is not None:
        try:
            await fn(db, job)
            await db.commit()
        except Exception as e:  # the follow-up is lost (logged on the job), never retried in a loop
            await db.rollback()
            logger.warning("ops brain continuation failed", job_id=str(job_id), error=type(e).__name__)
            await db.execute(update(OpsBrainJob).where(OpsBrainJob.id == job_id)
                             .values(error=f"continuation_failed: {type(e).__name__}"[:500]))
            await db.commit()
    return {"ok": True, "status": "done"}


def _load_continuations() -> None:
    try:
        from app.services.ops import engine
        engine.load_plugins()
    except Exception as e:  # pragma: no cover - plugin import problems are logged, the result is still stored
        logger.warning("ops brain: plugin load failed", error=type(e).__name__)


async def fail_job(db: AsyncSession, job_id: UUID, lease_token: str, error_code: str, *,
                   usage: Optional[Mapping[str, Any]] = None, now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or utcnow()
    job = await _leased(db, job_id, lease_token)
    job.status, job.error, job.finished_at, job.usage = "failed", (error_code or "failed")[:200], now, _clean_usage(usage)
    await db.commit()
    return {"ok": True, "status": "failed"}


RUNNER_STATES = ("ready", "usage_limit", "daily_cap", "authentication", "bridge_unavailable", "stopped")


async def heartbeat(db: AsyncSession, body: Mapping[str, Any], *, now: Optional[datetime] = None) -> dict[str, Any]:
    """Store the worker's state (numbers and enums only) in ops_config[brain_runner]. Commits."""
    now = now or utcnow()
    state = body.get("state") if body.get("state") in RUNNER_STATES else "ready"
    value = {"state": state, "seen_at": now.isoformat(),
             "cooldown_until": float(body["cooldown_until"]) if isinstance(body.get("cooldown_until"), (int, float)) else None,
             "calls_today": int(body.get("calls_today") or 0), "running": int(body.get("running") or 0),
             "version": str(body.get("version") or "")[:32], "concurrency": int(body.get("concurrency") or 0)}
    await config.set(db, RUNNER_KEY, value, updated_by="brain-runner")
    s = await brain_settings(db)
    return {"ok": True, "enabled": bool(s.get("enabled"))}


async def status(db: AsyncSession, now: Optional[datetime] = None) -> dict[str, Any]:
    """Founder/orchestrator view: brain flags, worker heartbeat, today's usage, queue depth."""
    s = await brain_settings(db)
    depth = int(await db.scalar(select(func.count()).select_from(OpsBrainJob).where(OpsBrainJob.status == "queued")) or 0)
    return {"enabled": bool(s.get("enabled")), "intent_model": cli_model(s.get("intent_model"), "haiku"),
            "answer_model": cli_model(s.get("answer_model"), "sonnet"), "daily_call_cap": s.get("daily_call_cap"),
            "daily_cost_cap_usd": s.get("daily_cost_cap_usd"), "runner": await runner_status(db, now),
            "today": await usage_today(db, now), "queued": depth}
