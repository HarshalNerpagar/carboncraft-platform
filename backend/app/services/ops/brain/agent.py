"""Mira's ops brain in the hub group: understand team messages, photos and questions; propose, never act.

Plugin (engine.PLUGIN_MODULES): ``register()`` adds Telegram handlers through the frozen registry, the proposal
executors (``chain``), the 'a1' proposal-tap handler and the brain-job continuations.

Message flow (free text in the hub group, known staff only):
    parse.parse(text)  ──confident action──►  plan_for(stage) ─► proposal (ops_actions) ─► "Mark CC-… made? [Yes ✅][Different order]"
                       ──question──────────►  deterministic answer from queries (ledger, stage, AWB)
                       ──needs_llm─────────►  intent job (Claude Code worker) ─► same pipeline when it completes
                       ──chit-chat─────────►  silence
At most one bot message per human message, ephemeral to the sender unless the proposal needs another role (then it is
posted once in that role's topic). Flows owns order cards and their buttons; this module only creates proposals.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from html import escape
from typing import Any, Iterable, Mapping, Optional, Protocol, Sequence
from uuid import UUID

import structlog
from sqlalchemy import select

from app.models.ops import OpsAction, OpsStaff
from app.models.ops_brain import OpsBrainJob
from app.services.ops import actions, config, engine, queries, stages
from app.services.ops import memory
from app.services.ops import staff as staff_mod
from app.services.ops.brain import files, parse, prompts, provider, tools
from app.services.ops.stages import DISPATCH, EVERYONE, FOUNDER, PAYMENTS, PRODUCTION, SALES, VIEWER
from app.services.ops.telegram import callbacks, registry

logger = structlog.get_logger(__name__)

ACT_THRESHOLD = 0.75          # parser confidence needed to propose an action
ASK_THRESHOLD = 0.6           # ... to answer a question
PROPOSAL_TTL = timedelta(hours=6)
CHAIN_KIND = "chain"
WORK_ROLES = frozenset({PAYMENTS, PRODUCTION, DISPATCH, SALES})
ROLE_TOPIC = {PAYMENTS: "payments", PRODUCTION: "production", DISPATCH: "dispatch", SALES: "team", FOUNDER: "escalations"}
_ACKS = {"ok", "okay", "okk", "k", "thik", "theek", "ahe", "hai", "done", "ho", "hoy", "haa", "ha", "hmm", "yes", "no",
         "nahi", "nhi", "acha", "accha", "barobar", "thanks", "thank", "you", "ty", "👍", "🙏", "✅", "bro", "bhau", "re"}
_RULE_CUE = re.compile(r"\b(?:from\s+now|henceforth|always|never|only|rule|policy|ya\s*pudhe|yapudhe|aaj\s*pasun|"
                       r"ithun\s+pudhe|aage\s+se|hamesha|kabhi\s+nahi)\b", re.IGNORECASE)


# ---------------------------------------------------------------- planning (pure)
@dataclass(frozen=True)
class Step:
    transition: str
    params: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Plan:
    steps: tuple[Step, ...] = ()
    note: str = ""            # recorded on the order timeline when confirmed / or immediately for note-only plans
    info: str = ""            # a short explanation when nothing can be proposed (HTML-safe text)
    warn: str = ""            # shown under the confirm question (e.g. COD amount differs from the ledger)

    @property
    def transition(self) -> Optional[str]:
        return self.steps[-1].transition if self.steps else None


def _rs(v: Any) -> str:
    try:
        return f"₹{Decimal(str(v)):,.0f}"
    except Exception:
        return str(v)


def plan_for(kind: str, stage: Optional[str], *, balance: Decimal = Decimal("0"), amount: Optional[Decimal] = None,
             service: Optional[str] = None, awb: Optional[str] = None, courier: Optional[str] = None) -> Plan:
    """What an understood message means for an order in `stage` (pure). Steps are proposed; a person confirms."""
    word = stages.STAGE_LABELS.get(stage or "", ("", (stage or "?").upper()))[1]
    if stage is None:
        return Plan(info="not on the hub board yet")
    if stage in ("cancelled",):
        return Plan(info="this order is CANCELLED")
    if kind in ("made", "ship") and stage == "ready_for_production":
        return Plan((Step("start"), Step("made")), note="")
    if kind in ("made", "ship") and stage == "in_production":
        return Plan((Step("made"),))
    if kind == "made":
        if stage in ("made", "awaiting_balance", "ready_to_ship", "label_ready", "packed", "shipped", "delivered"):
            extra = f" · {_rs(balance)} due" if balance > 0 and stage in ("made", "awaiting_balance") else ""
            return Plan(info=f"already {word}{extra} ✓")
        return Plan(info=f"still at {word}")
    if kind == "ship":
        if stage == "awaiting_balance":
            if balance <= 0:
                return Plan((Step("bal_paid"),))
            return Plan(info=f"{_rs(balance)} balance still due on the portal — verify it, or ask for COD")
        if stage == "made":
            return Plan(info="MADE — it moves to dispatch on its own")
        if stage == "ready_to_ship":
            return Plan(info="READY TO SHIP — book it and post the label PDF here")
        if stage == "label_ready":
            return Plan((Step("packed"),))
        if stage == "packed":
            return Plan((Step("shipped"),))
        if stage in ("shipped", "delivered"):
            return Plan(info=f"already {word}" + (f" · AWB {awb}" if awb else ""))
        return Plan(info=f"still at {word}")
    if kind == "cod":
        cod = amount if amount is not None else (balance if balance > 0 else None)
        params = {"cod_amount": str(cod)} if cod is not None else {}
        warn = ""
        if amount is not None and balance > 0 and amount != balance:
            warn = f"⚠️ ledger balance is {_rs(balance)}, not {_rs(amount)}"
        elif amount is not None and balance <= 0:
            warn = "⚠️ ledger shows nothing due"
        if stage == "awaiting_balance":
            return Plan((Step("cod_ok", params),), warn=warn)
        if stage in ("in_production", "ready_for_production") and balance > 0:
            pre = (Step("start"),) if stage == "ready_for_production" else ()
            return Plan(pre + (Step("made"), Step("cod_ok", params)), warn=warn)
        if stage in ("in_production", "ready_for_production"):
            return Plan(((Step("start"),) if stage == "ready_for_production" else ()) + (Step("made"),),
                        warn=warn or "nothing due: ships prepaid")
        return Plan(note=f"COD {_rs(cod)} asked" if cod is not None else "COD asked",
                    info=f"{word} — COD noted on the order")
    if kind == "refund":
        if stage in ("refund_requested",):
            return Plan(info="refund already requested")
        t = stages.get("refund_req")
        if t is not None and stage in t.from_stages:
            return Plan((Step("refund_req"),), note=f"Refund {_rs(amount)} asked" if amount else "Refund asked")
        return Plan(info=f"can't log a refund at {word}")
    if kind == "return":
        if stage in ("shipped", "delivered"):
            return Plan((Step("return"),))
        return Plan(info=f"not shipped yet ({word})")
    if kind == "make":
        if stage == "ready_for_production":
            return Plan((Step("start"),))
        if stage == "design":
            return Plan((Step("design_ok"),))
        if stage == "awaiting_details":
            return Plan((Step("details"),))
        if stage == "in_production":
            return Plan(info="already MAKING ✓")
        return Plan(info=f"at {word}")
    if kind == "pickup":
        return Plan(note="Pickup requested", info="pickup noted 📮")
    if kind == "service":
        label = "DIY (self transfer)" if service == "diy" else "FULL SERVICE"
        return Plan(note=f"Service → {label}", info=f"noted: {label} — change the service type on the dashboard")
    return Plan()


def roles_needed(steps: Sequence[Step]) -> frozenset[str]:
    """Roles that may confirm every step (founder always may)."""
    needed: Optional[set[str]] = None
    for s in steps:
        t = stages.get(s.transition)
        if t is None:
            return frozenset({FOUNDER})
        r = set(WORK_ROLES) if EVERYONE in t.allowed_roles else set(t.allowed_roles)
        needed = r if needed is None else needed & r
    return frozenset((needed or set()) | {FOUNDER})


def can_confirm(staff: Optional[OpsStaff], steps: Sequence[Step]) -> bool:
    if staff is None or not staff.active:
        return False
    held = set(staff.roles or ()) - {VIEWER}
    if FOUNDER in held:
        return True
    return all(stages.role_allowed(held, stages.get(s.transition)) for s in steps if stages.get(s.transition)) and bool(held)


def is_noteworthy(text: str) -> bool:
    words = [w.strip(".,!?").lower() for w in (text or "").split()]
    words = [w for w in words if w]
    if len(words) < 2 or len(" ".join(words)) < 6:
        return False
    if all(w in _ACKS for w in words):
        return False
    return parse.parse(text).rule not in ("chitchat", "empty")


# ---------------------------------------------------------------- output: ctx reply or outbox
class Out(Protocol):
    async def send(self, text: str, *, buttons: Optional[list[list[dict]]] = None, ephemeral: bool = True) -> None: ...

    async def post(self, topic: Optional[str], text: str, *, buttons: Optional[list[list[dict]]] = None,
                   action_id: Optional[str] = None, order_id: Optional[UUID] = None) -> None: ...


class CtxOut:
    """Replies inside a webhook handler (gateway's ctx.reply: ephemeral with DM fallback); posts via the outbox."""

    def __init__(self, ctx: registry.UpdateContext) -> None:
        self.ctx = ctx
        self.sent = 0

    async def send(self, text: str, *, buttons: Optional[list[list[dict]]] = None, ephemeral: bool = True) -> None:
        if self.sent:
            return                                   # one bot message per human message
        self.sent += 1
        await self.ctx.reply(text, buttons=buttons, ephemeral=ephemeral, reply_to=True)

    async def post(self, topic: Optional[str], text: str, *, buttons: Optional[list[list[dict]]] = None,
                   action_id: Optional[str] = None, order_id: Optional[UUID] = None) -> None:
        if self.sent:
            return
        self.sent += 1
        await _post_topic(self.ctx.db, topic, text, buttons=buttons, action_id=action_id, order_id=order_id,
                          reply_to=(self.ctx.message_id if (await _topic_id(self.ctx.db, topic)) == self.ctx.thread_id else None))
        await self.ctx.db.commit()


class OutboxOut:
    """Replies from a continuation (no webhook context): everything goes through ops_outbox."""

    def __init__(self, db: Any, cont: Mapping[str, Any]) -> None:
        self.db, self.cont, self.sent = db, cont, 0

    async def send(self, text: str, *, buttons: Optional[list[list[dict]]] = None, ephemeral: bool = True) -> None:
        if self.sent or not self.cont.get("chat_id"):
            return
        self.sent += 1
        payload: dict[str, Any] = {"text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        if self.cont.get("message_id"):
            payload["reply_parameters"] = {"message_id": self.cont["message_id"], "allow_sending_without_reply": True}
        meta: dict[str, Any] = {"kind": "reply", "source": "brain"}
        if ephemeral and self.cont.get("user_id"):
            payload["ephemeral_message_parameters"] = {"receiver_user_id": self.cont["user_id"]}
            meta["ephemeral_fallback_dm"] = self.cont["user_id"]
        await engine.enqueue_outbox(self.db, "sendMessage", self.cont["chat_id"], payload,
                                    thread_id=self.cont.get("thread_id"), meta=meta,
                                    dedupe_key=f"brain:{self.cont.get('chat_id')}:{self.cont.get('message_id')}")

    async def post(self, topic: Optional[str], text: str, *, buttons: Optional[list[list[dict]]] = None,
                   action_id: Optional[str] = None, order_id: Optional[UUID] = None) -> None:
        if self.sent:
            return
        self.sent += 1
        await _post_topic(self.db, topic, text, buttons=buttons, action_id=action_id, order_id=order_id)


async def _topic_id(db: Any, topic: Optional[str]) -> Optional[int]:
    hub = await config.hub(db)
    return hub.topic(topic) if topic else None


async def _post_topic(db: Any, topic: Optional[str], text: str, *, buttons: Optional[list[list[dict]]] = None,
                      action_id: Optional[str] = None, order_id: Optional[UUID] = None,
                      reply_to: Optional[int] = None) -> Optional[int]:
    """A visible proposal message in a hub topic (registered as kind 'action' by the gateway after sending)."""
    hub = await config.hub(db)
    if hub.chat_id is None:
        return None
    payload: dict[str, Any] = {"text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}
    if reply_to:
        payload["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
    return await engine.enqueue_outbox(db, "sendMessage", hub.chat_id, payload, thread_id=hub.topic(topic) if topic else None,
                                       order_id=order_id, meta={"kind": "action", "action_id": action_id, "order_id":
                                                                str(order_id) if order_id else None},
                                       dedupe_key=f"brain:act:{action_id}" if action_id else None, priority=3)


def _btn(text: str, data: str, style: Optional[str] = None) -> dict[str, Any]:
    b: dict[str, Any] = {"text": text, "callback_data": data}
    if style:
        b["style"] = style
    return b


# ---------------------------------------------------------------- resolving orders
@dataclass(frozen=True)
class Candidate:
    order_id: UUID
    code: str
    name: Optional[str]
    stage: Optional[str]
    live: bool


async def resolve(db: Any, intent: parse.Intent, *, reply_order_id: Optional[UUID] = None,
                  limit: int = 5) -> tuple[list[Candidate], list[str]]:
    """(candidates, refs that matched nothing). Live orders first; the replied-to order wins when no ref is typed."""
    found: dict[UUID, Candidate] = {}
    missing: list[str] = []
    for ref in intent.order_refs:
        hits = await queries.find_orders(db, ref.query, limit=limit)
        if not hits:
            missing.append(ref.raw or ref.value)
        for h in hits:
            found.setdefault(h.order_id, Candidate(h.order_id, h.order_number or "?", h.customer_name, h.stage, h.live))
    if not intent.order_refs and reply_order_id is not None:
        b = await queries.facts_for(db, reply_order_id)
        if b is not None:
            order, f, state = b
            found[reply_order_id] = Candidate(reply_order_id, f.order_number or "?", f.customer_name,
                                              state.stage if state else None, bool(state.live) if state else False)
    cands = list(found.values())
    live = [c for c in cands if c.live]
    return (live or cands), missing


# ---------------------------------------------------------------- the pipeline
async def handle_intent(db: Any, intent: parse.Intent, *, staff: OpsStaff, out: Out,
                        reply_order_id: Optional[UUID] = None, text: str = "",
                        allow_llm: bool = True, cont: Optional[Mapping[str, Any]] = None) -> bool:
    """Act on an understood message. Returns True when the message was handled (a reply/proposal went out)."""
    lang = intent.lang
    if intent.kind in parse.QUESTIONS:
        return await answer(db, intent, staff=staff, out=out, reply_order_id=reply_order_id, text=text,
                            allow_llm=allow_llm, cont=cont)
    if not intent.actionable:
        return False
    cands, missing = await resolve(db, intent, reply_order_id=reply_order_id)
    if not cands:
        if missing and intent.confidence >= ACT_THRESHOLD:
            await out.send(prompts.t("not_found", lang, q=escape(", ".join(missing[:2]))))
            return True
        return False
    live = [c for c in cands if c.live]
    if not live:
        c = cands[0]
        await out.send(f"<b>{escape(c.code)}</b>: {escape(plan_for(intent.kind, None).info)}")
        return True
    plans = []
    for c in live[:4]:
        got = await queries.facts_for(db, c.order_id)
        if got is None:
            continue
        _, f, state = got
        flags = dict(state.flags or {}) if state is not None else {}
        p = plan_for(intent.kind, c.stage, balance=f.balance, amount=intent.amount, service=intent.service,
                     awb=flags.get("awb") or f.tracking_number, courier=intent.courier)
        plans.append((c, p, state.version if state is not None else None, f))
    if len(plans) == 1:
        c, p, version, f = plans[0]
        if p.steps:
            return await propose(db, c, p, staff=staff, out=out, lang=lang, version=version, text=text)
        if p.note:
            await memory.add_note(db, c.order_id, p.note + (f" — “{text[:200]}”" if text else ""), staff, commit=True)
        await out.send(f"<b>{escape(c.code)}</b>: {escape(p.info or 'noted')}")
        return True
    actionable = [(c, p, v, f) for c, p, v, f in plans if p.steps]
    if not actionable:
        lines = [f"• <b>{escape(c.code)}</b> · {escape(c.name or '')}: {escape(p.info or '')}" for c, p, _, _ in plans]
        await out.send("\n".join(lines))
        return True
    return await ask_which(db, actionable, staff=staff, out=out, lang=lang, text=text)


async def _pending_same(db: Any, order_id: UUID, transition: str) -> Optional[OpsAction]:
    for a in await actions.pending_for(db, order_id=order_id):
        p = a.params or {}
        last = (p.get("chain") or [{}])[-1].get("transition") if a.kind == CHAIN_KIND else p.get("transition")
        if last == transition:
            return a
    return None


def _proposal_params(plan: Plan, version: Optional[int], *, lang: str, text: str, group: Optional[str] = None,
                     alts: Iterable[str] = ()) -> tuple[str, dict[str, Any]]:
    base: dict[str, Any] = {"expected_version": version, "source": "telegram", "lang": lang,
                            "said": (text or "")[:300], "alts": list(alts)[:4]}
    if plan.note:
        base["note"] = plan.note
    if plan.warn:
        base["warn"] = plan.warn
    if group:
        base["group"] = group
    if len(plan.steps) == 1:
        s = plan.steps[0]
        return "transition", {**base, "transition": s.transition, "params": dict(s.params)}
    return CHAIN_KIND, {**base, "chain": [{"transition": s.transition, "params": dict(s.params)} for s in plan.steps]}


def confirm_text(code: str, plan: Plan, lang: str, *, name: Optional[str] = None) -> str:
    verb = prompts.verb(plan.transition or "", lang)
    if len(plan.steps) > 1 and plan.steps[0].transition == "start" and plan.transition == "made":
        verb = prompts.verb("made", lang)
    if plan.transition == "cod_ok":
        cod = plan.steps[-1].params.get("cod_amount")
        verb = prompts.verb("cod_ok", lang) + (f" {_rs(cod)}" if cod else "")
        if len(plan.steps) > 1:
            verb = prompts.verb("made", lang) + " + " + verb
    text = prompts.t("confirm", lang, verb=escape(verb), code=escape(code))
    if name:
        text += f"\n{escape(name)}"
    if plan.warn:
        text += f"\n{escape(plan.warn)}"
    return text


async def propose(db: Any, c: Candidate, plan: Plan, *, staff: OpsStaff, out: Out, lang: str,
                  version: Optional[int], text: str = "") -> bool:
    """One proposal for one order. Ephemeral confirm to the sender if they may do it, else posted to the topic of
    the role that may (with an @-free line saying who asked)."""
    dup = await _pending_same(db, c.order_id, plan.transition or "")
    if dup is not None:
        await out.send(prompts.t("already", lang))
        return True
    kind, params = _proposal_params(plan, version, lang=lang, text=text)
    needed = roles_needed(plan.steps)
    act = await actions.create(db, kind, order_id=c.order_id, params=params, proposed_by="mira",
                               allowed_roles=sorted(needed), ttl=PROPOSAL_TTL, commit=True)
    question = confirm_text(c.code, plan, lang, name=c.name)
    if can_confirm(staff, plan.steps):
        await out.send(question, buttons=[[_btn("Yes ✅", callbacks.encode_action(act.id, "yes"), "success"),
                                           _btn("Different order", callbacks.encode_action(act.id, "alt"))]])
        return True
    role = next((r for r in (PAYMENTS, DISPATCH, PRODUCTION, SALES) if r in needed), FOUNDER)
    asker = escape(staff.display_name if staff else "team")
    await out.post(ROLE_TOPIC.get(role, "team"), f"{question}\n<i>asked by {asker}</i>",
                   buttons=[[_btn("Yes ✅", callbacks.encode_action(act.id, "yes"), "success"),
                             _btn("No", callbacks.encode_action(act.id, "no"), "danger")]],
                   action_id=act.id, order_id=c.order_id)
    return True


async def ask_which(db: Any, plans: list[tuple[Candidate, Plan, Optional[int], Any]], *, staff: OpsStaff, out: Out,
                    lang: str, text: str = "") -> bool:
    """2+ live orders for the same phone: one proposal per order (same group); the tap picks and confirms."""
    group = actions.new_action_id()
    rows: list[list[dict]] = []
    first: Optional[OpsAction] = None
    for c, p, version, _ in plans[:4]:
        kind, params = _proposal_params(p, version, lang=lang, text=text, group=group)
        act = await actions.create(db, kind, order_id=c.order_id, params=params, proposed_by="mira",
                                   allowed_roles=sorted(roles_needed(p.steps)), ttl=PROPOSAL_TTL, commit=False)
        first = first or act
        word = stages.STAGE_LABELS.get(c.stage or "", ("", ""))[1]
        label = f"{c.code} · {(c.name or '').split(' ')[0][:12]} · {word}".strip(" ·")
        rows.append([_btn(label[:60], callbacks.encode_action(act.id, "yes"))])
    await db.commit()
    if first is not None:
        rows.append([_btn("✖ None", callbacks.encode_action(first.id, "no"))])
    verb = prompts.verb(plans[0][1].transition or "", lang)
    await out.send(f"{escape(prompts.t('which', lang))} <i>({escape(verb)})</i>", buttons=rows)
    return True


# ---------------------------------------------------------------- questions
async def answer(db: Any, intent: parse.Intent, *, staff: OpsStaff, out: Out, reply_order_id: Optional[UUID] = None,
                 text: str = "", allow_llm: bool = True, cont: Optional[Mapping[str, Any]] = None) -> bool:
    lang = intent.lang
    if intent.kind == "stats_q":
        counts = await queries.counts_by_stage(db)
        today = await tools.made_today(db, since=provider.ist_day_start())
        await out.send(tools.render_counts(counts, today))
        return True
    if intent.kind == "asset_q":
        return await ask_llm(db, "answer", text=text, intent=intent, staff=staff, cont=cont) if allow_llm else False
    if intent.confidence < ASK_THRESHOLD and reply_order_id is None:
        return False
    cands, missing = await resolve(db, intent, reply_order_id=reply_order_id)
    if not cands:
        if missing:
            await out.send(prompts.t("not_found", lang, q=escape(", ".join(missing[:2]))))
            return True
        return False
    briefs = [b for b in [await tools.order_brief(db, c.order_id) for c in cands[:3]] if b]
    if intent.kind in ("payment_q", "balance_q"):
        body = "\n".join(tools.render_payment(b, lang) for b in briefs)
    elif intent.kind == "tracking":
        parts = []
        for b in briefs:
            if b.get("awb"):
                parts.append(f"🚚 <b>{escape(b['code'] or '?')}</b> · AWB <code>{escape(str(b['awb']))}</code>"
                             + (f" · {escape(str(b['courier']))}" if b.get("courier") else "")
                             + f" · {b.get('stage_emoji', '')} {escape(b.get('stage_word') or '')}")
            else:
                parts.append(f"<b>{escape(b['code'] or '?')}</b>: no AWB yet · {b.get('stage_emoji', '')} "
                             f"{escape(b.get('stage_word') or '')}")
        body = "\n".join(parts)
    else:
        body = "\n\n".join(tools.render_brief(b) for b in briefs)
    if len(cands) > 3:
        body += f"\n+{len(cands) - 3} more — /find {escape(intent.order_refs[0].value) if intent.order_refs else ''}"
    await out.send(body)
    return True


async def ask_llm(db: Any, kind: str, *, text: str, intent: Optional[parse.Intent], staff: OpsStaff,
                  cont: Optional[Mapping[str, Any]] = None, order_ids: Iterable[UUID] = ()) -> bool:
    """Queue a brain job whose continuation replies later. Returns True if queued (the message counts as handled)."""
    if cont is None:
        return False
    settings = await provider.brain_settings(db)
    if not settings.get("enabled"):
        return False
    lang = intent.lang if intent else parse.detect_lang(text)
    masked = _mask_phones(text)
    if kind == "intent":
        refs = [{"ref": r.value[-4:] if r.kind == "phone" else r.value, "kind": r.kind} for r in (intent.order_refs if intent else ())]
        job_input = {"message": masked[:800], "refs": [r["ref"] for r in refs], "replying_to_order": bool(cont.get("reply_order_id")),
                     "writer_roles": list(staff.roles or ())}
        model = settings.get("intent_model")
    elif kind == "answer":
        if not settings.get("answer_llm", True):
            return False
        facts = await tools.gather_answer_context(db, question=masked, lang=lang, order_ids=order_ids)
        job_input = {"question": masked[:500], "lang": lang, "facts": facts}
        model = settings.get("answer_model")
    elif kind == "rule_extract":
        job_input = {"message": masked[:800], "writer": staff.display_name, "playbook": await tools.playbook(db)}
        model = settings.get("intent_model")
    else:
        return False
    try:
        await provider.get_provider().submit(db, kind, job_input, model=str(model or ""),
                                             continuation={**cont, "type": kind, "lang": lang, "text": text[:800]})
    except provider.BrainUnavailable as e:
        logger.info("ops brain: not queued", kind=kind, reason=e.reason)
        return False
    return True


def _mask_phones(text: str) -> str:
    """Model input never carries a full phone: '+91 98765 43210' -> '[phone …3210]'."""
    t = parse.normalise(text)
    for s in sorted(parse._phone_spans(t), key=lambda s: -s.start):
        t = t[:s.start] + f"[phone …{s.value[-4:]}]" + t[s.end:]
    return t


# ---------------------------------------------------------------- Telegram handlers
def _context(ctx: registry.UpdateContext, reply_order_id: Optional[UUID] = None) -> dict[str, Any]:
    return {"chat_id": ctx.chat_id, "thread_id": ctx.thread_id, "message_id": ctx.message_id,
            "user_id": ctx.user.id if ctx.user else None, "staff_id": str(ctx.staff.id) if ctx.staff else None,
            "reply_order_id": str(reply_order_id) if reply_order_id else None}


def _message(ctx: registry.UpdateContext) -> dict[str, Any]:
    return (ctx.update or {}).get("message") or {}


async def on_text(ctx: registry.UpdateContext) -> bool:
    """Free text in the hub group (priority 50)."""
    if ctx.kind != "message" or ctx.staff is None or not ctx.is_hub_group:
        return False
    msg = _message(ctx)
    if files.media_of(msg) or msg.get("forward_origin") or (msg.get("from") or {}).get("is_bot"):
        return False
    text = (ctx.text or "").strip()
    if not text or text.startswith("/"):
        return False
    db = ctx.db
    bcfg = await config.brain(db)
    if not bcfg.parser_enabled:
        return False
    reply_order_id = await files.order_for_message(db, ctx.chat_id, ctx.reply_to_message_id)
    intent = parse.parse(text, has_reply_context=reply_order_id is not None)
    out = CtxOut(ctx)
    cont = _context(ctx, reply_order_id)
    await _maybe_rule(ctx, text, cont)
    if intent.kind == "none":
        if reply_order_id is not None and is_noteworthy(text) and staff_mod.can(ctx.staff, "note"):
            await memory.add_note(db, reply_order_id, text, ctx.staff, source_ref=f"tg:{ctx.chat_id}:{ctx.message_id}")
            code = (await queries.facts_for(db, reply_order_id))[1].order_number or "?"
            await out.send(prompts.t("noted", intent.lang, code=escape(code)))
            return True
        if intent.needs_llm:
            return await ask_llm(db, "intent", text=text, intent=intent, staff=ctx.staff, cont=cont)
        return False
    threshold = ACT_THRESHOLD if intent.actionable else ASK_THRESHOLD
    if intent.confidence < threshold and reply_order_id is None and intent.kind not in ("stats_q", "asset_q"):
        return False
    return await handle_intent(db, intent, staff=ctx.staff, out=out, reply_order_id=reply_order_id, text=text, cont=cont)


async def _maybe_rule(ctx: registry.UpdateContext, text: str, cont: Mapping[str, Any]) -> None:
    """Founder / payments (Kaka) policy-like messages -> a rule_extract job (flag brain.rule_extract). The result,
    if any, goes to the founder's DM; it never adds a group message."""
    roles = set(ctx.staff.roles or ())
    if not (roles & {FOUNDER, PAYMENTS}) or not _RULE_CUE.search(text) or len(text.split()) < 4:
        return
    settings = await provider.brain_settings(ctx.db)
    if settings.get("enabled") and settings.get("rule_extract"):
        await ask_llm(ctx.db, "rule_extract", text=text, intent=None, staff=ctx.staff, cont=dict(cont))


async def on_media(ctx: registry.UpdateContext) -> bool:
    """Photos / documents in the hub group (priority 40)."""
    if ctx.kind != "message" or ctx.staff is None or not ctx.is_hub_group:
        return False
    msg = _message(ctx)
    info = files.media_of(msg)
    if info is None or (msg.get("from") or {}).get("is_bot"):
        return False
    db = ctx.db
    if not (await config.brain(db)).parser_enabled or not staff_mod.can(ctx.staff, "file"):
        return False
    caption = (ctx.text or "").strip()
    lang = parse.detect_lang(caption)
    out = CtxOut(ctx)
    reply_order_id = await files.order_for_message(db, ctx.chat_id, ctx.reply_to_message_id)
    awb = files.awb_for(info, caption)
    order_ids: list[UUID] = [reply_order_id] if reply_order_id else []
    if not order_ids and caption:
        intent = parse.parse(caption)
        cands, _ = await resolve(db, intent)
        order_ids = [c.order_id for c in cands]
    if not order_ids and awb:
        order_ids = await files.orders_by_awb(db, awb)
    stage = None
    if len(order_ids) == 1:
        st = await queries.get_state(db, order_ids[0])
        stage = st.stage if st else None
    kind = files.classify(info, caption, stage)
    if not order_ids and await _in_team_chat(ctx):
        return False                                     # banter photos in 💬 Team chat: never ask "which order?"
    if len(order_ids) != 1:
        row, _ = await files.store(db, info, kind, order_id=None, staff=ctx.staff, caption=caption, awb=awb)
        await _defer_fetch(ctx, row.id)
        cands = await files.candidates_for(db, kind)
        if not cands and len(order_ids) < 2:
            return True                                  # stored, nothing sensible to ask
        rows = []
        pool = order_ids[:4] if order_ids else cands
        for oid in pool[:4]:
            got = await queries.facts_for(db, oid)
            if got is None:
                continue
            code = got[1].order_number or "?"
            name = (got[1].customer_name or "").split(" ")[0][:12]
            data = callbacks.encode_nav("fat", f"{row.id.hex}:{code}")
            rows.append([_btn(f"{code} · {name}".strip(" ·")[:60], data)])
        rows.append([_btn("✖ Not an order", callbacks.encode_nav("fat", f"{row.id.hex}:-"))])
        await out.send(prompts.t("file_which", lang), buttons=rows)
        return True
    order_id = order_ids[0]
    row, created = await files.store(db, info, kind, order_id=order_id, staff=ctx.staff, caption=caption, awb=awb)
    await _defer_fetch(ctx, row.id)
    return await _after_attach(db, row, order_id, staff=ctx.staff, out=out, lang=lang, awb=awb, caption=caption,
                               replied=reply_order_id is not None)


async def _in_team_chat(ctx: registry.UpdateContext) -> bool:
    if ctx.topic_key:
        return ctx.topic_key == "team"
    team = (await config.hub(ctx.db)).topic("team")
    return team is not None and ctx.thread_id == team


async def _after_attach(db: Any, row: Any, order_id: UUID, *, staff: OpsStaff, out: Out, lang: str,
                        awb: Optional[str], caption: str = "", replied: bool = False) -> bool:
    got = await queries.facts_for(db, order_id)
    if got is None:
        return True
    _, f, state = got
    code = f.order_number or "?"
    cand = Candidate(order_id, code, f.customer_name, state.stage if state else None, bool(state and state.live))
    if state is not None and state.live:
        plan: Optional[Plan] = None
        if row.kind == "label_pdf" and awb and state.stage == "ready_to_ship":
            plan = Plan((Step("book", {"awb": awb}),))
        elif row.kind == "proof_photo" and state.stage in ("in_production", "ready_for_production") and (
                replied or parse.parse(caption).kind in ("made", "ship")):
            photo = {"photo_file_id": row.tg_file_id}
            plan = Plan((Step("start"), Step("made", photo)) if state.stage == "ready_for_production" else (Step("made", photo),))
        if plan is not None:
            return await propose(db, cand, plan, staff=staff, out=out, lang=lang, version=state.version, text=caption)
    extra = ""
    if row.kind == "payment_screenshot":
        extra = " · Payments: verify on the portal"
    elif row.kind == "label_pdf" and awb:
        extra = f" · AWB <code>{escape(awb)}</code>"
    await out.send(prompts.t("attached", lang, code=escape(code)) + extra)
    return True


async def _defer_fetch(ctx: registry.UpdateContext, file_row_id: UUID) -> None:
    """Fetch the bytes outside the webhook (arq). Without a defer hook, the minute sweep fetches them."""
    if ctx.defer is None:
        return
    try:
        await ctx.defer("ops_brain_fetch_file", file_row_id=str(file_row_id))
    except Exception as e:
        logger.info("ops brain: file fetch not deferred", error=type(e).__name__)


# ---------------------------------------------------------------- callbacks
async def on_action_tap(ctx: registry.UpdateContext, cb: callbacks.ActionCb) -> None:
    """a1:<id>:<yes|no|alt> for every proposal (transition, chain, playbook_rule, and kinds others register)."""
    db = ctx.db
    if ctx.staff is None:
        await ctx.toast("Join the team first: ask the founder for the invite link", alert=True)
        return
    act = await db.get(OpsAction, cb.action_id)
    if act is None:
        await ctx.toast("This request no longer exists")
        return
    if cb.choice == "alt":
        await _different_order(ctx, act)
        return
    group = (act.params or {}).get("group")
    kind = act.kind
    d = await actions.decide(db, act.id, ctx.staff, cb.choice)
    msg = d.message
    if d.ok and cb.choice == "no" and kind == memory.RULE_KIND and d.action is not None:
        await memory.reject_rule_memory(db, d.action)
        await db.commit()
    if group and d.ok:
        await _close_group(db, group, keep=act.id if cb.choice == "yes" else None, staff=ctx.staff)
    if d.ok and cb.choice == "yes" and d.code in ("executed", "confirmed"):
        await _edit_posted(ctx, act.id, f"✅ {escape(msg)} · {escape(ctx.staff.display_name)}")
    elif d.ok and cb.choice == "no":
        await _edit_posted(ctx, act.id, f"✖ Declined · {escape(ctx.staff.display_name)}")
    await ctx.toast(msg[:200], alert=not d.ok and d.code in ("forbidden", "failed"))


async def _close_group(db: Any, group: str, *, keep: Optional[str], staff: OpsStaff) -> None:
    """Close the sibling proposals of a 'Which one?' question once one was picked (or None tapped)."""
    from datetime import datetime, timezone
    from sqlalchemy import update
    q = update(OpsAction).where(OpsAction.status == "pending", OpsAction.params["group"].astext == group)
    if keep:
        q = q.where(OpsAction.id != keep)
    await db.execute(q.values(status="rejected", decided_by_staff_id=staff.id, decided_at=datetime.now(timezone.utc),
                              result={"closed_by": "sibling picked" if keep else "none tapped"}))
    await db.commit()


async def _edit_posted(ctx: registry.UpdateContext, action_id: str, text: str) -> None:
    """Visible topic proposals (registered by the gateway as kind 'action') are edited into a one-line outcome."""
    from app.models.ops import OpsTgMessage
    db = ctx.db
    rows = await db.scalars(select(OpsTgMessage).where(OpsTgMessage.action_id == action_id))
    for m in list(rows.all()):
        await engine.enqueue_outbox(db, "editMessageText", m.chat_id,
                                    {"message_id": m.message_id, "text": text, "parse_mode": "HTML",
                                     "reply_markup": {"inline_keyboard": []}},
                                    thread_id=m.thread_id, meta={"kind": "action_outcome", "action_id": action_id},
                                    dedupe_key=f"brain:act-done:{action_id}:{m.message_id}", priority=2)
    await db.commit()


async def _different_order(ctx: registry.UpdateContext, act: OpsAction) -> None:
    """'Different order': show the same customer's other live orders (same plan), as one-tap proposals."""
    db = ctx.db
    p = dict(act.params or {})
    if act.status != "pending" or act.order_id is None:
        await ctx.toast("This request is already closed")
        return
    got = await queries.facts_for(db, act.order_id)
    phone = got[1].phone if got else None
    others = [h for h in (await queries.find_orders(db, phone or "", live_only=True, limit=5) if phone else [])
              if h.order_id != act.order_id]
    if not others:
        await ctx.toast("No other live order for this number — use /where <code>")
        return
    steps = tuple(Step(s["transition"], s.get("params") or {}) for s in (p.get("chain") or [{"transition": p.get("transition"),
                                                                                              "params": p.get("params")}]))
    kind_word = steps[-1].transition
    intent_kind = {"made": "made", "cod_ok": "cod", "bal_paid": "ship", "packed": "ship", "shipped": "ship",
                   "refund_req": "refund", "return": "return", "start": "make", "design_ok": "make",
                   "details": "make", "book": "ship"}.get(kind_word, "made")
    plans = []
    for h in others[:3]:
        f = await queries.facts_for(db, h.order_id)
        if f is None:
            continue
        _, facts, state = f
        amount = None
        if intent_kind == "cod" and steps[-1].params.get("cod_amount"):
            amount = Decimal(str(steps[-1].params["cod_amount"]))
        pl = plan_for(intent_kind, h.stage, balance=facts.balance, amount=amount)
        if pl.steps:
            plans.append((Candidate(h.order_id, h.order_number or "?", h.customer_name, h.stage, True), pl,
                          state.version if state else None, facts))
    await actions.decide(db, act.id, ctx.staff, "no")
    if not plans:
        await ctx.toast("The other orders of this number are not at a step for this")
        return
    await ask_which(db, plans, staff=ctx.staff, out=CtxOut(ctx), lang=p.get("lang") or "en", text=p.get("said") or "")
    await ctx.toast("Pick the right order")


async def on_file_pick(ctx: registry.UpdateContext, cb: callbacks.NavCb) -> None:
    """n1:fat:<file hex>:<order code | ->: attach an unattached file to the picked order."""
    db = ctx.db
    try:
        fhex, code = cb.arg.split(":", 1)
        file_id = UUID(hex=fhex)
    except ValueError:
        await ctx.toast("Old button")
        return
    if code == "-":
        await ctx.toast("OK, not attached")
        return
    order = await queries.order_by_number(db, code)
    if order is None:
        await ctx.toast("Order not found")
        return
    cbq = (ctx.update or {}).get("callback_query") or {}
    orig = ((cbq.get("message") or {}).get("reply_to_message")) or {}
    info = files.media_of(orig)
    awb = files.awb_for(info, orig.get("caption") or "") if info else None
    row = await files.attach(db, file_id, order.id, ctx.staff, awb=awb)
    if row is None:
        await ctx.toast("Already attached ✓")
        return
    await ctx.toast(f"📎 Attached to {code}")
    if row.kind == "label_pdf" and awb:
        state = await queries.get_state(db, order.id)
        if state is not None and state.live and state.stage == "ready_to_ship":
            f = await queries.facts_for(db, order.id)
            cand = Candidate(order.id, code, f[1].customer_name if f else None, state.stage, True)
            await propose(db, cand, Plan((Step("book", {"awb": awb}),)), staff=ctx.staff, out=CtxOut(ctx), lang="en",
                          version=state.version)


async def on_rule_retire(ctx: registry.UpdateContext, cb: callbacks.NavCb) -> None:
    """n1:rret:<memory hex>: founder retires a playbook rule."""
    try:
        mem_id = UUID(hex=cb.arg)
    except ValueError:
        await ctx.toast("Old button")
        return
    ok = await memory.retire_rule(ctx.db, mem_id, ctx.staff) if ctx.staff else False
    await ctx.toast("Rule retired ✓" if ok else "Only the founder can retire rules (or it is already retired)")


# ---------------------------------------------------------------- commands
async def cmd_where(ctx: registry.UpdateContext) -> None:
    q = (ctx.args or "").strip()
    db = ctx.db
    if not q and ctx.reply_to_message_id:
        oid = await files.order_for_message(db, ctx.chat_id, ctx.reply_to_message_id)
        b = await tools.order_brief(db, oid) if oid else None
        await ctx.reply(tools.render_brief(b) if b else "Reply to an order card, or /where <phone | code | name>",
                        ephemeral=True)
        return
    if not q:
        await ctx.reply("/where <phone | CC-code | name>", ephemeral=True)
        return
    briefs = await tools.find(db, q, limit=4)
    if not briefs:
        await ctx.reply(prompts.t("not_found", parse.detect_lang(q), q=escape(q[:40])), ephemeral=True)
        return
    await ctx.reply("\n\n".join(tools.render_brief(b) for b in briefs[:3]) +
                    (f"\n+{len(briefs) - 3} more — /find {escape(q[:40])}" if len(briefs) > 3 else ""), ephemeral=True)


async def cmd_find(ctx: registry.UpdateContext) -> None:
    q = (ctx.args or "").strip()
    if not q:
        await ctx.reply("/find <phone | CC-code | name>", ephemeral=True)
        return
    briefs = await tools.find(ctx.db, q, limit=8)
    if not briefs:
        await ctx.reply(prompts.t("not_found", parse.detect_lang(q), q=escape(q[:40])), ephemeral=True)
        return
    lines = [f"{b['stage_emoji'] or '•'} <b>{escape(b['code'] or '?')}</b> · {escape(b['stage_word'] or '')} · "
             f"{escape((b['customer'] or '')[:20])} · {tools._rs(b['balance'], b['currency'])} due" for b in briefs]
    await ctx.reply("\n".join(lines), ephemeral=True)


async def cmd_mytasks(ctx: registry.UpdateContext) -> None:
    if ctx.staff is None:
        await ctx.reply("Join the team first: ask the founder for the invite link", ephemeral=True)
        return
    items = await tools.staff_tasks(ctx.db, ctx.staff)
    lang = ctx.staff.lang if ctx.staff.lang in ("en", "mr", "hi") else "en"
    await ctx.reply(tools.render_tasks(items) if items else prompts.t("no_tasks", lang), ephemeral=True)


async def cmd_note(ctx: registry.UpdateContext) -> None:
    """/note <code|phone> <text>, or reply to a card with /note <text>."""
    db, args = ctx.db, (ctx.args or "").strip()
    text_only = args
    intent = parse.parse(args)
    order_id: Optional[UUID] = None
    if intent.order_refs:
        cands, _ = await resolve(db, parse.Intent("note", intent.order_refs[:1]))
        if len(cands) > 1:
            await ctx.reply("That number has several live orders — use the order code: /note CC-xxxx-xxxx …", ephemeral=True)
            return
        order_id = cands[0].order_id if cands else None
        ref = intent.order_refs[0].raw
        text_only = args.replace(ref, "", 1).strip() if ref else args
    elif ctx.reply_to_message_id:
        order_id = await files.order_for_message(db, ctx.chat_id, ctx.reply_to_message_id)
    if order_id is None or not text_only:
        await ctx.reply("/note <CC-code | phone> <text> — or reply to an order card with /note <text>", ephemeral=True)
        return
    await memory.add_note(db, order_id, text_only, ctx.staff, source_ref=f"tg:{ctx.chat_id}:{ctx.message_id}")
    code = (await queries.facts_for(db, order_id))[1].order_number or "?"
    await ctx.reply(prompts.t("noted", parse.detect_lang(text_only), code=escape(code)), ephemeral=True)


async def cmd_rule(ctx: registry.UpdateContext) -> None:
    """/rule <text> (founder): propose a playbook rule; one tap adds it."""
    text = (ctx.args or "").strip()
    if not text:
        await ctx.reply("/rule <one general sentence, e.g. international orders are self transfer only>", ephemeral=True)
        return
    try:
        prop = await memory.propose_rule(ctx.db, text, source="founder", proposer=ctx.staff)
    except memory.RuleRejected as e:
        await ctx.reply("Not added: " + memory.REJECT_COPY.get(e.reason, e.reason), ephemeral=True)
        return
    await ctx.reply(rule_card_text(prop.memory.text), ephemeral=True, buttons=rule_buttons(prop.action.id))


async def cmd_rules(ctx: registry.UpdateContext) -> None:
    rules = await memory.active_rules(ctx.db)
    if not rules:
        await ctx.reply("The playbook is empty. Add one: /rule <text>", ephemeral=True)
        return
    founder = bool(ctx.staff and FOUNDER in (ctx.staff.roles or ()))
    lines = [f"{i}. {escape(r.text)}" for i, r in enumerate(rules[:20], 1)]
    buttons = [[_btn(f"Retire {i}", callbacks.encode_nav("rret", r.id.hex), "danger")] for i, r in enumerate(rules[:8], 1)] if founder else None
    await ctx.reply("📘 <b>Playbook</b>\n" + "\n".join(lines), ephemeral=True, buttons=buttons)


async def cmd_brain(ctx: registry.UpdateContext) -> None:
    s = await provider.status(ctx.db)
    r = s["runner"]
    state = "🟢 online" if r.get("online") and not r.get("paused") else ("⏸️ paused: " + str(r.get("state")) if r.get("online") else "⚪ offline")
    t = s["today"]
    await ctx.reply(f"🧠 <b>Ops brain</b> · {'ON' if s['enabled'] else 'OFF'} · worker {escape(state)}\n"
                    f"Today: {t['calls']} calls · ${t['cost_usd']:.2f} list-price · queue {s['queued']}\n"
                    f"Models: {escape(s['intent_model'])} / {escape(s['answer_model'])} · cap {s['daily_call_cap']} calls",
                    ephemeral=True)


def rule_card_text(text: str) -> str:
    return f"📘 <b>Add to the playbook?</b>\n“{escape(text)}”"


def rule_buttons(action_id: str) -> list[list[dict]]:
    return [[_btn("✅ Add", callbacks.encode_action(action_id, "yes"), "success"),
             _btn("✖ No", callbacks.encode_action(action_id, "no"), "danger")]]


# ---------------------------------------------------------------- continuations (worker results)
_CONF = {"high": 0.9, "medium": 0.75, "low": 0.3}


def intent_from_result(result: Mapping[str, Any], *, message: str, lang: str) -> parse.Intent:
    """Turn a validated intent-job result into an Intent, keeping only references and amounts the writer typed."""
    typed = parse.parse(message)
    refs = typed.order_refs
    ref = re.sub(r"[^\w\-]", "", str(result.get("order_ref") or ""))
    if ref:
        picked = tuple(r for r in refs if r.value.endswith(ref) or r.value == ref)
        refs = picked or refs
    amount = None
    if int(result.get("amount") or 0) > 0:
        a = Decimal(int(result["amount"]))
        typed_numbers = tools.numbers_in(message)
        amount = a if str(int(a)) in typed_numbers else None       # never an amount the writer did not type
    svc = result.get("service") if result.get("service") in ("diy", "full_service") else None
    return parse.Intent(str(result.get("kind") or "none"), refs, amount, _CONF.get(str(result.get("confidence")), 0.3),
                        False, service=svc, lang=str(result.get("lang") or lang), is_question=typed.is_question,
                        rule="llm", courier=typed.courier)


async def _staff_for(db: Any, cont: Mapping[str, Any]) -> Optional[OpsStaff]:
    sid = cont.get("staff_id")
    if not sid:
        return None
    s = await db.get(OpsStaff, UUID(str(sid)))
    return s if s is not None and s.active else None


async def on_intent_done(db: Any, job: OpsBrainJob) -> None:
    cont = dict(job.continuation or {})
    staff = await _staff_for(db, cont)
    if staff is None or not isinstance(job.result, dict):
        return
    original = _original_text(job)
    intent = intent_from_result(job.result, message=original, lang=cont.get("lang") or "en")
    if intent.kind == "none" or intent.confidence < ACT_THRESHOLD:
        return
    reply_order_id = UUID(cont["reply_order_id"]) if cont.get("reply_order_id") else None
    if not intent.order_refs and reply_order_id is None and intent.kind not in ("stats_q", "asset_q"):
        return
    await handle_intent(db, intent, staff=staff, out=OutboxOut(db, cont), reply_order_id=reply_order_id,
                        text=original, allow_llm=intent.kind == "asset_q", cont=cont)


def _original_text(job: OpsBrainJob) -> str:
    # the job input carries masked phones; the continuation context keeps the raw text out of the model's reach
    return str((job.continuation or {}).get("text") or (job.input or {}).get("message") or "")


async def on_answer_done(db: Any, job: OpsBrainJob) -> None:
    cont = dict(job.continuation or {})
    res = job.result or {}
    if res.get("unknown") or res.get("confidence") == "low" or not str(res.get("answer") or "").strip():
        return
    answer_text = str(res["answer"]).strip()
    bad = tools.ungrounded_numbers(answer_text, (job.input or {}).get("facts") or {})
    if bad:
        logger.info("ops brain: answer dropped (ungrounded numbers)", job_id=str(job.id), count=len(bad))
        return
    await OutboxOut(db, cont).send("💬 " + escape(answer_text[:700]))


async def on_rule_done(db: Any, job: OpsBrainJob) -> None:
    res = job.result or {}
    if not res.get("is_rule") or res.get("confidence") == "low" or not str(res.get("rule") or "").strip():
        return
    proposer = await _staff_for(db, job.continuation or {})
    try:
        prop = await memory.propose_rule(db, str(res["rule"]), source="mira", proposer=proposer,
                                         source_ref=f"job:{job.id}", applies_to=str(res.get("applies_to") or "ops"),
                                         commit=False)
    except memory.RuleRejected as e:
        logger.info("ops brain: rule not proposed", reason=e.reason)
        return
    founders = await db.scalars(select(OpsStaff).where(OpsStaff.active.is_(True), OpsStaff.telegram_user_id.is_not(None),
                                                       OpsStaff.roles.any(FOUNDER)))
    for f in list(founders.all())[:2]:
        await engine.enqueue_outbox(db, "sendMessage", f.telegram_user_id,
                                    {"text": rule_card_text(prop.memory.text) + "\n<i>Mira heard this in the team chat</i>",
                                     "parse_mode": "HTML", "reply_markup": {"inline_keyboard": rule_buttons(prop.action.id)}},
                                    meta={"kind": "action", "action_id": prop.action.id},
                                    dedupe_key=f"brain:rule:{prop.action.id}:{f.id}", priority=4)


# ---------------------------------------------------------------- chain executor
async def _exec_chain(db: Any, action: OpsAction, decider: OpsStaff) -> dict[str, Any]:
    """Several transitions in one confirmed tap (e.g. start → made, made → cod_ok). All or nothing: the caller
    (actions.decide) runs this in a SAVEPOINT, so a refused later step undoes the earlier ones."""
    p = dict(action.params or {})
    chain = list(p.get("chain") or [])
    if action.order_id is None or not chain:
        raise ValueError("chain action needs order_id and params.chain")
    done = []
    for i, step in enumerate(chain):
        res = await engine.apply(db, action.order_id, step["transition"], engine.Actor.of(decider),
                                 params=step.get("params"), source=p.get("source", "telegram"),
                                 expected_version=p.get("expected_version") if i == 0 else None,
                                 note=p.get("note") if i == len(chain) - 1 else None, commit=False)
        if not res.ok:
            raise actions.ActionRefused(res.message, res.code)
        done.append({"transition": res.transition, "to_stage": res.to_stage, "event_id": res.event_id})
    return {"steps": done, "to_stage": done[-1]["to_stage"], "version": None,
            "message": f"Done ✓ → {stages.STAGE_LABELS.get(done[-1]['to_stage'] or '', ('', ''))[1]}"}


# ---------------------------------------------------------------- plugin
def register() -> None:
    """Idempotent: handlers, executors, continuations, scheduled file sweep."""
    actions.register_executor(CHAIN_KIND, _exec_chain)
    memory.register()
    provider.register_continuation("intent", on_intent_done)
    provider.register_continuation("answer", on_answer_done)
    provider.register_continuation("rule_extract", on_rule_done)
    registry.on_callback("a1")(on_action_tap)
    registry.on_callback("n1:fat")(on_file_pick)
    registry.on_callback("n1:rret")(on_rule_retire)
    registry.on_message(priority=40, name="brain.media", chats=("group",))(on_media)
    registry.on_message(priority=50, name="brain.parse", chats=("group",))(on_text)
    registry.on_command("where", scopes=("group", "private"), ephemeral=True, permission="view",
                        description="Where is an order? /where <phone | code | name>")(cmd_where)
    registry.on_command("find", scopes=("group", "private"), ephemeral=True, permission="view",
                        description="Search orders")(cmd_find)
    registry.on_command("mytasks", scopes=("group", "private"), ephemeral=True,
                        description="What is waiting on me")(cmd_mytasks)
    registry.on_command("note", scopes=("group", "private"), ephemeral=True, permission="note",
                        description="Add a note to an order")(cmd_note)
    registry.on_command("rule", scopes=("group", "private"), ephemeral=True, permission="playbook_approve",
                        description="Add a playbook rule", in_menu=False)(cmd_rule)
    registry.on_command("rules", scopes=("group", "private"), ephemeral=True, permission="view",
                        description="The team playbook", in_menu=False)(cmd_rules)
    registry.on_command("brain", scopes=("private",), ephemeral=True, permission="config",
                        description="Ops brain status", in_menu=False)(cmd_brain)
    _register_sweep()


def _register_sweep() -> None:
    """Minute jobs (scheduler registry): fetch file bytes outside the webhook; expire stale brain jobs."""
    from app.services.ops import scheduler
    scheduler.every_minute("brain.fetch_files")(fetch_files_tick)
    scheduler.every_minute("brain.sweep_jobs")(sweep_jobs_tick)


async def fetch_files_tick(db: Any, now: Any = None) -> None:
    if not await config.is_enabled(db) or not (await config.brain(db)).parser_enabled:
        return
    from app.services.ops.telegram.client import TelegramClient
    try:
        bot = TelegramClient.from_env()
    except Exception:
        return
    try:
        await files.fetch_pending(db, bot)
    finally:
        await bot.aclose()


async def sweep_jobs_tick(db: Any, now: Any = None) -> None:
    if not await config.is_enabled(db):
        return
    await provider.sweep(db, now)
    await db.commit()
