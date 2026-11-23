"""Ops Hub integration: the combined plugin graph (gateway + flows + brain + board + digest) in one process.

- every PLUGIN_MODULE imports and registers; no callback prefix / command / message handler / event name is claimed by
  two modules (the only intended override is the gateway's default 'a1', which steps aside for the brain's);
- message handler precedence: flows' prompt answers (10) < brain media (40) < brain parse (50);
- English only (founder ruling 2026-11-24): no Devanagari in any output string or rendered card / welcome / digest /
  reply;
- end to end against a disposable PostgreSQL with FakeBot: webhook → dispatcher → flows card tap → engine → outbox →
  gateway drain; and a team message parsed by the brain → proposal → tap Yes → transition → card moved.
See docs/ops-hub/INTEGRATION.md. Fake data only.
"""
from __future__ import annotations

import ast
import random
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import select, text, update

from app.core.database import Base, async_session_maker, engine
from app.models import Customer
from app.models.ops import OpsOrderState, OpsOutbox, OpsStaff, OpsTgMessage
from app.models.order import CardType, Order, OrderStatus, PaymentStatus, ServiceType
from app.services.ops import config as ops_config, digest, engine as ops, flows, reminders, stages
from app.services.ops.brain import prompts, tools
from app.services.ops.telegram import dispatcher, onboarding, outbox, registry, setup, webhook
from tests.ops_gateway_support import GwBot, chat, cb_update, drain_all, msg_update, user
from tests.ops_plugin_support import ALL, pin_plugins, unpin_plugins

_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
DEVANAGARI = re.compile("[ऀ-ॿ]")
OPS_DIR = Path(ops.__file__).resolve().parent
# Input-only modules: the parser and its corpus understand Marathi / Hindi; nothing there is ever sent.
INPUT_ONLY = {"brain/parse.py"}


# ---------------------------------------------------------------- the plugin graph
@pytest.fixture
def recorded(monkeypatch):
    """Load every plugin with the registry decorators wrapped to record which module claims which key."""
    seen: dict[str, dict[str, list[str]]] = {"callback": defaultdict(list), "command": defaultdict(list),
                                             "message": defaultdict(list), "event": defaultdict(list)}
    orig = {"callback": registry.on_callback, "command": registry.on_command, "message": registry.on_message,
            "event": registry.on_event}

    def wrap(kind, keyf):
        def factory(*a, **kw):
            deco = orig[kind](*a, **kw)

            def inner(fn):
                seen[kind][keyf(fn, *a, **kw)].append(fn.__module__)
                return deco(fn)
            return inner
        return factory

    monkeypatch.setattr(registry, "on_callback", wrap("callback", lambda fn, prefix: prefix))
    monkeypatch.setattr(registry, "on_command", wrap("command", lambda fn, name, **kw: name.lower()))
    monkeypatch.setattr(registry, "on_message", wrap("message", lambda fn, priority=100, **kw:
                                                     kw.get("name") or f"{fn.__module__}.{fn.__name__}"))
    monkeypatch.setattr(registry, "on_event", wrap("event", lambda fn, kind, **kw:
                                                   f"{kind}:{kw.get('name') or fn.__module__ + '.' + fn.__name__}"))
    registry.clear()
    ops.clear_effects()
    unpin_plugins()
    loaded = ops.load_plugins(force=True)
    dispatcher.register()            # what dispatcher._load_plugins() does after engine.load_plugins()
    yield loaded, seen
    registry.clear()
    ops.clear_effects()


def test_every_plugin_loads_and_no_key_is_claimed_twice(recorded):
    loaded, seen = recorded
    assert loaded == list(ALL)
    clashes = {f"{kind}:{key}": sorted(set(mods)) for kind, keys in seen.items() for key, mods in keys.items()
               if len(set(mods)) > 1}
    assert clashes == {}
    # one owner per callback prefix; 'a1' (every proposal) belongs to the brain, the gateway's default stepped aside
    assert registry.CALLBACKS["a1"].__module__ == "app.services.ops.brain.agent"
    assert seen["callback"]["a1"] == ["app.services.ops.brain.agent"]
    assert registry.CALLBACKS["t1"].__module__ == "app.services.ops.flows"
    assert registry.CALLBACKS["n1:link"].__module__ == "app.services.ops.telegram.onboarding"
    assert "n1" not in registry.CALLBACKS or registry.CALLBACKS["n1"].__module__ == "app.services.ops.flows"


def test_message_handler_precedence(recorded):
    order = [(m.name, m.priority) for m in registry.message_handlers("group")]
    names = [n for n, _ in order]
    assert names.index("flows.prompt_reply") < names.index("brain.media") < names.index("brain.parse")
    assert len({p for _, p in order}) == len(order)          # no ties: the order never depends on load order
    assert all(not m.chats or "private" not in m.chats for m in registry.MESSAGES.values()
               if m.name.startswith("brain."))              # the brain listens in the hub group only


def test_worker_runs_the_brain_file_fetch():
    from app.queue.worker import WorkerSettings
    assert "ops_brain_fetch_file" in {getattr(f, "__name__", "") for f in WorkerSettings.functions}


# ---------------------------------------------------------------- English only
def _string_constants(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def test_no_devanagari_in_any_output_string():
    bad = []
    for p in sorted(OPS_DIR.rglob("*.py")):
        rel = p.relative_to(OPS_DIR).as_posix()
        if rel in INPUT_ONLY:
            continue
        bad += [f"{rel}: {s[:40]!r}" for s in _string_constants(p) if DEVANAGARI.search(s)]
    assert bad == []


def test_no_devanagari_in_rendered_output():
    from tests.test_ops_flows_render import facts, rendered
    out: list[str] = []
    for st in stages.ALL_STAGES:
        f = facts(tracking_number="AWB998877", courier="Delhivery") if st in ("shipped", "delivered") else facts()
        r = rendered(st, f)
        out.append(getattr(r, "text", None) or str(r))
    out += [setup.welcome_text(t) for t in setup.TOPICS]
    out += [onboarding.welcome_text("Sayali", lang) for lang in ("en", "mr", "hi", None)]
    out.append(digest.morning_text({"make": [digest.Item("CC-2611-0042", "Rahul S.", 30, "Piyush", True)]},
                                   date(2026, 11, 24)))
    out.append(digest.evening_text(digest.Evening(day=date(2026, 11, 24))))
    out.append(digest.weekly_text(digest.Weekly(week_start=date(2026, 11, 17))))
    out += [reminders.nudge_text("CC-1", "in_production", 26, "@p"), reminders.escalation_text("CC-1", "ready_to_ship", 50, "S")]
    brief = {"code": "CC-2611-0042", "amount": "4999", "paid": "1000", "balance": "3999", "currency": "INR"}
    for lang in ("en", "mr", "hi"):
        out += [prompts.t(k, lang, verb="Mark made", code="CC-1", q="x", who="Kaka") for k in prompts.COPY]
        out += [prompts.verb(tr, lang) for tr in prompts.VERBS]
        out.append(tools.render_payment(brief, lang))
    out.append(tools.render_tasks([{"code": f"CC-1-{i:04d}", "stage": "in_production", "customer": "T", "age": "1h"}
                                   for i in range(8)]))
    assert [o for o in out if DEVANAGARI.search(o)] == []
    assert prompts.t("noted", "mr", code="CC-1") == prompts.t("noted", "en", code="CC-1")


def test_mytasks_counts_what_it_hides():
    items = [{"code": f"CC-1-{i:04d}", "stage": "in_production", "customer": "T", "age": "1h"} for i in range(8)]
    txt = tools.render_tasks(items)
    assert "(8)" in txt and "+3 more" in txt and txt.count("•") == 5


# ---------------------------------------------------------------- end to end (PostgreSQL + FakeBot)
SECRET = "test-secret-not-real"
TOPICS = {"today": 10, "payments": 11, "design": 12, "production": 13, "dispatch": 14, "pickups": 15, "refunds": 16,
          "escalations": 17, "team": 18}


@pytest_asyncio.fixture
async def hub(monkeypatch):
    if not _ISOLATED:
        pytest.skip("Disposable PostgreSQL required")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("UPDATE ops_outbox SET status = 'dead' WHERE status IN ('queued', 'sending')"))
        await conn.execute(text("UPDATE ops_staff SET active = false"))
    chat_id = -1009000000000 - random.randint(1, 10 ** 8)
    monkeypatch.setenv(webhook.SECRET_ENV, SECRET)
    registry.clear()
    ops.clear_effects()
    unpin_plugins()
    ops_config.invalidate()
    outbox.clear_hooks()
    outbox.LIMITER = outbox.Limiter(chat_interval_s=0.0)
    bot = GwBot()
    outbox.set_bot(bot)
    deferred = []

    async def _enqueue(*a, **k):
        deferred.append((a, k))
    monkeypatch.setattr(dispatcher, "ENQUEUE", _enqueue)
    async with async_session_maker() as s:
        await ops_config.set(s, "hub", {"enabled": True, "chat_id": chat_id, "topics": TOPICS})
        team = {}
        for key, roles in (("founder", ["founder"]), ("piyush", ["production"]), ("kaka", ["payments"]),
                           ("sayali", ["sales", "dispatch"])):
            st = OpsStaff(key=f"{key}_{uuid4().hex[:6]}", display_name=key.title(), roles=roles, active=True,
                          telegram_user_id=random.randint(10 ** 9, 2 * 10 ** 9), telegram_username=f"{key}_cc")
            s.add(st)
            team[key] = st
        await s.commit()
    ops_config.invalidate()
    app = FastAPI()
    app.include_router(webhook.router, prefix="/webhooks")
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    yield {"chat": chat_id, "bot": bot, "team": team, "client": client, "deferred": deferred}
    await client.aclose()
    outbox.set_bot(None)
    outbox.clear_hooks()
    registry.clear()
    ops.clear_effects()
    ops_config.invalidate()


async def _order(phone: str) -> Order:
    async with async_session_maker() as s:
        cust = Customer(id=uuid4(), phone=phone, name="Test Buyer")
        s.add(cust)
        await s.flush()
        o = Order(id=uuid4(), customer_id=cust.id, order_number=f"CC-{random.randint(1000, 9999)}-{random.randint(1000, 9999)}",
                  status=OrderStatus.CONFIRMED, amount=Decimal(4999), advance_paid=Decimal(1000), balance_paid=Decimal(0),
                  payment_status=PaymentStatus.ADVANCE_PAID, card_type=CardType.MATTE_BLACK, service_type=ServiceType.DIY,
                  card_details_submitted_at=ops.utcnow() - timedelta(days=1))
        s.add(o)
        await s.commit()
        res = await ops.adopt(s, o.id, ops.Actor.system(), stage="in_production")
        assert res.ok, res
        return o


async def _post(h, update):
    r = await h["client"].post("/webhooks/telegram", json=update, headers={webhook.SECRET_HEADER: SECRET})
    assert r.status_code == 200
    return r


async def _drain(h) -> list[tuple[str, dict]]:
    bot = h["bot"]
    before = len(bot.calls)
    async with async_session_maker() as s:
        await drain_all(s, bot)
    return [c for c in bot.calls[before:] if c[0] != "answerCallbackQuery"]


async def _live_card(order_id):
    async with async_session_maker() as s:
        return await s.scalar(select(OpsTgMessage).where(OpsTgMessage.order_id == order_id, OpsTgMessage.kind == "order_card",
                                                         OpsTgMessage.superseded.is_(False)))


async def _stage(order_id) -> str:
    async with async_session_maker() as s:
        return (await s.get(OpsOrderState, order_id)).stage


def _buttons(params: dict) -> list[str]:
    return [b.get("callback_data", "") for row in (params.get("reply_markup") or {}).get("inline_keyboard", []) for b in row]


def _no_devanagari(bot) -> None:
    texts = [p.get("text") or p.get("caption") or "" for _, p in bot.calls]
    assert [t for t in texts if DEVANAGARI.search(t)] == []


@pytest.mark.asyncio
async def test_card_tap_through_webhook_moves_the_card(hub):
    h, bot = hub, hub["bot"]
    piyush = h["team"]["piyush"]
    o = await _order("+9198" + "".join(random.choice("0123456789") for _ in range(8)))
    calls = await _drain(h)
    assert [(m, p.get("message_thread_id")) for m, p in calls] == [("sendMessage", TOPICS["production"])]
    card = await _live_card(o.id)
    made = next(d for d in _buttons(calls[0][1]) if d.startswith("t1:") and ":made:" in d)
    await _post(h, cb_update(chat(h["chat"]), user(piyush.telegram_user_id, "piyush_cc"), made,
                             message_id=card.message_id, thread=TOPICS["production"]))
    toast = [p for m, p in bot.calls if m == "answerCallbackQuery"][-1]
    assert toast.get("text") and toast["text"] != dispatcher.ERROR_TOAST
    assert await _stage(o.id) == "awaiting_balance"
    calls = await _drain(h)
    sends = [p for m, p in calls if m == "sendMessage"]
    assert len(sends) == 1 and sends[0]["message_thread_id"] == TOPICS["payments"]          # one new message
    assert any(m == "editMessageText" and p["message_id"] == card.message_id for m, p in calls)  # old card collapsed
    assert (await _live_card(o.id)).thread_id == TOPICS["payments"]
    _no_devanagari(bot)


@pytest.mark.asyncio
async def test_team_message_to_proposal_to_tap_to_card_moved(hub):
    h, bot = hub, hub["bot"]
    piyush = h["team"]["piyush"]
    phone = "+9198" + "".join(random.choice("0123456789") for _ in range(8))
    o = await _order(phone)
    await _drain(h)
    card = await _live_card(o.id)
    # the team's phrasing (typo included); the brain parses it, flows' prompt handler steps aside
    await _post(h, msg_update(chat(h["chat"]), user(piyush.telegram_user_id, "piyush_cc"),
                              f"{phone[3:]} remaining payment and shippment", thread=TOPICS["production"]))
    async with async_session_maker() as s:
        rec = (await s.execute(text("SELECT error FROM ops_tg_updates ORDER BY received_at DESC LIMIT 1"))).scalar()
    assert rec is None
    proposals = [p for m, p in bot.calls if m == "sendMessage" and any(d.startswith("a1:") for d in _buttons(p))]
    assert len(proposals) == 1                                     # one human message → one bot message
    yes = next(d for d in _buttons(proposals[0]) if d.startswith("a1:") and d.endswith(":yes"))
    assert await _drain(h) == []                                   # nothing else queued for that message
    # the confirmation went privately (ephemeral in the topic by default; DM when hub.flags.ephemeral is off)
    where = proposals[0]["chat_id"]
    await _post(h, cb_update(chat(where, "private") if where > 0 else chat(where),
                             user(piyush.telegram_user_id, "piyush_cc"), yes, message_id=9001))
    assert await _stage(o.id) == "awaiting_balance"
    calls = await _drain(h)
    sends = [p for m, p in calls if m == "sendMessage"]
    assert len(sends) == 1 and sends[0]["message_thread_id"] == TOPICS["payments"]
    assert any(m == "editMessageText" and p["message_id"] == card.message_id for m, p in calls)
    _no_devanagari(bot)


@pytest.mark.asyncio
async def test_reply_to_someone_elses_prompt_is_not_a_note(hub):
    """A force-reply prompt (kind 'action') is not an order card: another person's reply is neither the answer nor
    a note on the order."""
    h = hub
    piyush = h["team"]["piyush"]
    o = await _order("+9198" + "".join(random.choice("0123456789") for _ in range(8)))
    await _drain(h)
    prompt_mid = random.randint(10 ** 6, 10 ** 7)
    async with async_session_maker() as s:
        s.add(OpsTgMessage(chat_id=h["chat"], message_id=prompt_mid, thread_id=TOPICS["production"], kind="action",
                           order_id=o.id, stage="in_production", created_at=ops.utcnow()))
        await s.commit()
    up = msg_update(chat(h["chat"]), user(piyush.telegram_user_id, "piyush_cc"),
                    "customer called, wants it before Sunday please", thread=TOPICS["production"],
                    extra={"reply_to_message": {"message_id": prompt_mid, "date": 1, "chat": chat(h["chat"]),
                                                "from": {"id": 1, "is_bot": True, "first_name": "Mira"}}})
    before = len(h["bot"].calls)
    await _post(h, up)
    assert h["bot"].calls[before:] == [] and await _drain(h) == []
    from app.models.ops import OpsMemory
    async with async_session_maker() as s:
        assert await s.scalar(select(OpsMemory).where(OpsMemory.scope_id == o.id)) is None


@pytest.mark.asyncio
async def test_setup_rerun_edits_old_welcomes_to_english(hub):
    h = hub
    spec = setup.BY_KEY["today"]
    mid = random.randint(10 ** 6, 10 ** 7)
    async with async_session_maker() as s:
        s.add(OpsTgMessage(chat_id=h["chat"], message_id=mid, thread_id=TOPICS["today"], kind="welcome",
                           render_hash="old-bilingual-welcome", created_at=ops.utcnow()))
        await s.commit()
        new = setup.welcome_text(spec)
        assert await setup.queue_welcome(s, h["chat"], spec, TOPICS["today"], new) == "edited"
        await s.commit()
        row = await s.scalar(select(OpsOutbox).where(OpsOutbox.chat_id == h["chat"], OpsOutbox.method == "editMessageText")
                             .order_by(OpsOutbox.id.desc()).limit(1))
    assert row.payload["message_id"] == mid and not DEVANAGARI.search(row.payload["text"])
    async with async_session_maker() as s:     # and once it is the English text, a re-run posts nothing
        await s.execute(update(OpsTgMessage).where(OpsTgMessage.chat_id == h["chat"], OpsTgMessage.message_id == mid)
                        .values(render_hash=setup.render_hash(new)))
        await s.commit()
        assert await setup.queue_welcome(s, h["chat"], spec, TOPICS["today"], new) == "same"


@pytest.mark.asyncio
async def test_brain_outbox_ephemeral_falls_back_to_dm(hub):
    """Brain contract: an outbox reply with ephemeral_message_parameters goes to the DM while hub.flags.ephemeral is
    off (default on), and is re-queued once as a DM when Telegram refuses the ephemeral send."""
    from app.services.ops.telegram.client import BadRequest
    h, bot = hub, hub["bot"]
    uid = h["team"]["piyush"].telegram_user_id
    payload = {"text": "📝 Noted on <b>CC-1</b>", "parse_mode": "HTML",
               "reply_parameters": {"message_id": 5, "allow_sending_without_reply": True},
               "ephemeral_message_parameters": {"receiver_user_id": uid}}
    meta = {"kind": "reply", "source": "brain", "ephemeral_fallback_dm": uid}
    async with async_session_maker() as s:
        await ops_config.patch(s, "hub", {"flags": {"ephemeral": False}})
        await ops.enqueue_outbox(s, "sendMessage", h["chat"], payload, thread_id=TOPICS["production"], meta=meta)
        await s.commit()
    ops_config.invalidate()
    calls = await _drain(h)
    assert [(m, p["chat_id"]) for m, p in calls] == [("sendMessage", uid)]
    assert "ephemeral_message_parameters" not in calls[0][1] and "message_thread_id" not in calls[0][1]
    # flag on: tried in the group first; refused → DM
    async with async_session_maker() as s:
        await ops_config.patch(s, "hub", {"flags": {"ephemeral": True}})
        await ops.enqueue_outbox(s, "sendMessage", h["chat"], payload, thread_id=TOPICS["production"], meta=meta)
        await s.commit()
    ops_config.invalidate()
    bot.fail_next("sendMessage", BadRequest("sendMessage", "Bad Request: ephemeral messages are not supported", 400))
    calls = await _drain(h)
    assert [p["chat_id"] for m, p in calls if m == "sendMessage"] == [h["chat"], uid]
