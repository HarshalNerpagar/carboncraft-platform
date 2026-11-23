"""Operational memory (ARCHITECTURE.md §7 "Memory"): notes, customer/staff facts, the playbook. Plugin module.

- Notes on an order: a reply to its card with text, or ``/note <code|phone> <text>``. Stored in ``ops_memory``
  (scope order) and on the order timeline (``engine.record(kind="note")``).
- Playbook rules: proposed (by the founder's ``/rule <text>`` or by Mira's ``rule_extract`` job reading a founder /
  senior message), approved by the founder in a DM (proposal kind ``playbook_rule``), add-only, retired never
  deleted. Rule text passes the lessons service's safety checks (threat scan, money-topic ban, no digits/links)
  because active rules are injected into model prompts.
- ``context_for(order_id)``: what the brain knows about one order (facts, timeline, notes, rules).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsAction, OpsMemory, OpsStaff
from app.services.ops import actions, engine
from app.services.ops.stages import FOUNDER

logger = structlog.get_logger(__name__)

NOTE_MAX, RULE_MAX = 1000, 300
RULE_KIND = "playbook_rule"
RULE_TTL = timedelta(days=7)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- notes and facts
async def add_note(db: AsyncSession, order_id: UUID, text: str, staff: Optional[OpsStaff], *, source: str = "telegram",
                   source_ref: Optional[str] = None, commit: bool = True, now: Optional[datetime] = None) -> OpsMemory:
    """A note on one order: ops_memory row + an order timeline event (one transaction)."""
    now = now or utcnow()
    clean = " ".join((text or "").split())[:NOTE_MAX]
    if not clean:
        raise ValueError("empty note")
    row = OpsMemory(scope_type="order", scope_id=order_id, kind="note", text=clean, status="active",
                    source=source if source in ("telegram", "board", "mira", "founder") else "telegram",
                    source_ref=(source_ref or "")[:128] or None, author_staff_id=staff.id if staff else None,
                    created_at=now)
    db.add(row)
    await db.flush()
    actor = engine.Actor.of(staff) if staff is not None else engine.Actor(kind="mira")
    await engine.record(db, order_id, "note", actor, source="telegram" if source not in engine.SOURCES else source,
                        note=clean, payload={"memory_id": str(row.id)}, commit=commit, now=now)
    return row


async def add_fact(db: AsyncSession, scope_type: str, scope_id: Optional[UUID], text: str, *, kind: str = "fact",
                   source: str = "telegram", staff: Optional[OpsStaff] = None, commit: bool = True) -> OpsMemory:
    """A customer/staff/global fact or preference (no approval: facts are not rules)."""
    if scope_type not in ("order", "customer", "staff", "global") or kind not in ("note", "fact", "preference"):
        raise ValueError("bad scope or kind")
    row = OpsMemory(scope_type=scope_type, scope_id=scope_id, kind=kind, text=" ".join(text.split())[:NOTE_MAX],
                    status="active", source=source, author_staff_id=staff.id if staff else None, created_at=utcnow())
    db.add(row)
    await db.flush()
    if commit:
        await db.commit()
    return row


async def notes_for(db: AsyncSession, order_id: UUID, *, limit: int = 10) -> list[OpsMemory]:
    rows = await db.scalars(select(OpsMemory).where(OpsMemory.scope_type == "order", OpsMemory.scope_id == order_id,
                                                    OpsMemory.status == "active")
                            .order_by(OpsMemory.created_at.desc()).limit(limit))
    return list(rows.all())


async def search(db: AsyncSession, text: str, *, limit: int = 5) -> list[OpsMemory]:
    """Active memory whose text contains any of the query's words (4+ letters). Simple, index-free, bounded."""
    words = [w for w in {w.lower() for w in (text or "").split()} if len(w) >= 4][:6]
    if not words:
        return []
    cond = or_(*[OpsMemory.text.ilike("%" + w.replace("%", "").replace("_", "") + "%") for w in words])
    rows = await db.scalars(select(OpsMemory).where(OpsMemory.status == "active", cond)
                            .order_by(OpsMemory.created_at.desc()).limit(limit))
    return list(rows.all())


# ---------------------------------------------------------------- playbook rules
class RuleRejected(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


REJECT_COPY = {
    "blank": "The rule is empty.",
    "too_long": f"Keep a rule under {RULE_MAX} characters.",
    "digits": "Rules can't carry phone numbers or long numbers.",
    "money": "Money amounts stay in code, not in rules.",
    "link": "Rules can't carry links.",
    "threat": "That text looks like an instruction to the AI; not stored.",
    "money_topic": "Prices, discounts, refunds, COD and payment rules stay with the founder's code, not the playbook.",
    "duplicate": "That rule is already in the playbook.",
}


def validate_rule(text: str) -> str:
    """Clean rule text or RuleRejected(reason). Reuses the lessons service checks (threat scan, money-topic ban,
    digits, amounts, links) because active rules go into model prompts."""
    raw = " ".join((text or "").split())
    if not raw:
        raise RuleRejected("blank")
    if len(raw) > RULE_MAX:
        raise RuleRejected("too_long")
    try:
        from app.services.customer_pilot_lessons import LessonRejected, validate_lesson
    except Exception:  # pragma: no cover - the lessons module ships with the backend
        logger.warning("ops memory: lessons validator unavailable; using local checks")
        return _local_rule_checks(raw)
    try:
        _, clean, _ = validate_lesson("operations playbook rule", raw)
    except LessonRejected as e:
        raise RuleRejected(e.reason)
    return clean


def _local_rule_checks(raw: str) -> str:
    import re
    if re.search(r"\d{4,}", raw):
        raise RuleRejected("digits")
    if re.search(r"https?://|www\.", raw, re.IGNORECASE):
        raise RuleRejected("link")
    if re.search(r"\b(?:ignore|disregard)\b.{0,40}\b(?:instructions|rules|prompt)\b", raw, re.IGNORECASE):
        raise RuleRejected("threat")
    if re.search(r"\b(?:discount|refund|cod|upi|qr|price|payment)\w*\b", raw, re.IGNORECASE):
        raise RuleRejected("money_topic")
    return raw


async def _duplicate_rule(db: AsyncSession, text: str) -> bool:
    norm = " ".join(text.lower().split())
    rows = await db.scalars(select(OpsMemory.text).where(OpsMemory.scope_type == "global", OpsMemory.kind == "rule",
                                                         OpsMemory.status.in_(("proposed", "active"))))
    return any(" ".join((r or "").lower().split()) == norm for r in rows.all())


@dataclass(frozen=True)
class RuleProposal:
    memory: OpsMemory
    action: OpsAction


async def propose_rule(db: AsyncSession, text: str, *, source: str, proposer: Optional[OpsStaff] = None,
                       source_ref: Optional[str] = None, applies_to: str = "ops", commit: bool = True,
                       now: Optional[datetime] = None) -> RuleProposal:
    """Validate, store as 'proposed', create the founder's approval proposal (kind playbook_rule). The caller sends
    the DM card (agent.rule_card) through the outbox. Raises RuleRejected."""
    now = now or utcnow()
    clean = validate_rule(text)
    if await _duplicate_rule(db, clean):
        raise RuleRejected("duplicate")
    row = OpsMemory(scope_type="global", scope_id=None, kind="rule", text=clean, status="proposed",
                    source=source if source in ("telegram", "board", "mira", "founder") else "mira",
                    source_ref=(source_ref or "")[:128] or None, author_staff_id=proposer.id if proposer else None,
                    created_at=now)
    db.add(row)
    await db.flush()
    act = await actions.create(db, RULE_KIND, params={"memory_id": str(row.id), "text": clean, "applies_to": applies_to},
                               proposed_by=(proposer.key if proposer else "mira")[:24], allowed_roles=(FOUNDER,),
                               ttl=RULE_TTL, commit=False, now=now)
    if commit:
        await db.commit()
    return RuleProposal(row, act)


async def _exec_rule(db: AsyncSession, action: OpsAction, decider: OpsStaff) -> dict[str, Any]:
    """Executor for playbook_rule: proposed -> active (founder only, enforced by allowed_roles + may_decide)."""
    mem_id = UUID(str((action.params or {}).get("memory_id")))
    row = await db.get(OpsMemory, mem_id, with_for_update=True)
    if row is None or row.status != "proposed":
        raise actions.ActionRefused("This rule is no longer waiting", "not_pending")
    validate_rule(row.text)          # re-checked on approval (same as lessons)
    row.status, row.approved_by_staff_id = "active", decider.id
    return {"memory_id": str(row.id), "message": "Rule added to the playbook ✓"}


async def reject_rule_memory(db: AsyncSession, action: OpsAction, *, now: Optional[datetime] = None) -> None:
    """After a 'no' on a playbook_rule proposal: the proposed memory row is retired (kept, never deleted)."""
    mem_id = (action.params or {}).get("memory_id")
    if not mem_id:
        return
    row = await db.get(OpsMemory, UUID(str(mem_id)))
    if row is not None and row.status == "proposed":
        row.status, row.retired_at = "retired", now or utcnow()


async def retire_rule(db: AsyncSession, memory_id: UUID, staff: OpsStaff, *, commit: bool = True) -> bool:
    """Founder only (playbook_approve). Returns False if there was nothing active to retire."""
    from app.services.ops import config, staff as staff_mod
    if not staff_mod.can(staff, "playbook_approve", await config.role_overrides(db)):
        return False
    row = await db.get(OpsMemory, memory_id, with_for_update=True)
    if row is None or row.kind != "rule" or row.status != "active":
        return False
    row.status, row.retired_at = "retired", utcnow()
    if commit:
        await db.commit()
    return True


async def active_rules(db: AsyncSession, *, limit: int = 30) -> list[OpsMemory]:
    rows = await db.scalars(select(OpsMemory).where(OpsMemory.scope_type == "global", OpsMemory.kind == "rule",
                                                    OpsMemory.status == "active")
                            .order_by(OpsMemory.created_at).limit(limit))
    return list(rows.all())


# ---------------------------------------------------------------- brain context
async def context_for(db: AsyncSession, order_id: UUID) -> dict[str, Any]:
    """Everything the brain may use about one order: facts (masked phone), recent timeline, notes, active rules."""
    from app.services.ops.brain import tools
    brief = await tools.order_brief(db, order_id, mask=True) or {}
    return {"order": brief, "timeline": await tools.order_timeline(db, order_id, limit=10),
            "notes": [n.text for n in await notes_for(db, order_id, limit=10)],
            "playbook": [r.text for r in await active_rules(db, limit=20)]}


# ---------------------------------------------------------------- plugin
def register() -> None:
    actions.register_executor(RULE_KIND, _exec_rule)
