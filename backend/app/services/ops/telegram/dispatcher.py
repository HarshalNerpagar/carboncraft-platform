"""Update → handler routing (ARCHITECTURE.md §5; registry contract in registry.py).

The gateway owns: building the UpdateContext (staff, topic, /command@bot parsing, hub-group check), the allow-list
(only the hub group and private chats), unknown-user behaviour, permission and scope checks for commands, and the
ctx.reply / ctx.toast / ctx.defer implementations. Flows, brain and board only register handlers.

    outcome = await handle_update(db, bot, update)       # "callback:t1", "command:where", "ignored:foreign_chat", ...

Routing
- callback_query → registry.callback_handler(data). Undecodable/unknown data → friendly toast. Unknown people →
  "Ask the founder to add you". A handler that did not toast gets a default "✓" toast.
- message with /command → registry.COMMANDS (scope + staff.can(permission, overrides); ephemeral specs reply
  privately by default). Unknown commands → a short hint (private) or an ephemeral hint (group).
- other messages → registry.message_handlers(chat kind) in priority order; first True wins.
  Media messages arrive deferred (worker; ctx.extra["deferred"] is True), so handlers may download files there.
- edited_message, message_reaction, chat_member, my_chat_member → registry.EVENTS[kind] (all handlers run).

ctx.defer(name, **kw): "redispatch" → re-run this whole update in the worker with ctx.extra["deferred"]=True;
a name registered with ``dispatcher.job(name)`` → run fn(db, **kw) in the worker; anything else → arq job by name.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Mapping, Optional

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.models.ops import OpsStaff
from app.services.ops import actions, config, engine
from app.services.ops import staff as staff_mod
from app.services.ops.telegram import callbacks, outbox, registry
from app.services.ops.telegram import ephemeral as eph_mod
from app.services.ops.telegram.client import TelegramClient, TelegramError

logger = structlog.get_logger(__name__)

UPDATE_KINDS = ("message", "edited_message", "callback_query", "message_reaction", "chat_member", "my_chat_member")
CONTENT_KEYS = ("text", "caption", "photo", "document", "video", "voice", "audio", "animation", "sticker",
                "location", "contact", "video_note")
MEDIA_KEYS = ("photo", "document", "video", "voice", "audio", "animation", "video_note")

UNKNOWN_DM = "👋 I'm Mira, CarbonCraft's ops assistant — ask the founder for an invite link 🙏"
UNKNOWN_TAP = "Ask the founder to add you 🙏"
EXPIRED_TAP = "This button has expired"
INACTIVE_TAP = "This button is no longer active"
ERROR_TOAST = "Something went wrong — try again"
DEFAULT_TOAST = "✓"
UNKNOWN_OK_COMMANDS = frozenset({"start"})            # onboarding: strangers may /start join_<code>
UNKNOWN_OK_CALLBACKS = ("n1:join:",)                  # the "Which one are you?" buttons

_CMD = re.compile(r"^/([A-Za-z0-9_]{1,32})(?:@([A-Za-z0-9_]{3,64}))?$")


# ---------------------------------------------------------------- pure helpers
def parse_command(text: Optional[str], bot_username: str) -> tuple[Optional[str], str]:
    """'/where@mira_carboncraft_bot 98 76' → ('where', '98 76'). Commands addressed to another bot → (None, '')."""
    if not text or not text.startswith("/"):
        return None, ""
    parts = re.split(r"\s+", text.strip(), maxsplit=1)
    m = _CMD.match(parts[0])
    if not m:
        return None, ""
    if m.group(2) and m.group(2).lower() != (bot_username or "").lower():
        return None, ""
    return m.group(1).lower(), (parts[1].strip() if len(parts) > 1 else "")


def update_kind(update: Mapping[str, Any]) -> Optional[str]:
    return next((k for k in UPDATE_KINDS if k in update), None)


def _obj(update: Mapping[str, Any], kind: Optional[str]) -> dict[str, Any]:
    o = update.get(kind) if kind else None
    return o if isinstance(o, dict) else {}


def summarize(update: Mapping[str, Any]) -> tuple[Optional[str], Optional[int], Optional[int]]:
    """(kind, from_user_id, chat_id) for the ops_tg_updates row."""
    kind = update_kind(update)
    o = _obj(update, kind)
    if kind == "callback_query":
        user = o.get("from") or {}
        chat = ((o.get("message") or {}).get("chat") or {})
    elif kind == "message_reaction":
        user = o.get("user") or {}
        chat = o.get("chat") or {}
    else:
        user = o.get("from") or {}
        chat = o.get("chat") or {}
    return kind or (next(iter(k for k in update if k != "update_id"), None)), user.get("id"), chat.get("id")


def _trim_msg(m: Any, depth: int = 0) -> Any:
    if not isinstance(m, dict):
        return m
    out = dict(m)
    for k in ("entities", "caption_entities"):
        if isinstance(out.get(k), list) and len(out[k]) > 20:
            out[k] = out[k][:20]
    if isinstance(out.get("photo"), list) and out["photo"]:
        out["photo"] = out["photo"][-1:]                      # the largest size is enough
    if "reply_to_message" in out:
        r = out["reply_to_message"] or {}
        keep = {k: r[k] for k in ("message_id", "message_thread_id", "from", "chat", "date", "forum_topic_created",
                                  "is_topic_message") if k in r}
        if r.get("text"):
            keep["text"] = str(r["text"])[:500]
        if r.get("caption"):
            keep["caption"] = str(r["caption"])[:500]
        out["reply_to_message"] = keep
    return out


def trim_update(update: Mapping[str, Any]) -> dict[str, Any]:
    """What we store in ops_tg_updates.payload: enough to re-dispatch, minus bulky nested copies."""
    out = dict(update)
    for k in ("message", "edited_message"):
        if k in out:
            out[k] = _trim_msg(out[k])
    if isinstance(out.get("callback_query"), dict) and "message" in out["callback_query"]:
        cq = dict(out["callback_query"])
        msg = cq.get("message") or {}
        cq["message"] = {k: msg[k] for k in ("message_id", "message_thread_id", "is_topic_message", "chat", "date",
                                             "text") if k in msg}
        if "text" in cq["message"]:
            cq["message"]["text"] = str(cq["message"]["text"])[:1000]
        out["callback_query"] = cq
    return out


def should_defer(update: Mapping[str, Any]) -> bool:
    """Media messages (file downloads) go to the worker; everything else is handled inline."""
    m = update.get("message")
    if not isinstance(m, dict) or not any(k in m for k in MEDIA_KEYS):
        return False
    return not str(m.get("caption") or "").startswith("/")


def topic_key_for(hub: config.HubConfig, thread_id: Optional[int]) -> Optional[str]:
    if thread_id is None:
        return None
    return next((k for k, v in (hub.topics or {}).items() if v is not None and int(v) == int(thread_id)), None)


def _reply_to_id(msg: Mapping[str, Any]) -> Optional[int]:
    """A real reply, not the implicit reply to a forum topic's creation message."""
    r = msg.get("reply_to_message")
    if not isinstance(r, dict) or "forum_topic_created" in r:
        return None
    if msg.get("is_topic_message") and r.get("message_id") == msg.get("message_thread_id"):
        return None
    return r.get("message_id")


def local_day(now: Optional[datetime] = None) -> str:
    return ((now or datetime.now(timezone.utc)) + timedelta(hours=5, minutes=30)).date().isoformat()


# ---------------------------------------------------------------- deferred jobs
Job = Callable[..., Awaitable[Any]]
JOBS: dict[str, Job] = {}


def job(name: str) -> Callable[[Job], Job]:
    """Register fn(db, **kwargs) to run in the worker via ctx.defer(name, **kwargs) (arq ops_job_task)."""
    def deco(fn: Job) -> Job:
        JOBS[name] = fn
        return fn
    return deco


async def _arq_enqueue(name: str, *args: Any, **kwargs: Any) -> Any:
    from app.queue.client import enqueue
    return await enqueue(name, *args, **kwargs)


ENQUEUE: Callable[..., Awaitable[Any]] = _arq_enqueue     # tests replace this


async def ops_job_task(ctx: Any, name: str, kwargs: Optional[dict] = None) -> None:
    """arq: run a job registered with dispatcher.job(name) in a short-lived session."""
    _load_plugins()
    fn = JOBS.get(name)
    if fn is None:
        logger.warning("ops_job_unknown", name=name)
        return
    async with async_session_maker() as db:
        if not await config.is_enabled(db):
            return
        await fn(db, **(kwargs or {}))
        await db.commit()


# ---------------------------------------------------------------- sending helpers
async def send_api(bot: TelegramClient, method: str, chat_id: Optional[int], payload: Mapping[str, Any], *,
                   thread_id: Optional[int] = None, meta: Optional[Mapping[str, Any]] = None,
                   dedupe_key: Optional[str] = None, priority: int = 1) -> Optional[Any]:
    """Durable + rate-limited interactive call in its own short session (never commits the handler's session)."""
    clean = {k: v for k, v in payload.items() if v is not None}
    async with async_session_maker() as s:
        return await outbox.send_now(s, method, chat_id, clean, thread_id=thread_id, meta=meta, priority=priority,
                                     dedupe_key=dedupe_key, bot=bot)


def _mid(res: Any) -> Optional[int]:
    return res.get("message_id") if isinstance(res, dict) else None


# ---------------------------------------------------------------- context
def _bind(ctx: registry.UpdateContext, hub: config.HubConfig) -> None:
    bot = ctx.bot

    async def reply(text: str, *, buttons: Optional[list[list[dict]]] = None, ephemeral: Optional[bool] = None,
                    parse_mode: str = "HTML", reply_to: bool = True, silent: bool = False) -> Optional[int]:
        markup = {"inline_keyboard": buttons} if buttons else None
        eph = bool(ctx.extra.get("ephemeral_default", False)) if ephemeral is None else bool(ephemeral)
        payload: dict[str, Any] = {"text": text, "parse_mode": parse_mode, "reply_markup": markup,
                                   "disable_notification": True if silent else None,
                                   "link_preview_options": {"is_disabled": True}}
        if ctx.is_private or ctx.chat_id is None:
            target = ctx.chat_id if ctx.is_private else (ctx.user.id if ctx.user else None)
            if target is None:
                return None
            return _mid(await send_api(bot, "sendMessage", target, payload))
        if eph and ctx.user is not None:
            outbox.LIMITER.note(ctx.chat_id, True)
            r = await eph_mod.send_ephemeral(
                bot, ctx.chat_id, ctx.user.id, text, thread_id=ctx.thread_id, reply_markup=markup,
                parse_mode=parse_mode, callback_query_id=ctx.callback_id,
                reply_to_message_id=ctx.message_id if ctx.kind == "message" else None,
                allow_ephemeral=hub.flag("ephemeral"), bot_username=hub.bot_username)
            ctx.extra["ephemeral_mode"] = r.mode
            return r.message_id
        if reply_to and ctx.message_id and ctx.kind in ("message", "edited_message"):
            payload["reply_parameters"] = {"message_id": ctx.message_id, "allow_sending_without_reply": True}
        return _mid(await send_api(bot, "sendMessage", ctx.chat_id, payload, thread_id=ctx.thread_id))

    async def toast(text: str = "", *, alert: bool = False) -> None:
        if not ctx.callback_id or ctx.extra.get("toasted"):
            return
        ctx.extra["toasted"] = True
        try:
            await bot.answer_callback_query(ctx.callback_id, (text or None) and text[:200], show_alert=alert or None)
        except TelegramError as e:
            logger.info("ops_toast_failed", error=str(e)[:200])

    async def defer(job_name: str, **kwargs: Any) -> Any:
        if job_name == "redispatch":
            return await ENQUEUE("ops_process_update_task", ctx.extra.get("update_id"), redispatch=True)
        if job_name in JOBS:
            return await ENQUEUE("ops_job_task", job_name, kwargs)
        return await ENQUEUE(job_name, **kwargs)

    ctx.reply, ctx.toast, ctx.defer = reply, toast, defer   # type: ignore[assignment]


async def build_context(db: AsyncSession, bot: TelegramClient, update: Mapping[str, Any], *,
                        hub: Optional[config.HubConfig] = None) -> tuple[Optional[registry.UpdateContext], str]:
    """(ctx, "") or (None, reason) for updates we ignore (foreign chats, bots, unsupported kinds)."""
    hub = hub or await config.hub(db)
    kind = update_kind(update)
    if kind is None:
        return None, "unsupported"
    o = _obj(update, kind)
    msg: dict[str, Any] = {}
    if kind == "callback_query":
        user_d = o.get("from") or {}
        msg = o.get("message") or {}
        chat = msg.get("chat") or {}
    elif kind == "message_reaction":
        user_d = o.get("user") or {}
        chat = o.get("chat") or {}
    elif kind in ("message", "edited_message"):
        msg = o
        user_d = o.get("from") or {}
        chat = o.get("chat") or {}
    else:
        user_d = o.get("from") or {}
        chat = o.get("chat") or {}
    if user_d.get("is_bot") and kind != "my_chat_member":
        return None, "from_bot"
    user = registry.TgUser(int(user_d["id"]), user_d.get("username"), user_d.get("first_name"),
                           user_d.get("language_code")) if user_d.get("id") is not None else None
    chat_id, chat_type = chat.get("id"), chat.get("type")
    text = str(msg.get("text") or msg.get("caption") or "") if msg else ""
    command, args = (parse_command(text, hub.bot_username) if kind == "message" else (None, ""))
    thread_id = msg.get("message_thread_id") if msg.get("is_topic_message") else None
    sm = await staff_mod.get_by_telegram_id(db, user.id) if user else None
    is_hub = chat_id is not None and hub.chat_id is not None and int(chat_id) == int(hub.chat_id)
    if chat_type == "private" or is_hub:
        pass
    elif (chat_id is None and kind == "callback_query" and sm is not None):
        pass                                                   # inline/ephemeral message without a chat
    elif (hub.chat_id is None and command == "setup" and chat_type == "supergroup"
          and staff_mod.can(sm, "setup")):
        pass                                                   # bootstrap: the founder runs /setup in the new group
    else:
        return None, "foreign_chat"
    ctx = registry.UpdateContext(
        db=db, bot=bot, update=dict(update), kind=kind, chat_id=chat_id, chat_type=chat_type, thread_id=thread_id,
        topic_key=topic_key_for(hub, thread_id), message_id=msg.get("message_id") if msg else None, user=user,
        staff=sm, text=text, command=command, args=args, reply_to_message_id=_reply_to_id(msg) if msg else None,
        callback_id=o.get("id") if kind == "callback_query" else None,
        callback_data=o.get("data") if kind == "callback_query" else None, is_hub_group=is_hub,
        extra={"hub": hub, "update_id": update.get("update_id"), "staff_id": sm.id if sm is not None else None})
    _bind(ctx, hub)
    return ctx, ""


# ---------------------------------------------------------------- dispatch
def _load_plugins() -> None:
    try:
        engine.load_plugins()
    except Exception as e:   # a broken plugin must not take the gateway's own commands down
        logger.error("ops_plugins_load_failed", error=f"{type(e).__name__}: {e}"[:300])
    register()


async def handle_update(db: AsyncSession, bot: TelegramClient, update: Mapping[str, Any], *,
                        deferred: bool = False) -> str:
    """Build the context and dispatch. Returns an outcome label (logged on the update row by the webhook)."""
    hub = await config.hub(db)
    if not hub.enabled:
        return "disabled"
    ctx, reason = await build_context(db, bot, update, hub=hub)
    if ctx is None:
        return f"ignored:{reason}"
    ctx.extra["deferred"] = deferred
    return await dispatch(ctx)


async def dispatch(ctx: registry.UpdateContext) -> str:
    _load_plugins()
    if ctx.kind == "callback_query":
        return await _dispatch_callback(ctx)
    if ctx.kind == "message":
        if ctx.command:
            return await _dispatch_command(ctx)
        return await _dispatch_message(ctx)
    return await _dispatch_event(ctx)


async def _dispatch_callback(ctx: registry.UpdateContext) -> str:
    data = ctx.callback_data or ""
    try:
        if callbacks.decode(data) is None:
            await ctx.toast(EXPIRED_TAP)
            return "callback:undecodable"
        if ctx.staff is None and not data.startswith(UNKNOWN_OK_CALLBACKS):
            await ctx.toast(UNKNOWN_TAP)
            return "callback:unknown_user"
        handler = registry.callback_handler(data)
        if handler is None:
            await ctx.toast(INACTIVE_TAP)
            return "callback:no_handler"
        try:
            await handler(ctx, callbacks.decode(data))
        except Exception:
            await ctx.toast(ERROR_TOAST)
            raise
        return "callback:" + ":".join(data.split(":")[:2] if data.startswith("n1:") else data.split(":")[:1])
    finally:
        if not ctx.extra.get("toasted"):
            await ctx.toast(DEFAULT_TOAST)


async def greet_unknown(ctx: registry.UpdateContext) -> None:
    """One warm line per unknown person per day (outbox dedupe key)."""
    if ctx.user is None:
        return
    await send_api(ctx.bot, "sendMessage", ctx.user.id, {"text": UNKNOWN_DM, "parse_mode": "HTML"},
                   dedupe_key=f"unknown:{ctx.user.id}:{local_day()}")


async def _dispatch_command(ctx: registry.UpdateContext) -> str:
    name = ctx.command or ""
    if ctx.staff is None and (name not in UNKNOWN_OK_COMMANDS or not ctx.is_private):
        if ctx.is_private:
            await greet_unknown(ctx)
        return "command:unknown_user"
    spec = registry.COMMANDS.get(name)
    if spec is None:
        await ctx.reply(f"🤔 I don't know /{name} yet · try /help", ephemeral=True)
        return "command:unknown"
    scope = "private" if ctx.is_private else "group"
    if scope not in spec.scopes:
        where = "in the ops group" if "group" in spec.scopes else "in a DM with me"
        await ctx.reply(f"↪️ Use /{name} {where}", ephemeral=True)
        return "command:wrong_scope"
    if spec.permission and ctx.staff is not None:
        overrides = await config.role_overrides(ctx.db)
        if not staff_mod.can(ctx.staff, spec.permission, overrides):
            await ctx.reply("🔒 " + staff_mod.denied_message(spec.permission, overrides), ephemeral=True)
            return "command:forbidden"
    ctx.extra["ephemeral_default"] = bool(spec.ephemeral) and not ctx.is_private
    await spec.fn(ctx)
    return f"command:{name}"


async def _dispatch_message(ctx: registry.UpdateContext) -> str:
    m = _obj(ctx.update, "message")
    if not any(k in m for k in CONTENT_KEYS):
        return "message:service"
    if ctx.staff is None:
        if ctx.is_private:
            await greet_unknown(ctx)
        return "message:unknown_user"
    for spec in registry.message_handlers("private" if ctx.is_private else "group"):
        try:
            if await spec.fn(ctx):
                return f"message:{spec.name}"
        except Exception as e:
            logger.error("ops_message_handler_failed", handler=spec.name, error=type(e).__name__)
            await _recover(ctx)
    if ctx.is_private:
        await send_api(ctx.bot, "sendMessage", ctx.chat_id, {"text": "🙂 Try /help to see what I can do"},
                       dedupe_key=f"hint:{ctx.chat_id}:{local_day()}")
    return "message:unhandled"


async def _recover(ctx: registry.UpdateContext) -> None:
    """Roll back a failed handler's work and reload ctx.staff (rollback expires every ORM object in the session),
    so the next handler in the chain sees a usable context."""
    sid = ctx.extra.get("staff_id")
    await ctx.db.rollback()
    if sid is not None:
        ctx.staff = await ctx.db.get(OpsStaff, sid, populate_existing=True)


async def _dispatch_event(ctx: registry.UpdateContext) -> str:
    handlers = list(registry.EVENTS.get(ctx.kind, {}).items())
    for name, fn in handlers:
        try:
            await fn(ctx)
        except Exception as e:
            logger.error("ops_event_handler_failed", handler=name, error=type(e).__name__)
            await _recover(ctx)
    return f"event:{ctx.kind}:{len(handlers)}"


# ---------------------------------------------------------------- gateway's own handlers
def commands_for(staff: Any, scope: str, overrides: Optional[Mapping[str, Any]] = None) -> list[registry.CommandSpec]:
    out = []
    for spec in sorted(registry.COMMANDS.values(), key=lambda s: s.name):
        if not spec.in_menu or scope not in spec.scopes:
            continue
        if spec.permission and not staff_mod.can(staff, spec.permission, overrides):
            continue
        out.append(spec)
    return out


async def _help(ctx: registry.UpdateContext) -> None:
    overrides = await config.role_overrides(ctx.db)
    specs = commands_for(ctx.staff, "private" if ctx.is_private else "group", overrides)
    lines = [f"/{s.name} — {s.description}" for s in specs if s.name not in ("start", "help")]
    body = "\n".join(lines) or "Nothing here yet."
    await ctx.reply(f"🧭 <b>What I can do</b>\n{body}")


async def _on_action(ctx: registry.UpdateContext, cb: callbacks.ActionCb) -> None:
    """Default proposal handler (flows may register their own 'a1'; this one is only used if none is)."""
    d = await actions.decide(ctx.db, cb.action_id, ctx.staff, cb.choice)
    label = {"executed": "✅ Done", "confirmed": "✅ Confirmed", "rejected": "✖️ Rejected", "expired": "⌛ Expired",
             "not_pending": "✓ Already handled"}.get(d.code)
    if label and ctx.chat_id is not None and ctx.message_id is not None:
        who = f" · {ctx.staff.display_name}" if d.code in ("executed", "confirmed", "rejected") else ""
        await send_api(ctx.bot, "editMessageReplyMarkup", ctx.chat_id, {
            "message_id": ctx.message_id,
            "reply_markup": {"inline_keyboard": [[{"text": label + who, "callback_data": "n1:done:"}]]}},
            meta={"superseded": True})
    await ctx.toast(d.message)


async def _on_done(ctx: registry.UpdateContext, cb: Any) -> None:
    await ctx.toast("Already handled ✓")


async def _on_expired(ctx: registry.UpdateContext, cb: Any) -> None:
    await ctx.toast("This request expired")


def register() -> None:
    """Plugin entry point (engine.PLUGIN_MODULES): the gateway's own commands and default callbacks. Idempotent."""
    from app.services.ops.telegram import onboarding, setup
    registry.on_command("help", scopes=("group", "private"), ephemeral=True, description="What I can do")(_help)
    registry.on_callback("n1:done")(_on_done)
    registry.on_callback("n1:expired")(_on_expired)
    if "a1" not in registry.CALLBACKS:
        registry.on_callback("a1")(_on_action)
    setup.register()
    onboarding.register()
