"""Periodic-job registry for the Ops Hub (frozen contract, Stage-2).

The gateway owns the arq cron jobs (`ops_outbox_tick` every second, `ops_minute_tick` every minute). The minute tick
calls ``run_minute(db, now)``; every other module registers its periodic work here from its plugin ``register()``::

    from app.services.ops import scheduler

    def register() -> None:
        scheduler.every_minute("reminders")(_remind)          # runs each minute
        scheduler.daily("morning_plan", at="10:00")(_morning)  # IST wall-clock time, once per day

Each job runs in its own try/except; one failing job never stops the others (the session is rolled back after a
failure). Jobs must be quick (< 10 s), idempotent, and commit what they write; use ops_outbox dedupe keys for sends.
Every job must itself check ``await config.is_enabled(db)`` (or a narrower flag) before doing anything.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Awaitable, Callable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))

JobFn = Callable[[AsyncSession, datetime], Awaitable[None]]


@dataclass
class Job:
    name: str
    fn: JobFn
    at: Optional[time] = None          # None = every minute; otherwise daily at this IST time


JOBS: dict[str, Job] = {}


def every_minute(name: str) -> Callable[[JobFn], JobFn]:
    def deco(fn: JobFn) -> JobFn:
        JOBS[name] = Job(name, fn)
        return fn
    return deco


def daily(name: str, *, at: str) -> Callable[[JobFn], JobFn]:
    hh, mm = (int(x) for x in at.split(":"))

    def deco(fn: JobFn) -> JobFn:
        JOBS[name] = Job(name, fn, time(hh, mm))
        return fn
    return deco


def due(job: Job, now: datetime) -> bool:
    if job.at is None:
        return True
    local = now.astimezone(IST)
    return local.hour == job.at.hour and local.minute == job.at.minute


async def run_minute(db: AsyncSession, now: Optional[datetime] = None) -> dict[str, str]:
    """Run every due job. Returns {name: 'ok' | 'error: <Type>'} for logging and tests."""
    from app.services.ops import engine
    engine.load_plugins()
    now = now or datetime.now(timezone.utc)
    out: dict[str, str] = {}
    for job in list(JOBS.values()):
        if not due(job, now):
            continue
        try:
            await job.fn(db, now)
            out[job.name] = "ok"
        except Exception as e:  # noqa: BLE001 - isolate jobs
            log.exception("ops job %s failed", job.name)
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
            out[job.name] = f"error: {type(e).__name__}"
    return out


def clear() -> None:
    """Tests only."""
    JOBS.clear()
