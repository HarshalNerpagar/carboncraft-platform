"""Narrow bearer-auth bridge for the isolated founder-pilot worker."""
import hashlib
import hmac
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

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
    return {"job": await pilot.claim(db)}


@router.post("/jobs/{job_id}/complete")
async def complete(job_id: UUID, body: Completion, db=Depends(worker_db)):
    if len(json.dumps(body.proposal)) > 24000:
        raise HTTPException(413, "Proposal too large")
    return await pilot.complete(db, job_id, body.lease_token, body.proposal, body.model, body.latency_ms, safe_metrics(body.metrics))


@router.post("/jobs/{job_id}/fail")
async def fail(job_id: UUID, body: Failure, db=Depends(worker_db)):
    return await pilot.fail_run(db, job_id, body.lease_token, body.error_code, safe_metrics(body.metrics))


class DesignCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lease_token: str = Field(min_length=32, max_length=64)
    image_base64: str = Field(min_length=1, max_length=6_700_000)


@router.post("/designs/claim")
async def claim_design(db=Depends(worker_db)):
    from app.services import customer_pilot_designs as designs
    return {"job": await designs.claim(db)}


@router.post("/designs/{job_id}/complete")
async def complete_design(job_id: UUID, body: DesignCompletion, db=Depends(worker_db)):
    from app.services import customer_pilot_designs as designs
    return await designs.complete(db, job_id, body.lease_token, body.image_base64)


@router.post("/designs/{job_id}/fail")
async def fail_design(job_id: UUID, body: Failure, db=Depends(worker_db)):
    from app.services import customer_pilot_designs as designs
    return await designs.fail(db, job_id, body.lease_token, body.error_code)
