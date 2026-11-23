"""Proposals: "Mira proposes, people confirm" (ARCHITECTURE.md §1.3).

Lifecycle: pending → confirmed → executed | failed;  pending → rejected;  pending → expired.
Only a human tap by an allowed role (or founder) confirms. Executors are registered per kind; the built-in kind
"transition" runs engine.apply with the decider as actor (so roles are checked twice, by design).

    act = await actions.create(db, "transition", order_id=o.id, params={"transition": "made"}, proposed_by="mira",
                               allowed_roles=["production"])
    # button callback_data: callbacks.encode_action(act.id, "yes")
    outcome = await actions.decide(db, act.id, staff_row, "yes")
"""
from __future__ import annotations

import base64
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Iterable, Mapping, Optional
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsAction, OpsStaff
from app.services.ops.stages import FOUNDER

DEFAULT_TTL = timedelta(hours=24)
CHOICES = ("yes", "no", "alt")
OPEN, FINAL = ("pending",), ("rejected", "expired", "executed", "failed")


def new_action_id() -> str:
    """8 chars of RFC 4648 base32, lower-case (40 random bits): fits callback_data `a1:<id>:<choice>`."""
    return base64.b32encode(secrets.token_bytes(5)).decode("ascii").lower()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Decision:
    ok: bool
    code: str            # executed, confirmed, rejected, alt, expired, forbidden, not_pending, not_found, failed
    message: str
    action: Optional[OpsAction] = None
    result: Optional[dict[str, Any]] = None


Executor = Callable[[AsyncSession, OpsAction, OpsStaff], Awaitable[dict[str, Any]]]
_EXECUTORS: dict[str, Executor] = {}


def register_executor(kind: str, fn: Executor) -> Executor:
    """fn(db, action, decider) -> result dict; raise to mark the action failed. Must not commit."""
    _EXECUTORS[kind] = fn
    return fn


async def _exec_transition(db: AsyncSession, action: OpsAction, decider: OpsStaff) -> dict[str, Any]:
    from app.services.ops import engine
    p = dict(action.params or {})
    if action.order_id is None or not p.get("transition"):
        raise ValueError("transition action needs order_id and params.transition")
    res = await engine.apply(db, action.order_id, p["transition"], engine.Actor.of(decider), params=p.get("params"),
                             source=p.get("source", "telegram"), expected_version=p.get("expected_version"),
                             note=p.get("note"), commit=False)
    if not res.ok:
        raise ActionRefused(res.message, res.code)
    return {"transition": res.transition, "to_stage": res.to_stage, "version": res.version, "event_id": res.event_id,
            "message": res.message}


class ActionRefused(Exception):
    def __init__(self, message: str, code: str = "refused"):
        super().__init__(message)
        self.code = code


register_executor("transition", _exec_transition)


async def create(db: AsyncSession, kind: str, *, order_id: Optional[UUID] = None,
                 params: Optional[Mapping[str, Any]] = None, proposed_by: str = "mira",
                 allowed_roles: Iterable[str] = (FOUNDER,), ttl: timedelta = DEFAULT_TTL, commit: bool = True,
                 now: Optional[datetime] = None) -> OpsAction:
    """Create a pending proposal. Retries the id on the (astronomically rare) collision."""
    now = now or utcnow()
    for _ in range(5):
        aid = new_action_id()
        if await db.get(OpsAction, aid) is None:
            break
    act = OpsAction(id=aid, kind=kind, order_id=order_id, params=dict(params or {}), proposed_by=proposed_by,
                    allowed_roles=sorted(set(allowed_roles)), status="pending", expires_at=now + ttl, created_at=now)
    db.add(act)
    await db.flush()
    if commit:
        await db.commit()
    return act


def may_decide(staff: Optional[OpsStaff], action: OpsAction) -> bool:
    if staff is None or not staff.active:
        return False
    held = set(staff.roles or ())
    return FOUNDER in held or bool(held & set(action.allowed_roles or ()))


async def _release(db: AsyncSession, commit: bool, decision: Decision) -> Decision:
    """Nothing changed: end the transaction to release the row lock (commit keeps the caller's objects loaded)."""
    if commit:
        await db.commit()
    return decision


async def decide(db: AsyncSession, action_id: str, staff: OpsStaff, choice: str, *, execute: bool = True,
                 commit: bool = True, now: Optional[datetime] = None) -> Decision:
    """Record a human decision. 'yes' confirms and (if an executor exists and execute=True) executes in the same
    transaction; 'no' rejects; 'alt' leaves it pending and returns code 'alt' for the caller to offer alternatives."""
    now = now or utcnow()
    act = await db.scalar(select(OpsAction).where(OpsAction.id == action_id).with_for_update()
                          .execution_options(populate_existing=True))
    if act is None:
        return await _release(db, commit, Decision(False, "not_found", "This request no longer exists"))
    if act.status != "pending":
        return await _release(db, commit, Decision(False, "not_pending", f"Already {act.status}", act))
    if act.expires_at is not None and act.expires_at <= now:
        act.status = "expired"
        await (db.commit() if commit else db.flush())
        return Decision(False, "expired", "This request expired", act)
    if not may_decide(staff, act):
        roles = [r for r in act.allowed_roles if r != FOUNDER] or [FOUNDER]
        return await _release(db, commit, Decision(False, "forbidden",
                                                   "Only " + " or ".join(r.title() for r in roles) + " can decide this", act))
    if choice == "alt":
        return await _release(db, commit, Decision(True, "alt", "Choose another option", act))
    act.decided_by_staff_id, act.decided_at = staff.id, now
    if choice != "yes":
        act.status = "rejected"
        await (db.commit() if commit else db.flush())
        return Decision(True, "rejected", "Rejected ✗", act)
    act.status = "confirmed"
    fn = _EXECUTORS.get(act.kind) if execute else None
    if fn is None:
        await (db.commit() if commit else db.flush())
        return Decision(True, "confirmed", "Confirmed ✓", act)
    try:
        async with db.begin_nested():
            result = await fn(db, act, staff)
        act.status, act.result = "executed", result
        out = Decision(True, "executed", str(result.get("message") or "Done ✓"), act, result)
    except ActionRefused as e:
        act.status, act.result = "failed", {"error": str(e), "code": e.code}
        out = Decision(False, "failed", str(e), act, act.result)
    except Exception as e:  # executor bug: keep the decision, record the failure
        act.status, act.result = "failed", {"error": type(e).__name__}
        out = Decision(False, "failed", "Could not do it; the team has been told", act, act.result)
    await (db.commit() if commit else db.flush())
    return out


async def expire_due(db: AsyncSession, *, now: Optional[datetime] = None, commit: bool = True) -> list[str]:
    """Mark overdue pending proposals expired. Returns their ids (so the caller can edit their messages)."""
    now = now or utcnow()
    ids = list((await db.scalars(update(OpsAction).where(OpsAction.status == "pending", OpsAction.expires_at <= now)
                                 .values(status="expired").returning(OpsAction.id))).all())
    if commit:
        await db.commit()
    return ids


async def pending_for(db: AsyncSession, *, order_id: Optional[UUID] = None, kind: Optional[str] = None) -> list[OpsAction]:
    q = select(OpsAction).where(OpsAction.status == "pending")
    if order_id is not None:
        q = q.where(OpsAction.order_id == order_id)
    if kind is not None:
        q = q.where(OpsAction.kind == kind)
    return list((await db.scalars(q.order_by(OpsAction.created_at))).all())
