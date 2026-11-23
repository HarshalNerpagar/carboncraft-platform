"""Narrow bearer-auth bridge for the host ops-brain worker (ops/brain-runner/runner.py).

Mirrors /internal/customer-pilot: one dedicated bearer token, compared by SHA-256 hash in constant time. The hash
comes from env OPS_BRAIN_WORKER_TOKEN_SHA256, or (no container change needed) ops_config.brain.worker_token_sha256.
No hash configured = every call is 401 (dark by default).

The worker can only: lease a job (long-poll), post its result or failure, send a heartbeat, read the status.
It never learns where a result goes; the backend validates every result before using it.
"""
import asyncio
import hashlib
import hmac
import os
from typing import Annotated, Any, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.database import get_db
from app.services.ops import config as ops_config
from app.services.ops.brain import provider

router = APIRouter(prefix="/internal/ops/brain", tags=["Ops brain worker"])

CLAIM_MAX_WAIT_S = 25.0
CLAIM_POLL_S = 1.0


async def _expected_hash(db) -> str:
    env = (os.environ.get("OPS_BRAIN_WORKER_TOKEN_SHA256") or "").strip().lower()
    if env:
        return env
    cfg = await ops_config.get(db, "brain")
    return str(cfg.get("worker_token_sha256") or "").strip().lower()


async def worker_db(db=Depends(get_db), authorization: Annotated[str | None, Header()] = None):
    expected = await _expected_hash(db)
    token = authorization[7:] if authorization and authorization.startswith("Bearer ") and len(authorization) < 200 else ""
    actual = hashlib.sha256(token.encode()).hexdigest()
    if not token or len(expected) != 64 or not hmac.compare_digest(expected, actual):
        raise HTTPException(401, "Invalid ops brain worker credential")
    return db


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kinds: list[Literal["intent", "answer", "digest", "rule_extract"]] = Field(default_factory=list, max_length=4)
    wait_s: float = Field(default=CLAIM_MAX_WAIT_S, ge=0, le=CLAIM_MAX_WAIT_S)


class Usage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    cost_usd: Optional[float] = Field(default=None, ge=0, le=100)
    duration_ms: Optional[int] = Field(default=None, ge=0, le=3_600_000)
    duration_api_ms: Optional[int] = Field(default=None, ge=0, le=3_600_000)
    num_turns: Optional[int] = Field(default=None, ge=0, le=100)
    model_usage: Optional[dict[str, dict[str, float]]] = None


class Completion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=32, max_length=64)
    result: dict[str, Any]
    usage: Optional[Usage] = None


class Failure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=32, max_length=64)
    error_code: Literal["usage_limit", "timeout", "invalid_output", "cli_error", "authentication", "daily_cap",
                        "budget", "stopped"]
    usage: Optional[Usage] = None


class Heartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["ready", "usage_limit", "daily_cap", "authentication", "bridge_unavailable", "stopped"]
    cooldown_until: Optional[float] = Field(default=None, ge=0)
    calls_today: int = Field(default=0, ge=0, le=100_000)
    running: int = Field(default=0, ge=0, le=16)
    concurrency: int = Field(default=1, ge=0, le=16)
    version: str = Field(default="", max_length=32)


@router.post("/claim")
async def claim(body: Claim = Claim(), db=Depends(worker_db)):
    """Long-poll (at most 25 s) for one job. Returns {"job": null} when nothing is queued or the brain is off."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + body.wait_s
    while True:
        job = await provider.claim_next(db, kinds=list(body.kinds) or None)
        if job is not None or loop.time() >= deadline:
            return {"job": job}
        await asyncio.sleep(min(CLAIM_POLL_S, max(0.0, deadline - loop.time())))


@router.post("/jobs/{job_id}/complete")
async def complete(job_id: UUID, body: Completion, db=Depends(worker_db)):
    try:
        return await provider.complete_job(db, job_id, body.lease_token, body.result,
                                           usage=body.usage.model_dump(exclude_none=True) if body.usage else None)
    except provider.LeaseError:
        raise HTTPException(409, "Unknown job or lease")


@router.post("/jobs/{job_id}/fail")
async def fail(job_id: UUID, body: Failure, db=Depends(worker_db)):
    try:
        return await provider.fail_job(db, job_id, body.lease_token, body.error_code,
                                       usage=body.usage.model_dump(exclude_none=True) if body.usage else None)
    except provider.LeaseError:
        raise HTTPException(409, "Unknown job or lease")


@router.post("/heartbeat")
async def heartbeat(body: Heartbeat, db=Depends(worker_db)):
    return await provider.heartbeat(db, body.model_dump())


@router.get("/status")
async def status(db=Depends(worker_db)):
    return await provider.status(db)
