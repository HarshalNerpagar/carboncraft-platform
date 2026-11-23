"""Order cards in Telegram: builders per stage, card movement between topics, taps, undo, prompts (plugin).

What the team sees
- One live card per order, in the topic of its current stage (stages.STAGE_TOPIC). Line 1 is
  "<b>CC-2611-0042</b> · 🏭 MAKING · 2d"; then ≤ 6 lines (🏭 what to make, 💰 money, 📞 customer, stage hint,
  ⚠️ blocker, 👉 who acts next). Buttons: ≤ 2 per row, primary first.
- On a stage change the old card is edited into a one-liner "→ moved to 📦 Dispatch · by Piyush 14:02" and the new
  card is posted in the new stage's topic. Within one topic the card is edited in place (no new message). A tap
  therefore produces at most one new bot message.
- "↩ Undo" shows on the new card for the undo window; the minute job strips it afterwards (reconcile()).

How it is wired
- engine effects ("*", "undo", "adopt") call sync_card() inside the apply transaction: it only writes ops_outbox rows
  and ops_tg_messages bookkeeping. The gateway's outbox sends them and registers new messages from
  meta["register"] (contract in docs/ops-hub/flows.md).
- Telegram callbacks: t1 (transition taps), n1:undo / det / card / tl / asg / snz / photo, registered with
  telegram.registry from register(). Params a transition needs (AWB, hold reason) are asked with a force-reply prompt
  backed by an ops_actions row of kind "flows_param"; the reply is caught by a priority-10 message handler.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterable, Mapping, Optional, Sequence
from uuid import UUID

import structlog
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsAction, OpsOrderEvent, OpsOrderState, OpsOutbox, OpsStaff, OpsTgMessage
from app.models.order import Order
from app.services.ops import actions, config, engine, queries, stages
from app.services.ops import staff as staff_mod
from app.services.ops.cards import Button, Card, Line, money
from app.services.ops.stages import OrderFacts, StageState
from app.services.ops.telegram import callbacks, render
from app.services.ops.telegram.render import esc, fmt_phone

logger = structlog.get_logger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
CARD = "order_card"
PRIO_CARD, PRIO_COLLAPSE, PRIO_PROMPT = 3, 4, 2
RECONCILE_WINDOW = timedelta(minutes=15)
PROMPT_TTL = timedelta(minutes=30)

# Hours an order may sit in a stage before its card badge turns ⚠️ and reminders.py nudges (ops_config hub.sla_hours
# overrides per stage). Stages missing here never nag.
DEFAULT_SLA_H: dict[str, float] = {
    "awaiting_payment": 24, "awaiting_details": 48, "awaiting_card": 120, "design": 48, "ready_for_production": 24,
    "in_production": 48, "made": 4, "awaiting_balance": 48, "ready_to_ship": 24, "label_ready": 12, "packed": 12,
    "shipped": 240, "on_hold": 72, "refund_requested": 48,
}

COLOURS = {"matte_black": "Matte black", "glossy": "Glossy", "gold": "Gold", "rose_gold": "Rose gold",
           "custom": "Custom", "american_express": "AMEX look", "website_design": "Website design",
           "custom_design": "Custom design", "nfc": "TAPNPAY"}

# What the stage is waiting for, in short Marathi-friendly English.
STAGE_HINT: dict[str, tuple[str, str]] = {
    "awaiting_payment": ("💰", "Waiting for advance: check the bank"),
    "awaiting_details": ("📝", "Waiting for card details from customer"),
    "awaiting_card": ("📮", "Waiting for customer's card (pickup)"),
    "design": ("🎨", "Design approval pending from customer"),
    "ready_for_production": ("🏭", "Ready to make"),
    "in_production": ("🏭", "Making now"),
    "made": ("✨", "Made, checking balance"),
    "awaiting_balance": ("💰", "Collect balance before shipping"),
    "ready_to_ship": ("📦", "Book shipment"),
    "label_ready": ("📦", "Pack the card"),
    "packed": ("📦", "Hand over to courier"),
    "shipped": ("🚚", "On the way"),
    "returned": ("↩️", "Came back: check and decide"),
    "refund_requested": ("💸", "Refund asked: Founder decides"),
}

# Transition taps that need one typed value first: (param, label, placeholder)
PROMPTS: dict[str, tuple[str, str, str]] = {
    "book": ("awb", "AWB number", "AWB / tracking number"),
    "shipped": ("awb", "AWB number", "AWB / tracking number"),
    "hold": ("reason", "reason for hold", "Why on hold?"),
    "problem": ("reason", "problem", "What is the problem?"),
}

TOASTS = {  # ≤ 6 words, past tense
    "paid": "Payment confirmed ✓", "details": "Details marked in ✓", "card_in": "Card received ✓",
    "design_ok": "Design approved ✓", "start": "Started ✓", "made": "Marked made ✓", "settle": "Moved on ✓",
    "bal_paid": "Balance marked paid ✓", "cod_ok": "COD approved ✓", "book": "Shipment booked ✓",
    "packed": "Marked packed ✓", "shipped": "Marked shipped ✓", "delivered": "Marked delivered ✓",
    "hold": "Put on hold ⏸️", "problem": "Problem raised ⚠️", "resume": "Resumed ▶️", "return": "Marked returned ↩️",
    "refund_req": "Refund request logged", "cancel": "Order cancelled ✖️",
}


# ================================================================ pure helpers
def ist(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(IST)


def hhmm(dt: Optional[datetime]) -> str:
    d = ist(dt)
    return f"{d:%H:%M}" if d else ""


def age_text(delta: timedelta) -> str:
    """'new' < 1 h, '5h' < 2 days, else '3d'."""
    h = delta.total_seconds() / 3600
    if h < 1:
        return "new"
    if h < 48:
        return f"{int(h)}h"
    return f"{int(h // 24)}d"


def badge(now: datetime, stage_since: Optional[datetime], due_at: Optional[datetime] = None,
          sla_h: Optional[float] = None) -> str:
    """Due date beats age: 'overdue 5h', 'due today', 'due tmrw', 'due 26 Nov'; else age in stage ('⚠️ 2d' past SLA)."""
    if due_at is not None:
        if due_at <= now:
            return "⏰ overdue " + age_text(now - due_at).replace("new", "<1h")
        d, n = ist(due_at).date(), ist(now).date()
        if d == n:
            return "⏰ due today"
        if d == n + timedelta(days=1):
            return "due tmrw"
        return f"due {ist(due_at):%-d %b}"
    if stage_since is None:
        return ""
    age = now - stage_since
    text = age_text(age)
    if sla_h is not None and age > timedelta(hours=sla_h):
        return "⚠️ " + text
    return text


def short_name(name: Optional[str]) -> str:
    """'Rahul Sharma' → 'Rahul S.' (cards stay one line on a phone)."""
    parts = (name or "").split()
    if not parts:
        return "Customer"
    if len(parts) == 1:
        return parts[0][:24]
    return f"{parts[0][:18]} {parts[-1][0].upper()}."


def what_text(facts: OrderFacts, flags: Mapping[str, Any]) -> str:
    """'FULL SERVICE · Gold · Lion King · ×2' (CAPS where it changes the work)."""
    service = "FULL SERVICE" if flags.get("full_service", facts.full_service) else "DIY"
    colour = COLOURS.get(facts.card_type or "", (facts.card_type or "").replace("_", " ").title())
    parts = [service]
    if colour:
        parts.append(colour)
    design = (facts.card_design or "").strip()
    if design and design.lower() != colour.lower():
        parts.append(design[:40])
    if facts.card_quantity and facts.card_quantity > 1:
        parts.append(f"×{facts.card_quantity}")
    if flags.get("intl", facts.intl):
        parts.append("🌍 INTL")
    return " · ".join(parts)


def money_text(facts: OrderFacts, flags: Mapping[str, Any]) -> str:
    """'₹2,000 / ₹3,599 paid · balance ₹1,599' | 'Paid in full ✓' | '… · COD ₹1,599'."""
    cur = facts.currency
    if facts.amount <= 0:
        return "Amount not set"
    if facts.total_paid <= 0 and not facts.is_cod:
        return f"Not paid yet · total {money(facts.amount, cur)}"
    if facts.balance <= 0:
        return f"{money(facts.amount, cur)} paid in full ✓"
    head = f"{money(facts.total_paid, cur)} / {money(facts.amount, cur)} paid"
    if facts.is_cod or flags.get("cod_approved"):
        amt = flags.get("cod_amount")
        cod = money(Decimal(str(amt)), cur) if amt not in (None, "") else money(facts.balance, cur)
        return f"{head} · COD {cod}"
    return f"{head} · balance {money(facts.balance, cur)}"


def customer_text(facts: OrderFacts) -> str:
    name = short_name(facts.customer_name)
    phone = fmt_phone(facts.phone)
    return f"{name} · {phone}" if phone else name


def stage_hint(facts: OrderFacts, state: StageState, extras: Mapping[str, Any]) -> Optional[Line]:
    flags = stages.effective_flags(state.flags, facts)
    st = state.stage
    if st in ("label_ready", "packed", "shipped"):
        awb = flags.get("awb") or facts.tracking_number
        courier = flags.get("awb_courier") or facts.courier
        if awb:
            return Line(" · ".join(x for x in (f"AWB {awb}", courier) if x), "🏷️", "meta")
    if st == "ready_to_ship":
        where = " ".join(x for x in (extras.get("city"), extras.get("pincode")) if x)
        return Line("Book shipment" + (f" · to {where}" if where else ""), "📦", "meta")
    if st == "awaiting_balance":
        return Line(f"Collect {money(facts.balance, facts.currency)} before shipping", "💰", "money", bold=True)
    if st in ("ready_for_production", "in_production") and flags.get("full_service"):
        got = flags.get("card_received")
        return Line("Customer card received ✅" if got else "Customer card NOT received yet", "📮", "meta",
                    bold=not got)
    hint = STAGE_HINT.get(st)
    return Line(hint[1], hint[0], "meta") if hint else None


@dataclass(frozen=True)
class CardContext:
    """Everything a card needs beyond facts + state (all optional)."""
    now: datetime
    stage_since: Optional[datetime] = None
    due_at: Optional[datetime] = None
    sla_h: Optional[float] = None
    extras: Mapping[str, Any] = None  # type: ignore[assignment]  city, pincode
    undo_event_id: Optional[int] = None
    mentions: tuple[str, ...] = ()      # rendered mention strings (@user / tg link)
    mention_keys: tuple[str, ...] = ()
    assignee: Optional[str] = None


def _nav(label: str, kind: str, arg: str, style: Optional[str] = None) -> Button:
    return Button(label=label, kind="nav", arg=f"{kind}:{arg}", style=style)


def card_buttons(facts: OrderFacts, state: StageState, *, undo_event_id: Optional[int] = None) -> tuple[tuple[Button, ...], ...]:
    """Row 1: primary action (+ second action). Row 2: ↩ Undo or ⚠️ Problem / ⏸ Hold, then ℹ️ More.

    Danger actions other than Problem/Hold, and everything rare (cancel, refund, assign, timeline, card details), live
    behind ℹ️ More (ephemeral) so the card stays two rows.
    """
    code = facts.order_number or ""
    avail = stages.available_transitions(state, facts)
    go = [t for t in avail if t.style != "danger" and t.name not in ("cancel",)]
    main: list[Button] = [Button(t.label, "transition", t.name, t.style, code, state.version) for t in go[:2]]
    if state.stage == "in_production" and len(main) < 2:
        main.append(_nav("📷 Photo", "photo", code))
    row2: list[Button] = []
    if undo_event_id:
        row2.append(_nav("↩ Undo", "undo", str(undo_event_id)))
    else:
        names = {t.name: t for t in avail}
        danger = names.get("problem") or names.get("hold")
        if danger is not None:
            row2.append(Button(danger.label, "transition", danger.name, "danger", code, state.version))
    row2.append(_nav("ℹ️ More", "det", code))
    return tuple(r for r in (tuple(main), tuple(row2)) if r)


def build_card(facts: OrderFacts, state: StageState, ctx: CardContext) -> Card:
    """The group card for one order at its current stage."""
    flags = stages.effective_flags(state.flags, facts)
    extras = ctx.extras or {}
    making = state.stage in ("ready_for_production", "in_production", "made", "awaiting_card", "design")
    lines = [Line(what_text(facts, flags), "🏭" if making else "🎨", "what", bold=making),
             Line(money_text(facts, flags), "💰", "money", bold=state.stage == "awaiting_payment"),
             Line(customer_text(facts), "📞", "customer", link=("tel:" + facts.phone) if facts.phone else None)]
    hint = stage_hint(facts, state, extras)
    if hint is not None:
        lines.append(hint)
    if state.hold_reason and state.stage in ("on_hold", "refund_requested"):
        lines.append(Line(state.hold_reason[:120], "⚠️", "blocker", bold=True))
    if ctx.assignee:
        lines.append(Line(f"Assigned: {ctx.assignee}", "👷", "meta"))
    terminal = state.stage in stages.TERMINAL
    return Card(title=facts.order_number or "", stage=state.stage,
                badge="" if terminal else badge(ctx.now, ctx.stage_since, ctx.due_at, ctx.sla_h),
                lines=tuple(lines), buttons=() if terminal else card_buttons(facts, state, undo_event_id=ctx.undo_event_id),
                order_id=facts.order_id, version=state.version, mention_staff_keys=ctx.mention_keys)


def render_card(card: Card, ctx: CardContext) -> render.Rendered:
    return render.render(card, mentions=ctx.mentions)


def details_text(facts: OrderFacts, state: StageState, ctx: CardContext, *, notes: Sequence[str] = ()) -> str:
    """Ephemeral 'ℹ️ More': the full picture for the requester only."""
    flags = stages.effective_flags(state.flags, facts)
    emoji, word = stages.STAGE_LABELS.get(state.stage, ("", state.stage))
    out = [f"<b>{esc(facts.order_number)}</b> · {emoji} {esc(word)}",
           f"🏭 {esc(what_text(facts, flags))}",
           f"💰 {esc(money_text(facts, flags))}",
           f"📞 {esc(facts.customer_name or 'Customer')} · {esc(fmt_phone(facts.phone))}"]
    extras = ctx.extras or {}
    addr = ", ".join(x for x in (extras.get("city"), extras.get("pincode")) if x)
    if addr:
        out.append(f"📦 {esc(addr)}")
    if flags.get("awb"):
        out.append(f"🏷️ AWB {esc(flags['awb'])} {esc(flags.get('awb_courier') or '')}".rstrip())
    if facts.full_service:
        out.append("📮 Customer card " + ("received ✅" if flags.get("card_received") else "not received yet"))
    if state.hold_reason:
        out.append(f"⚠️ {esc(state.hold_reason)}")
    if ctx.stage_since:
        out.append(f"🕒 In this stage since {ist(ctx.stage_since):%-d %b %H:%M}")
    for n in notes[:3]:
        out.append(f"📝 {esc(n[:160])}")
    return "\n".join(out)


def more_buttons(facts: OrderFacts, state: StageState) -> tuple[tuple[Button, ...], ...]:
    code = facts.order_number or ""
    rest = [t for t in stages.available_transitions(state, facts) if t.style == "danger" and t.name not in ("problem",)]
    rows: list[tuple[Button, ...]] = [
        (_nav("🕒 Timeline", "tl", code), _nav("💳 Card details", "card", code)),
        (_nav("👷 Assign", "asg", code), _nav("😴 Snooze", "snz", code)),
    ]
    danger = [Button(t.label, "transition", t.name, "danger", code, state.version) for t in rest]
    for i in range(0, len(danger), 2):
        rows.append(tuple(danger[i:i + 2]))
    return tuple(rows)


EVENT_WORDS = {"adopt": "added to hub", "undo": "undo", "status_change": "dashboard status"}


def timeline_text(order_number: str, entries: Sequence[queries.TimelineEntry], *, limit: int = 12) -> str:
    out = [f"<b>{esc(order_number)}</b> · 🕒 timeline"]
    for e in list(entries)[-limit:]:
        who = e.actor_name or {"system": "System", "webhook": "System", "mira": "Mira", "agent": "Dashboard"}.get(e.actor_kind, e.actor_kind)
        if e.kind == "transition" and e.transition != "adopt":
            emoji, word = stages.STAGE_LABELS.get(e.to_stage or "", ("", e.to_stage or ""))
            what = f"{emoji} {word.title()}"
        elif e.kind == "transition":
            emoji, word = stages.STAGE_LABELS.get(e.to_stage or "", ("", e.to_stage or ""))
            what = f"added at {emoji} {word.title()}"
        else:
            what = EVENT_WORDS.get(e.kind, e.kind) + (f": {e.note[:60]}" if e.note else "")
        out.append(f"{ist(e.created_at):%-d %b %H:%M} · {esc(who)} · {esc(what)}")
    if len(out) == 1:
        out.append("Nothing yet")
    return "\n".join(out)


def card_details_text(order_number: str, d: Mapping[str, Any]) -> str:
    """The on-demand reveal (founder ruling 23 Nov). Ephemeral to the requester; never logged."""
    rows = [("Name", d.get("name_on_card")), ("Number", d.get("card_number")), ("Expiry", d.get("expiry")),
            ("CVV", d.get("cvv")), ("Front code", d.get("front_code")), ("Member since", d.get("member_since")),
            ("Note", d.get("note"))]
    body = [f"<b>{esc(order_number)}</b> · 💳 card details (only you see this)"]
    body += [f"{k}: <code>{esc(v)}</code>" for k, v in rows if v]
    if len(body) == 1:
        body.append("No card details submitted yet")
    return "\n".join(body)


def prompt_text(order_number: str, label: str, who: str) -> str:
    return f"✍️ {who} reply to this with the <b>{esc(label)}</b> for <b>{esc(order_number)}</b>"


def parse_param(param: str, text: str) -> Optional[str]:
    """Validate a typed value. AWB: 6–30 letters/digits (spaces/dashes dropped). Reason: 3–300 chars."""
    t = (text or "").strip()
    if param == "awb":
        t = re.sub(r"(?i)\b(awb|tracking|track|no|number|num|is)\b[:.#]*", " ", t)
        compact = re.sub(r"[\s\-:]", "", t)
        m = re.search(r"[A-Za-z0-9]{6,30}", compact)
        return m.group(0).upper() if m else None
    if param == "reason":
        return t[:300] if len(t) >= 3 else None
    return t or None


# ================================================================ DB helpers
def sla_hours(hub_raw: Mapping[str, Any], stage: str) -> Optional[float]:
    over = (hub_raw.get("sla_hours") or {}) if isinstance(hub_raw, Mapping) else {}
    v = over.get(stage, DEFAULT_SLA_H.get(stage))
    try:
        return float(v) if v not in (None, "", 0) else None
    except (TypeError, ValueError):
        return None


def topic_key(stage: str, hub_raw: Optional[Mapping[str, Any]] = None) -> str:
    over = ((hub_raw or {}).get("stage_topics") or {}) if isinstance(hub_raw, Mapping) else {}
    return over.get(stage) or stages.STAGE_TOPIC.get(stage, "today")


async def active_staff(db: AsyncSession) -> list[OpsStaff]:
    return list((await db.scalars(select(OpsStaff).where(OpsStaff.active.is_(True)).order_by(OpsStaff.key))).all())


def mention_of(s: OpsStaff) -> Optional[str]:
    if not (s.telegram_username or s.telegram_user_id):
        return None
    return render.mention(s.telegram_username, s.telegram_user_id, s.display_name)


def next_actor(stage: str, staff: Sequence[OpsStaff], assignee_id: Optional[UUID] = None) -> Optional[OpsStaff]:
    """The one person whose move it is: the assignee, else the only specialist holding the stage's owner role.
    Ambiguous (two equally specialised people) → nobody is pinged."""
    if assignee_id is not None:
        return next((s for s in staff if s.id == assignee_id), None)
    owners = set(stages.STAGE_OWNER_ROLES.get(stage, ()))
    if not owners:
        return None
    cands = [s for s in staff if s.active and owners & set(s.roles or ()) and stages.FOUNDER not in (s.roles or ())]
    if not cands:
        return None
    fewest = min(len(s.roles or ()) for s in cands)
    best = [s for s in cands if len(s.roles or ()) == fewest]
    return best[0] if len(best) == 1 else None


def extras_of(order: Order) -> dict[str, Any]:
    return {"city": order.shipping_city, "pincode": order.shipping_pincode}


async def latest_transition(db: AsyncSession, order_id: UUID) -> Optional[OpsOrderEvent]:
    return await db.scalar(select(OpsOrderEvent).where(OpsOrderEvent.order_id == order_id,
                                                       OpsOrderEvent.kind.in_(("transition", "undo")))
                           .order_by(OpsOrderEvent.id.desc()).limit(1))


def undo_of(ev: Optional[OpsOrderEvent], state: OpsOrderState, now: datetime) -> Optional[int]:
    """Event id to undo if the card should still show '↩ Undo'."""
    if ev is None or ev.kind != "transition" or ev.transition == "adopt" or ev.version != state.version:
        return None
    raw = (ev.payload or {}).get("undo_until")
    try:
        until = datetime.fromisoformat(raw) if raw else None
    except ValueError:
        return None
    return ev.id if until is not None and now < until else None


async def card_context(db: AsyncSession, order: Order, state: OpsOrderState, *, now: datetime,
                       hub_raw: Mapping[str, Any], staff: Optional[Sequence[OpsStaff]] = None,
                       undo_event_id: Optional[int] = -1) -> CardContext:
    """undo_event_id=-1 → look it up from the latest event."""
    staff = list(staff) if staff is not None else await active_staff(db)
    who = next_actor(state.stage, staff, state.assignee_staff_id)
    m = mention_of(who) if who is not None and state.stage not in stages.TERMINAL else None
    if undo_event_id == -1:
        undo_event_id = undo_of(await latest_transition(db, order.id), state, now)
    assignee = next((s.display_name for s in staff if s.id == state.assignee_staff_id), None) if state.assignee_staff_id else None
    return CardContext(now=now, stage_since=state.stage_since, due_at=state.due_at, sla_h=sla_hours(hub_raw, state.stage),
                       extras=extras_of(order), undo_event_id=undo_event_id, mentions=(m,) if m else (),
                       mention_keys=(who.key,) if m and who is not None else (), assignee=assignee)


async def live_cards(db: AsyncSession, order_id: UUID, chat_id: int) -> list[OpsTgMessage]:
    return list((await db.scalars(select(OpsTgMessage).where(
        OpsTgMessage.order_id == order_id, OpsTgMessage.kind == CARD, OpsTgMessage.chat_id == chat_id,
        OpsTgMessage.superseded.is_(False)).order_by(OpsTgMessage.id.desc()))).all())


async def _cancel_queued_posts(db: AsyncSession, order_id: UUID) -> int:
    """A card post still waiting in the outbox is replaced by the newer one (never show a stale card)."""
    res = await db.execute(update(OpsOutbox).where(
        OpsOutbox.order_id == order_id, OpsOutbox.status == "queued", OpsOutbox.method == "sendMessage",
        OpsOutbox.meta["register"]["kind"].astext == CARD).values(status="dead", last_error="superseded by a newer card"))
    return res.rowcount or 0


async def _edit(db: AsyncSession, row: OpsTgMessage, r: render.Rendered, *, key: str, order_id: UUID,
                stage: Optional[str], now: datetime, superseded: bool = False) -> None:
    payload = dict(r.message_payload(), chat_id=row.chat_id, message_id=row.message_id)
    if not r.reply_markup:
        payload["reply_markup"] = {"inline_keyboard": []}
    await engine.enqueue_outbox(db, "editMessageText", row.chat_id, payload, thread_id=row.thread_id, order_id=order_id,
                                dedupe_key=key, priority=PRIO_COLLAPSE if superseded else PRIO_CARD,
                                meta={"kind": CARD, "tg_message_row": row.id, "edit": True})
    row.render_hash, row.edited_at = r.hash, now
    if stage is not None:
        row.stage = stage
    if superseded:
        row.superseded = True


async def _post(db: AsyncSession, hub: config.HubConfig, thread: Optional[int], r: render.Rendered, *, order_id: UUID,
                stage: str, key: str) -> Optional[int]:
    payload = dict(r.message_payload(), chat_id=hub.chat_id)
    return await engine.enqueue_outbox(db, "sendMessage", hub.chat_id, payload, thread_id=thread, order_id=order_id,
                                       dedupe_key=key, priority=PRIO_CARD,
                                       meta={"register": {"kind": CARD, "order_id": str(order_id), "stage": stage,
                                                          "render_hash": r.hash}})


async def sync_card(db: AsyncSession, order: Order, state: OpsOrderState, facts: OrderFacts, *, reason: str,
                    actor_name: str = "", now: Optional[datetime] = None, undo_event_id: Optional[int] = -1,
                    hub: Optional[config.HubConfig] = None) -> str:
    """Make Telegram match the DB for one order (inside the caller's transaction; outbox + bookkeeping only).

    Returns what it did: off | edit | same | move | post | close | restore.
    reason: a transition name, 'adopt', 'undo', 'resync', 'reconcile'.
    """
    now = now or engine.utcnow()
    hub = hub or await config.hub(db)
    if not hub.enabled or not hub.chat_id:
        return "off"
    hub_raw = await config.get(db, "hub")
    cards = await live_cards(db, order.id, hub.chat_id)
    current, dupes = (cards[0], cards[1:]) if cards else (None, [])
    staff = await active_staff(db)
    snap = StageState.of(state)
    ctx = await card_context(db, order, state, now=now, hub_raw=hub_raw, staff=staff, undo_event_id=undo_event_id)
    card = build_card(facts, snap, ctx)
    r = render_card(card, ctx)
    thread = hub.topic(topic_key(state.stage, hub_raw))
    base = f"card:{order.id}:v{state.version}"
    code = order.order_number or ""
    for d in dupes:  # should not happen; keep one live card per order
        await _edit(db, d, render.collapsed(code, None, verb="older copy"), key=f"{base}:dup:{d.id}",
                    order_id=order.id, stage=None, now=now, superseded=True)
    terminal = state.stage in stages.TERMINAL or not state.live
    if reason == "undo":
        return await _restore_after_undo(db, hub, order, state, current, r, thread, base, now)
    if current is not None and not terminal and current.thread_id == thread:
        if current.render_hash == r.hash and current.stage == state.stage:
            return "same"
        await _edit(db, current, r, key=f"{base}:edit:{current.id}:{r.hash[:10]}", order_id=order.id,
                    stage=state.stage, now=now)
        return "edit"
    if current is not None:
        if terminal:
            emoji, word = stages.STAGE_LABELS.get(state.stage, ("", state.stage))
            one = render.collapsed(code, None, verb=f"{emoji} {word}", actor=actor_name, at=hhmm(now))
        else:
            one = render.collapsed(code, state.stage, actor=actor_name, at=hhmm(now))
        await _edit(db, current, one, key=f"{base}:collapse:{current.id}", order_id=order.id, stage=None, now=now,
                    superseded=True)
    else:
        await _cancel_queued_posts(db, order.id)
    if terminal:
        await db.flush()
        return "close"
    key = f"{base}:repost:{int(now.timestamp())}" if reason == "repost" else f"{base}:post"
    await _post(db, hub, thread, r, order_id=order.id, stage=state.stage, key=key)
    await db.flush()
    return "move" if current is not None else "post"


async def _restore_after_undo(db: AsyncSession, hub: config.HubConfig, order: Order, state: OpsOrderState,
                              current: Optional[OpsTgMessage], r: render.Rendered, thread: Optional[int], base: str,
                              now: datetime) -> str:
    """Undo: the card that was just posted disappears and the collapsed card in the original topic comes back."""
    if current is not None and current.thread_id == thread:
        await _edit(db, current, r, key=f"{base}:undo-edit:{current.id}", order_id=order.id, stage=state.stage, now=now)
        await db.flush()
        return "edit"
    if current is not None:
        await engine.enqueue_outbox(db, "deleteMessage", current.chat_id,
                                    {"chat_id": current.chat_id, "message_id": current.message_id},
                                    thread_id=current.thread_id, order_id=order.id, dedupe_key=f"{base}:undo-del:{current.id}",
                                    priority=PRIO_CARD, meta={"kind": CARD, "tg_message_row": current.id})
        current.superseded = True
    else:
        await _cancel_queued_posts(db, order.id)
    prev = await db.scalar(select(OpsTgMessage).where(
        OpsTgMessage.order_id == order.id, OpsTgMessage.kind == CARD, OpsTgMessage.chat_id == hub.chat_id,
        OpsTgMessage.superseded.is_(True), OpsTgMessage.thread_id.is_not_distinct_from(thread),
        OpsTgMessage.id != (current.id if current is not None else -1)).order_by(OpsTgMessage.id.desc()).limit(1))
    if prev is not None:
        prev.superseded = False
        await _edit(db, prev, r, key=f"{base}:undo-restore:{prev.id}", order_id=order.id, stage=state.stage, now=now)
        await db.flush()
        return "restore"
    await _post(db, hub, thread, r, order_id=order.id, stage=state.stage, key=f"{base}:post")
    await db.flush()
    return "post"


async def resync(db: AsyncSession, order_id: UUID, *, reason: str = "resync", commit: bool = True,
                 now: Optional[datetime] = None) -> str:
    """Re-render one order's card from the DB (stale taps, edits whose target vanished, reconcile)."""
    got = await queries.facts_for(db, order_id)
    if got is None or got[2] is None:
        return "missing"
    order, facts, state = got
    out = await sync_card(db, order, state, facts, reason=reason, now=now)
    if commit:
        await db.commit()
    return out


# ================================================================ effects
async def _on_change(ctx: engine.EffectContext) -> None:
    undo_id: Optional[int] = None
    if ctx.transition not in ("undo", "adopt") and ctx.actor.kind == "staff":
        undo_id = undo_of(ctx.event, ctx.state, engine.utcnow())
    await sync_card(ctx.db, ctx.order, ctx.state, ctx.facts, reason=ctx.transition, actor_name=ctx.actor.name,
                    undo_event_id=undo_id)


# ================================================================ callbacks
async def _toast(ctx: Any, text: str, *, alert: bool = False) -> None:
    fn = getattr(ctx, "toast", None)
    if fn is not None:
        await fn(text[:200], alert=alert)


async def _reply(ctx: Any, text: str, buttons: Optional[Sequence[Sequence[Button]]] = None) -> Optional[int]:
    fn = getattr(ctx, "reply", None)
    if fn is None:
        return None
    kb = render.keyboard(buttons or ())
    return await fn(text, buttons=(kb or {}).get("inline_keyboard"), ephemeral=True, parse_mode="HTML", reply_to=False)


async def _order_for(ctx: Any, order_number: str) -> Optional[Order]:
    order = await queries.order_by_number(ctx.db, order_number)
    if order is None:
        await _toast(ctx, "Order not found")
    return order


async def _require_staff(ctx: Any) -> Optional[OpsStaff]:
    if ctx.staff is None:
        await _toast(ctx, "Ask Founder to add you first", alert=True)
        return None
    return ctx.staff


async def on_transition_tap(ctx: Any, cb: callbacks.TransitionCb) -> None:
    """t1:<order>:<transition>:<version> → engine.apply (roles, stage and version checked there)."""
    staff = await _require_staff(ctx)
    if staff is None:
        return
    db = ctx.db
    order = await _order_for(ctx, cb.order_number)
    if order is None:
        return
    order_id = order.id
    t = stages.get(cb.transition)
    if t is None:
        await _toast(ctx, "Old button, check the card")
        return
    overrides = await config.role_overrides(db)
    params: dict[str, Any] = {}
    if t.name in PROMPTS:
        got = await queries.facts_for(db, order_id)
        state = got[2] if got else None
        needs = PROMPTS[t.name]
        have = None
        if t.name == "shipped" and got and state is not None:
            have = (state.flags or {}).get("awb") or got[1].tracking_number
        if not have:
            if state is None or not state.live:
                await _toast(ctx, "This order is not on the hub")
                return
            if state.version != cb.version:
                await resync(db, order_id)
                await _toast(ctx, "Card was updated, check again")
                return
            if not staff_mod.can(staff, t.name, overrides):
                await _toast(ctx, staff_mod.denied_message(t.name, overrides), alert=True)
                return
            await start_prompt(ctx, order, state, t.name, needs)
            return
    if t.name == "cod_ok":
        got = await queries.facts_for(db, order_id)
        if got is not None:
            params["cod_amount"] = str(max(got[1].balance, Decimal("0")))
    res = await engine.apply(db, order_id, t.name, engine.Actor.of(staff), params=params, source="telegram",
                             expected_version=cb.version, overrides=overrides)
    await _after_apply(ctx, res, order_id)


async def _after_apply(ctx: Any, res: engine.ApplyResult, order_id: UUID) -> None:
    if res.ok:
        await _toast(ctx, TOASTS.get(res.transition or "", "Done ✓"))
    elif res.code == "stale":
        await resync(ctx.db, order_id)
        await _toast(ctx, "Card was updated, check again")
    else:
        await _toast(ctx, res.message, alert=res.code in ("guard_failed", "forbidden", "missing_param"))


async def start_prompt(ctx: Any, order: Order, state: OpsOrderState, transition: str,
                       needs: tuple[str, str, str]) -> None:
    """Ask the tapper for one value with a selective force-reply in the same topic (one bot message)."""
    db, staff = ctx.db, ctx.staff
    param, label, placeholder = needs
    t = stages.get(transition)
    act = await actions.create(db, "flows_param", order_id=order.id, proposed_by=staff.key,
                               allowed_roles=sorted((t.allowed_roles if t else frozenset()) - {stages.EVERYONE})
                               or list(staff.roles or ()),
                               params={"transition": transition, "param": param, "expected_version": state.version,
                                       "staff_id": str(staff.id)}, ttl=PROMPT_TTL, commit=True)
    who = render.mention(getattr(ctx.user, "username", None), getattr(ctx.user, "id", None), staff.display_name)
    text = prompt_text(order.order_number or "", label, who)
    markup = {"force_reply": True, "selective": True, "input_field_placeholder": placeholder}
    msg = await ctx.bot.send_message(ctx.chat_id, text, message_thread_id=ctx.thread_id, reply_markup=markup)
    mid = (msg or {}).get("message_id") if isinstance(msg, dict) else None
    if mid:
        db.add(OpsTgMessage(chat_id=ctx.chat_id, message_id=mid, thread_id=ctx.thread_id, kind="action",
                            order_id=order.id, action_id=act.id, stage=state.stage, created_at=engine.utcnow()))
        await db.commit()
    await _toast(ctx, f"Reply with {label} ✍️")


async def on_prompt_reply(ctx: Any) -> bool:
    """A reply to one of our force-reply prompts: validate, apply, tidy up. True when it was ours."""
    if not ctx.reply_to_message_id or ctx.chat_id is None:
        return False
    db = ctx.db
    row = await db.scalar(select(OpsTgMessage).where(OpsTgMessage.chat_id == ctx.chat_id,
                                                     OpsTgMessage.message_id == ctx.reply_to_message_id,
                                                     OpsTgMessage.kind == "action"))
    if row is None or row.action_id is None:
        return False
    act = await db.get(OpsAction, row.action_id)
    if act is None or act.kind != "flows_param":
        return False
    if act.status != "pending" or (act.expires_at and act.expires_at <= engine.utcnow()):
        await _reply(ctx, "That question expired. Tap the button on the card again.")
        return True
    staff = ctx.staff
    if staff is None or str(staff.id) != (act.params or {}).get("staff_id"):
        return False  # someone else replied: not an answer (the brain may still read it)
    p = dict(act.params or {})
    value = parse_param(p.get("param", ""), ctx.text)
    if value is None:
        await _reply(ctx, "That doesn't look right. " + ("Send the AWB number." if p.get("param") == "awb" else "Write a short reason."))
        return True
    act.params = {**p, "value": value}
    await db.flush()
    out = await actions.decide(db, act.id, staff, "yes")
    res = (out.result or {})
    if out.ok:
        await engine.enqueue_outbox(db, "deleteMessage", row.chat_id, {"chat_id": row.chat_id, "message_id": row.message_id},
                                    thread_id=row.thread_id, order_id=act.order_id, dedupe_key=f"prompt:{act.id}:del",
                                    priority=PRIO_PROMPT, meta={"kind": "prompt"})
        await db.commit()
        await _react(ctx)
    else:
        if res.get("code") == "stale" and act.order_id:
            await resync(db, act.order_id)
        await _reply(ctx, out.message)
    return True


async def _react(ctx: Any) -> None:
    try:
        if ctx.message_id:
            await ctx.bot.set_message_reaction(ctx.chat_id, ctx.message_id, "👍")
    except Exception as e:  # a reaction is a courtesy; never fail the reply on it
        logger.info("ops flows: reaction skipped", error=type(e).__name__)


async def _exec_param(db: AsyncSession, action: OpsAction, decider: OpsStaff) -> dict[str, Any]:
    p = dict(action.params or {})
    if action.order_id is None:
        raise actions.ActionRefused("No order", "not_found")
    res = await engine.apply(db, action.order_id, p["transition"], engine.Actor.of(decider),
                             params={p["param"]: p["value"]}, source="telegram",
                             expected_version=p.get("expected_version"), overrides=await config.role_overrides(db),
                             commit=False)
    if not res.ok:
        raise actions.ActionRefused(res.message, res.code)
    return {"transition": res.transition, "to_stage": res.to_stage, "version": res.version, "event_id": res.event_id,
            "message": TOASTS.get(res.transition or "", "Done ✓")}


# ---------------------------------------------------------------- navigation
async def on_undo(ctx: Any, cb: callbacks.NavCb) -> None:
    staff = await _require_staff(ctx)
    if staff is None:
        return
    try:
        event_id = int(cb.arg)
    except ValueError:
        await _toast(ctx, "Nothing to undo")
        return
    res = await engine.undo(ctx.db, event_id, engine.Actor.of(staff), overrides=await config.role_overrides(ctx.db))
    await _toast(ctx, "Undone ↩️" if res.ok else res.message, alert=not res.ok and res.code == "forbidden")


async def _nav_order(ctx: Any, cb: callbacks.NavCb, permission: str = "view") -> Optional[tuple[Order, OrderFacts, OpsOrderState]]:
    staff = await _require_staff(ctx)
    if staff is None:
        return None
    overrides = await config.role_overrides(ctx.db)
    if not staff_mod.can(staff, permission, overrides):
        await _toast(ctx, staff_mod.denied_message(permission, overrides), alert=True)
        return None
    code = cb.arg.split(":", 1)[0]
    order = await _order_for(ctx, code)
    if order is None:
        return None
    got = await queries.facts_for(ctx.db, order.id)
    if got is None or got[2] is None:
        await _toast(ctx, "This order is not on the hub")
        return None
    return got  # type: ignore[return-value]


async def on_details(ctx: Any, cb: callbacks.NavCb) -> None:
    got = await _nav_order(ctx, cb)
    if got is None:
        return
    order, facts, state = got
    now = engine.utcnow()
    cctx = await card_context(ctx.db, order, state, now=now, hub_raw=await config.get(ctx.db, "hub"), undo_event_id=None)
    notes = [e.note for e in await queries.timeline(ctx.db, order.id, limit=30) if e.kind == "note" and e.note][-3:]
    snap = StageState.of(state)
    await _reply(ctx, details_text(facts, snap, cctx, notes=notes), more_buttons(facts, snap))
    await _toast(ctx, "")


async def on_timeline(ctx: Any, cb: callbacks.NavCb) -> None:
    got = await _nav_order(ctx, cb)
    if got is None:
        return
    order = got[0]
    await _reply(ctx, timeline_text(order.order_number or "", await queries.timeline(ctx.db, order.id, limit=40)))
    await _toast(ctx, "")


async def reveal_card_details(order: Order) -> dict[str, Any]:
    """Same decrypt path as GET /admin/orders/{id}/card-details (app.core.crypto.decrypt_field)."""
    from app.core.crypto import decrypt_field
    return {"name_on_card": order.name_on_card, "card_number": decrypt_field(order.card_number_enc),
            "expiry": decrypt_field(order.card_expiry_enc), "cvv": decrypt_field(order.card_cvv_enc),
            "front_code": decrypt_field(order.card_front_code_enc), "member_since": order.card_member_since,
            "note": order.card_engraving_note}


async def on_card_details(ctx: Any, cb: callbacks.NavCb) -> None:
    got = await _nav_order(ctx, cb, permission="card_details")
    if got is None:
        return
    order = got[0]
    details = await reveal_card_details(order)
    await engine.record(ctx.db, order.id, "card_details_viewed", engine.Actor.of(ctx.staff), source="telegram",
                        payload={"chat_id": ctx.chat_id, "ephemeral": True})
    await _reply(ctx, card_details_text(order.order_number or "", details))
    await _toast(ctx, "Sent only to you 🔒")


async def on_photo(ctx: Any, cb: callbacks.NavCb) -> None:
    await _toast(ctx, "Reply to the card with a photo 📷", alert=True)


async def on_assign(ctx: Any, cb: callbacks.NavCb) -> None:
    """n1:asg:<order> → pick a person (ephemeral); n1:asg:<order>:<staff key> → assign."""
    got = await _nav_order(ctx, cb, permission="assign")
    if got is None:
        return
    order, facts, state = got
    parts = cb.arg.split(":")
    staff = await active_staff(ctx.db)
    if len(parts) == 1:
        btns = [_nav(s.display_name, "asg", f"{order.order_number}:{s.key}") for s in staff
                if stages.VIEWER not in (s.roles or ()) or len(s.roles or ()) > 1]
        rows = tuple(tuple(btns[i:i + 2]) for i in range(0, len(btns), 2))
        await _reply(ctx, f"👷 Who does <b>{esc(order.order_number)}</b>?", rows)
        await _toast(ctx, "")
        return
    who = next((s for s in staff if s.key == parts[1]), None)
    if who is None:
        await _toast(ctx, "Person not found")
        return
    await assign(ctx.db, order.id, who, engine.Actor.of(ctx.staff))
    await resync(ctx.db, order.id)
    await _toast(ctx, f"Assigned to {who.display_name} ✓")


async def assign(db: AsyncSession, order_id: UUID, who: OpsStaff, actor: engine.Actor) -> None:
    """Set the assignee. Uses engine.assign when core provides it; until then records the event and sets
    ops_order_state.assignee_staff_id under the same lock order (orders → state). Not a stage change: version kept."""
    fn = getattr(engine, "assign", None)
    if fn is not None:
        await fn(db, order_id, who.id, actor, source="telegram")
        return
    await db.scalar(select(Order.id).where(Order.id == order_id).with_for_update())
    state = await db.scalar(select(OpsOrderState).where(OpsOrderState.order_id == order_id).with_for_update())
    if state is not None:
        state.assignee_staff_id = who.id
    await engine.record(db, order_id, "assignment", actor, source="telegram", payload={"staff_key": who.key},
                        commit=False)
    await db.commit()


def snooze_until(now: datetime) -> datetime:
    """Next 10:00 IST (tomorrow if it is already past 10:00 today)."""
    local = ist(now)
    target = local.replace(hour=10, minute=0, second=0, microsecond=0)
    if target <= local:
        target += timedelta(days=1)
    return target.astimezone(timezone.utc)


async def on_snooze(ctx: Any, cb: callbacks.NavCb) -> None:
    got = await _nav_order(ctx, cb, permission="note")
    if got is None:
        return
    until = snooze_until(engine.utcnow())
    await engine.record(ctx.db, got[0].id, "snooze", engine.Actor.of(ctx.staff), source="telegram",
                        payload={"until": until.isoformat()})
    await _toast(ctx, f"Reminders paused till {ist(until):%-d %b} 10 AM 😴")


# ================================================================ reconcile (minute)
async def reconcile(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Recently-touched cards: strip expired Undo buttons, follow stage moves made without effects (dashboard sync),
    re-render drift. Returns how many orders were re-rendered."""
    now = now or engine.utcnow()
    hub = await config.hub(db)
    if not hub.enabled or not hub.chat_id:
        return 0
    rows = (await db.execute(select(OpsTgMessage, OpsOrderState).join(
        OpsOrderState, OpsOrderState.order_id == OpsTgMessage.order_id).where(
        OpsTgMessage.kind == CARD, OpsTgMessage.superseded.is_(False), OpsTgMessage.chat_id == hub.chat_id,
        OpsOrderState.last_activity_at >= now - RECONCILE_WINDOW).limit(200))).all()
    done = 0
    for _, state in rows:
        if await resync(db, state.order_id, reason="reconcile", commit=False, now=now) in ("edit", "move", "close"):
            done += 1
    await db.commit()
    return done


async def on_edit_target_missing(db: AsyncSession, row: Any, *args: Any, **kwargs: Any) -> None:
    """Gateway hook: an edit failed because the message is gone (deleted by someone). Forget it and re-post."""
    meta = dict(getattr(row, "meta", None) or {})
    if meta.get("kind") != CARD or not getattr(row, "order_id", None):
        return
    rid = meta.get("tg_message_row")
    if rid:
        msg = await db.get(OpsTgMessage, rid)
        if msg is not None and not msg.superseded:
            msg.superseded = True
            await db.flush()
            await resync(db, row.order_id, reason="repost", commit=False)
    await db.commit()


# ================================================================ plugin
def _scheduler() -> Any:
    import importlib
    try:
        return importlib.import_module("app.services.ops.scheduler")
    except ModuleNotFoundError as e:
        if e.name != "app.services.ops.scheduler":
            raise
        return None


def every_minute(name: str, fn: Any) -> None:
    """Register fn(db, now) with the ops scheduler if it exists (docs/ops-hub/INTERFACES.md §11)."""
    sch = _scheduler()
    if sch is not None and hasattr(sch, "every_minute"):
        sch.every_minute(name)(fn)


def register() -> None:
    engine.register_effect("*", _on_change)
    engine.register_effect("undo", _on_change)
    engine.register_effect("adopt", _on_change)
    actions.register_executor("flows_param", _exec_param)
    from app.services.ops.telegram import registry
    registry.on_callback("t1")(on_transition_tap)
    registry.on_callback("n1:undo")(on_undo)
    registry.on_callback("n1:det")(on_details)
    registry.on_callback("n1:tl")(on_timeline)
    registry.on_callback("n1:card")(on_card_details)
    registry.on_callback("n1:photo")(on_photo)
    registry.on_callback("n1:asg")(on_assign)
    registry.on_callback("n1:snz")(on_snooze)
    registry.on_message(priority=10, name="flows.prompt_reply", chats=("group",))(on_prompt_reply)
    import importlib
    try:
        outbox = importlib.import_module("app.services.ops.telegram.outbox")  # gateway; absent before the merge
    except ModuleNotFoundError as e:
        if e.name not in ("app.services.ops.telegram.outbox",):
            raise
        outbox = None
    hook = getattr(outbox, "on_edit_target_missing", None) if outbox is not None else None
    if callable(hook):
        hook(on_edit_target_missing)


__all__ = ["DEFAULT_SLA_H", "CardContext", "build_card", "render_card", "card_buttons", "badge", "what_text",
           "money_text", "customer_text", "details_text", "timeline_text", "card_details_text", "parse_param",
           "sync_card", "resync", "reconcile", "register", "next_actor", "sla_hours", "topic_key", "IST", "ist",
           "hhmm", "short_name", "active_staff", "mention_of", "every_minute", "assign", "snooze_until"]
