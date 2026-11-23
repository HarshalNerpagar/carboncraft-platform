"""Read-only facts for the ops brain ("retrieve-then-ask") and the deterministic renderers for team answers.

The Claude Code worker runs with ALL tools off, so a model never fetches anything: the backend gathers the facts here
(find_orders, order_timeline, queue, balances, staff_tasks, playbook, search_memory), puts them in the job input, and
validates the answer against them (``ungrounded_numbers``): an answer with a number that is not in the facts is
dropped. Nothing here writes.

Phones: team replies show the full phone (founder ruling, 23 Nov). Model inputs carry only the last 4 digits.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
from typing import Any, Iterable, Mapping, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsOrderEvent
from app.services.ops import queries, stages
from app.services.ops.brain.parse import fold_digits
from app.services.ops.cards import money


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def mask_phone(phone: Optional[str]) -> Optional[str]:
    d = re.sub(r"\D", "", phone or "")
    return f"…{d[-4:]}" if len(d) >= 4 else None


def pretty_phone(phone: Optional[str]) -> Optional[str]:
    """'+919000012345' -> '+91 90000 12345' (Indian); other numbers as stored."""
    d = re.sub(r"\D", "", phone or "")
    if len(d) == 12 and d.startswith("91"):
        return f"+91 {d[2:7]} {d[7:]}"
    if len(d) == 10:
        return f"+91 {d[:5]} {d[5:]}"
    return phone or None


def _age(since: Optional[datetime], now: datetime) -> str:
    if since is None:
        return ""
    s = int((now - since).total_seconds())
    if s < 3600:
        return f"{max(1, s // 60)}m"
    if s < 86400:
        return f"{s // 3600}h"
    return f"{s // 86400}d"


# ---------------------------------------------------------------- facts
async def order_brief(db: AsyncSession, order_id: UUID, *, mask: bool = False,
                      now: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """One order as plain data: code, stage, age, money, service, customer, AWB, hold reason."""
    now = now or _utcnow()
    got = await queries.facts_for(db, order_id)
    if got is None:
        return None
    order, f, state = got
    stage = state.stage if state is not None else None
    flags = stages.effective_flags(dict(state.flags or {}) if state is not None else {}, f)
    emoji, word = stages.STAGE_LABELS.get(stage or "", ("", (f.status or "").upper().replace("_", " ")))
    return {
        "order_id": str(f.order_id), "code": f.order_number, "stage": stage, "stage_emoji": emoji, "stage_word": word,
        "status": f.status, "live": bool(state.live) if state is not None else False,
        "age": _age(state.stage_since if state is not None else f.created_at, now),
        "currency": f.currency, "amount": str(f.amount), "paid": str(f.total_paid), "balance": str(f.balance),
        "payment_status": f.payment_status, "cod": f.is_cod or bool(flags.get("cod_approved")),
        "cod_amount": str(flags["cod_amount"]) if flags.get("cod_amount") not in (None, "") else None,
        "service": "FULL SERVICE" if flags.get("full_service") else "DIY", "intl": bool(flags.get("intl")),
        "card_type": f.card_type, "design": f.card_design, "quantity": f.card_quantity,
        "customer": f.customer_name, "phone": mask_phone(f.phone) if mask else f.phone,
        "awb": flags.get("awb") or f.tracking_number, "courier": flags.get("awb_courier") or f.courier,
        "hold_reason": state.hold_reason if state is not None else None,
        "details_in": f.card_details_submitted,
    }


async def find(db: AsyncSession, query: str, *, live_only: bool = False, limit: int = 5,
               mask: bool = False) -> list[dict[str, Any]]:
    hits = await queries.find_orders(db, query, live_only=live_only, limit=limit)
    out = []
    for h in hits:
        b = await order_brief(db, h.order_id, mask=mask)
        if b is not None:
            out.append(b)
    return out


async def order_timeline(db: AsyncSession, order_id: UUID, *, limit: int = 8) -> list[dict[str, Any]]:
    rows = await queries.timeline(db, order_id, limit=limit)
    return [{"at": e.created_at.isoformat() if e.created_at else None, "kind": e.kind, "transition": e.transition,
             "to": e.to_stage, "by": e.actor_name or e.actor_kind, "note": (e.note or "")[:200]} for e in rows]


async def queue(db: AsyncSession, stage: str, *, limit: int = 20, mask: bool = True) -> list[dict[str, Any]]:
    now = _utcnow()
    return [{"code": q.order_number, "stage": q.stage, "age": _age(q.stage_since, now), "customer": q.customer_name,
             "phone": mask_phone(q.phone) if mask else q.phone, "hold_reason": q.hold_reason}
            for q in await queries.queue(db, stage, limit=limit)]


async def balances(db: AsyncSession, order_ids: Iterable[UUID]) -> list[dict[str, Any]]:
    out = []
    for oid in order_ids:
        b = await order_brief(db, oid, mask=True)
        if b:
            out.append({k: b[k] for k in ("code", "amount", "paid", "balance", "payment_status", "cod", "cod_amount")})
    return out


async def staff_tasks(db: AsyncSession, staff: Any, *, limit: int = 30) -> list[dict[str, Any]]:
    now = _utcnow()
    return [{"code": q.order_number, "stage": q.stage, "age": _age(q.stage_since, now), "customer": q.customer_name,
             "phone": q.phone, "due_at": q.due_at.isoformat() if q.due_at else None, "hold_reason": q.hold_reason}
            for q in await queries.my_tasks(db, staff, limit=limit)]


async def playbook(db: AsyncSession, *, limit: int = 20) -> list[str]:
    from app.services.ops import memory
    return [r.text for r in await memory.active_rules(db, limit=limit)]


async def search_memory(db: AsyncSession, text: str, *, limit: int = 5) -> list[str]:
    from app.services.ops import memory
    return [m.text for m in await memory.search(db, text, limit=limit)]


async def made_today(db: AsyncSession, *, since: datetime) -> dict[str, int]:
    """Counts of today's key moves (made, shipped, booked) from the event log."""
    rows = (await db.execute(select(OpsOrderEvent.transition, func.count())
                             .where(OpsOrderEvent.kind == "transition", OpsOrderEvent.created_at >= since,
                                    OpsOrderEvent.transition.in_(("made", "book", "packed", "shipped", "paid", "bal_paid")))
                             .group_by(OpsOrderEvent.transition))).all()
    return {t: int(n) for t, n in rows}


async def gather_answer_context(db: AsyncSession, *, question: str, lang: str, order_ids: Iterable[UUID] = (),
                                query: Optional[str] = None) -> dict[str, Any]:
    """The facts an `answer` job gets: up to 3 orders (masked phones) with their recent timeline and notes, live
    counts per stage, and the active playbook rules. The model sees nothing else."""
    from app.services.ops import memory
    briefs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for oid in list(order_ids)[:3]:
        b = await order_brief(db, oid, mask=True)
        if b and b["order_id"] not in seen:
            seen.add(b["order_id"])
            briefs.append(b)
    if query and len(briefs) < 3:
        for b in await find(db, query, limit=3, mask=True):
            if b["order_id"] not in seen and len(briefs) < 3:
                seen.add(b["order_id"])
                briefs.append(b)
    for b in briefs:
        oid = UUID(b["order_id"])
        b["timeline"] = await order_timeline(db, oid, limit=6)
        b["notes"] = [m.text[:200] for m in await memory.notes_for(db, oid, limit=5)]
        b.pop("order_id", None)
    return {"question": question[:500], "lang": lang, "orders": briefs,
            "counts_by_stage": await queries.counts_by_stage(db), "playbook": await playbook(db, limit=15)}


# ---------------------------------------------------------------- grounding check
_NUM_RX = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _norm_num(s: str) -> str:
    s = s.replace(",", "")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.lstrip("0") or "0"


def numbers_in(value: Any) -> set[str]:
    """Every number in a JSON-able structure (strings, ints, floats, Decimals), normalised ('4,999.00' -> '4999')."""
    out: set[str] = set()
    if isinstance(value, Mapping):
        for k, v in value.items():
            out |= numbers_in(k) | numbers_in(v)
    elif isinstance(value, (list, tuple, set)):
        for v in value:
            out |= numbers_in(v)
    elif isinstance(value, bool) or value is None:
        pass
    elif isinstance(value, (int, float, Decimal)):
        out.add(_norm_num(str(value)))
    else:
        for m in _NUM_RX.finditer(fold_digits(str(value))):
            out.add(_norm_num(m.group()))
            for part in re.split(r"[^\d]", m.group()):
                if part:
                    out.add(_norm_num(part))
    return out


def ungrounded_numbers(answer: str, facts: Any) -> list[str]:
    """Numbers in the model's answer that are not in the facts (single digits are allowed: counts, list items)."""
    known = numbers_in(facts)
    bad = []
    for m in _NUM_RX.finditer(fold_digits(answer or "")):
        n = _norm_num(m.group())
        if len(n) <= 1:
            continue
        if n not in known:
            bad.append(m.group())
    return bad


# ---------------------------------------------------------------- deterministic renderers (Telegram HTML)
def _rs(v: Optional[str], currency: str = "INR") -> str:
    try:
        return money(Decimal(v or "0"), currency)
    except Exception:
        return str(v)


def render_brief(b: Mapping[str, Any], *, show_phone: bool = True) -> str:
    """3-4 scannable lines for one order (the /where answer)."""
    head = f"<b>{escape(b.get('code') or '?')}</b> · {b.get('stage_emoji') or ''} {escape(b.get('stage_word') or '')}"
    if b.get("age"):
        head += f" · {b['age']}"
    lines = [head.replace("  ", " ")]
    who = escape(b.get("customer") or "")
    if show_phone and b.get("phone"):
        p = str(b["phone"])
        digits = re.sub(r"\D", "", p)
        shown = pretty_phone(p) or p
        who = f"{who} · <a href=\"tel:+{digits}\">{escape(shown)}</a>" if digits and not p.startswith("…") else f"{who} · {escape(p)}"
    what = " · ".join(x for x in (b.get("service"), (b.get("card_type") or "").replace("_", " ").title() or None) if x)
    if who.strip():
        lines.append(who.strip(" ·"))
    cur = b.get("currency") or "INR"
    money_line = f"💰 {_rs(b.get('paid'), cur)} / {_rs(b.get('amount'), cur)} paid"
    try:
        bal = Decimal(str(b.get("balance") or "0"))
    except Exception:
        bal = Decimal("0")
    money_line += f" · <b>{_rs(str(bal), cur)} due</b>" if bal > 0 else " · fully paid ✓"
    if b.get("cod"):
        money_line += " · COD" + (f" {_rs(b['cod_amount'], cur)}" if b.get("cod_amount") else "")
    lines.append(money_line + (f" · {escape(what)}" if what else ""))
    if b.get("awb"):
        lines.append(f"🚚 AWB <code>{escape(str(b['awb']))}</code>" + (f" · {escape(str(b['courier']))}" if b.get("courier") else ""))
    if b.get("hold_reason"):
        lines.append(f"⏸️ {escape(str(b['hold_reason'])[:120])}")
    return "\n".join(lines)


def render_payment(b: Mapping[str, Any], lang: str = "en") -> str:
    """Answer to 'advance aley ka?' straight from the ledger (always English; lang is ignored)."""
    cur = b.get("currency") or "INR"
    try:
        paid, bal = Decimal(str(b.get("paid") or "0")), Decimal(str(b.get("balance") or "0"))
    except Exception:
        paid, bal = Decimal("0"), Decimal("0")
    code = escape(b.get("code") or "?")
    if paid <= 0:
        return f"❌ <b>{code}</b>: no payment recorded yet · total {_rs(b.get('amount'), cur)}"
    tail = f" · <b>{_rs(str(bal), cur)} due</b>" if bal > 0 else " · fully paid ✓"
    return f"✅ <b>{code}</b>: {_rs(str(paid), cur)} received of {_rs(b.get('amount'), cur)}{tail}"


def render_tasks(items: list[Mapping[str, Any]], *, per_stage: int = 5, limit: int = 15) -> str:
    """Grouped by stage in pipeline order, the most urgent first inside a stage (queries.my_tasks order: mine, then
    due soonest). Nothing is dropped silently: hidden rows are counted as "+N more"."""
    by: dict[str, list[Mapping[str, Any]]] = {}
    for it in items:
        by.setdefault(it["stage"], []).append(it)
    lines: list[str] = []
    hidden = 0
    for stage in stages.ALL_STAGES:
        rows = by.get(stage)
        if not rows:
            continue
        if len(lines) >= limit:
            hidden += len(rows)
            continue
        emoji, word = stages.STAGE_LABELS.get(stage, ("", stage.upper()))
        lines.append(f"{emoji} <b>{word}</b> ({len(rows)})")
        for r in rows[:per_stage]:
            lines.append(f"  • {escape(r.get('code') or '?')} · {escape((r.get('customer') or '')[:24])} · {r.get('age') or ''}")
        if len(rows) > per_stage:
            lines.append(f"  … +{len(rows) - per_stage} more")
    hidden += sum(len(v) for k, v in by.items() if k not in stages.ALL_STAGES)
    if hidden:
        lines.append(f"… +{hidden} more · open /board for the full list")
    return "\n".join(lines)


def render_counts(counts: Mapping[str, int], today: Mapping[str, int]) -> str:
    parts = [f"{stages.STAGE_LABELS.get(s, ('', s))[0]} {stages.STAGE_LABELS.get(s, ('', s.upper()))[1].title()} {n}"
             for s in stages.ALL_STAGES if (n := counts.get(s))]
    done = " · ".join(f"{k} {v}" for k, v in (("made", today.get("made", 0)), ("booked", today.get("book", 0)),
                                                  ("shipped", today.get("shipped", 0))))
    return "📊 <b>Today</b>: " + done + ("\n" + " · ".join(parts) if parts else "\nNo live orders")
