"""Durable Telegram sender: drains ops_outbox (ARCHITECTURE.md §2, §5; INTERFACES.md §0, §11).

Rows are written by engine.enqueue_outbox inside business transactions. This module is the only place that turns
them into Bot API calls, never inside a business transaction:

    claim (status queued → sending, attempts + 1, commit) → call Telegram → finish (sent | queued again | failed | dead)

Rate limits (Telegram: ~30 msg/s overall, ~1 msg/s per chat, 20 msg/min per group):
- global ≤ 25 calls/s, per chat ≤ 1 visible call/s, any group ≤ 18 visible calls/min including edits and pins;
- accounting is in-process (this worker) plus DB-backed (rows sent in the last 60 s, any process), so the web
  process (``send_now``) and the worker (``drain``) share one budget per group.
  For sent rows ``next_attempt_at`` holds the actual send time (that is what the DB accounting reads).

Errors: RetryAfter → this row and every queued row of that chat wait retry_after; MessageNotModified → sent;
"message to edit not found" → failed + ``on_edit_target_missing`` hooks (flows re-post the card); other 4xx → retried
then dead after PERMANENT_ATTEMPTS (``meta.best_effort`` → dead at once); 5xx / network → backoff, dead after
MAX_ATTEMPTS. Quiet hours: group sends are silent (``disable_notification``) unless ``meta.urgent`` or the 🚨 topic.

``meta`` keys read here (all optional):
- ``register = {kind, order_id, action_id, stage, render_hash}`` (flows contract): after a successful send, insert
  that ops_tg_messages row (chat_id + message_id from the result, thread_id = row.thread_id). Flows owns every other
  bookkeeping step for those rows (superseded, edited_at);
- gateway-owned rows: top-level kind / order_id / action_id / stage / render_hash, supersedes (message id or list),
  superseded (on edits);
- urgent (rings in quiet hours), best_effort (dead at the first 4xx), pin (pin the sent message silently);
- ephemeral_fallback_dm = user id (brain contract): a send whose payload carries ``ephemeral_message_parameters`` goes
  to that user's DM instead when ``hub.flags.ephemeral`` is off, and is re-queued once as a DM when Telegram refuses
  the ephemeral send (4xx).
Payload files: ``photo`` (or document/video/...) = {"_b64": "...", "filename": "x.jpg", "mime": "image/jpeg"} is
uploaded as multipart (decoded to the (filename, bytes, mime) tuple the client accepts).
"""
from __future__ import annotations

import os
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Any, Awaitable, Callable, Mapping, Optional
from uuid import UUID

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsOutbox, OpsTgMessage
from app.services.ops import config
from app.services.ops.telegram.client import (BadRequest, ChatMigrated, Conflict, Forbidden, MessageNotModified,
                                              NotFound, RetryAfter, TelegramClient, TelegramError, Unauthorized,
                                              redact)

logger = structlog.get_logger(__name__)

GLOBAL_PER_S = 25
PER_CHAT_INTERVAL_S = 1.0
GROUP_PER_MIN = 18
TICK_BUDGET_S = 0.8
PERMANENT_ATTEMPTS = 3          # 4xx: give up after this many attempts
MAX_ATTEMPTS = 8                # 5xx / network: give up after this many attempts
STUCK_SENDING_S = 120
LOOP_RUN_S = 55.0               # ops_outbox_tick_task runs once a minute and drains in a loop for this long
LOOP_INTERVAL_S = 0.5           # a row left in 'sending' (process died mid-call) is re-queued after this

SEND_METHODS = frozenset({"sendMessage", "sendPhoto", "sendDocument", "sendVideo", "sendAnimation", "sendAudio",
                          "sendVoice", "sendSticker", "sendMediaGroup", "sendRichMessage", "sendPoll",
                          "sendLocation", "copyMessage", "forwardMessage"})
EDIT_METHODS = frozenset({"editMessageText", "editMessageReplyMarkup", "editMessageCaption", "editMessageMedia"})
VISIBLE_METHODS = SEND_METHODS | EDIT_METHODS | {"pinChatMessage"}
_EDIT_MISSING = ("message to edit not found", "message can't be edited", "message_id_invalid",
                 "message to be replied not found")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- bot (one per process)
_bot: Optional[TelegramClient] = None
_warned_no_token = False


def get_bot() -> Optional[TelegramClient]:
    """The process-wide client from env TELEGRAM_OPS_BOT_TOKEN (None when unset). Tests call set_bot(FakeBot())."""
    global _bot, _warned_no_token
    if _bot is None:
        if not os.environ.get("TELEGRAM_OPS_BOT_TOKEN"):
            if not _warned_no_token:
                logger.warning("ops_telegram_token_missing")
                _warned_no_token = True
            return None
        _bot = TelegramClient.from_env()
    return _bot


def set_bot(bot: Optional[TelegramClient]) -> None:
    global _bot
    _bot = bot


# ---------------------------------------------------------------- quiet hours (pure)
def _hhmm(s: str) -> dtime:
    h, m = str(s).split(":")
    return dtime(int(h), int(m))


def in_quiet_hours(now: datetime, quiet: Mapping[str, str], tz: str = "Asia/Kolkata") -> bool:
    """True when `now` (aware) falls in [start, end) local time; handles windows across midnight."""
    try:
        start, end = _hhmm(quiet["start"]), _hhmm(quiet["end"])
    except (KeyError, ValueError, TypeError):
        return False
    try:
        from zoneinfo import ZoneInfo
        local = now.astimezone(ZoneInfo(tz)).time()
    except Exception:
        local = now.astimezone(timezone(timedelta(hours=5, minutes=30))).time()
    if start == end:
        return False
    if start < end:
        return start <= local < end
    return local >= start or local < end


# ---------------------------------------------------------------- rate limiting
@dataclass
class Usage:
    """DB-backed view of one chat over the last 60 s (rows sent by any process)."""
    sent_last_min: int = 0
    last_age_s: Optional[float] = None


class Limiter:
    """In-process accounting. `wait()` returns seconds to wait (0 = go). Injectable clock for tests."""

    def __init__(self, clock: Callable[[], float] = time.monotonic,
                 global_per_s: int = GLOBAL_PER_S, chat_interval_s: float = PER_CHAT_INTERVAL_S,
                 group_per_min: int = GROUP_PER_MIN) -> None:
        self.clock = clock
        self.global_per_s, self.chat_interval_s, self.group_per_min = global_per_s, chat_interval_s, group_per_min
        self._global: deque[float] = deque()
        self._chat_last: dict[int, float] = {}
        self._group: dict[int, deque[float]] = {}
        self._blocked: dict[int, float] = {}

    def reset(self) -> None:
        self._global.clear(); self._chat_last.clear(); self._group.clear(); self._blocked.clear()

    def block(self, chat_id: Optional[int], seconds: float) -> None:
        if chat_id is not None:
            self._blocked[chat_id] = max(self._blocked.get(chat_id, 0.0), self.clock() + seconds)

    def wait(self, chat_id: Optional[int], visible: bool = True, usage: Optional[Usage] = None) -> float:
        now = self.clock()
        while self._global and now - self._global[0] >= 1.0:
            self._global.popleft()
        waits = [0.0]
        if len(self._global) >= self.global_per_s:
            waits.append(1.0 - (now - self._global[0]))
        if chat_id is None:
            return max(waits)
        waits.append(self._blocked.get(chat_id, 0.0) - now)
        if not visible:
            return max(waits)
        last = self._chat_last.get(chat_id)
        if last is not None:
            waits.append(self.chat_interval_s - (now - last))
        if usage is not None and usage.last_age_s is not None:
            waits.append(self.chat_interval_s - usage.last_age_s)
        if chat_id < 0:
            q = self._group.setdefault(chat_id, deque())
            while q and now - q[0] >= 60.0:
                q.popleft()
            n = max(len(q), usage.sent_last_min if usage else 0)
            if n >= self.group_per_min:
                waits.append(60.0 - (now - q[0]) if q else 1.0)
        return max(0.0, max(waits))

    def note(self, chat_id: Optional[int], visible: bool = True) -> None:
        now = self.clock()
        self._global.append(now)
        if chat_id is None or not visible:
            return
        self._chat_last[chat_id] = now
        if chat_id < 0:
            self._group.setdefault(chat_id, deque()).append(now)


LIMITER = Limiter()


async def db_usage(db: AsyncSession, chat_id: Optional[int], now: Optional[datetime] = None) -> Usage:
    if chat_id is None:
        return Usage()
    now = now or utcnow()
    n, last = (await db.execute(
        select(func.count(), func.max(OpsOutbox.next_attempt_at))
        .where(OpsOutbox.chat_id == chat_id, OpsOutbox.status == "sent", OpsOutbox.method.in_(VISIBLE_METHODS),
               OpsOutbox.next_attempt_at > now - timedelta(seconds=60)))).one()
    return Usage(int(n or 0), max(0.0, (now - last).total_seconds()) if last else None)


# ---------------------------------------------------------------- hooks
EditMissingHook = Callable[[AsyncSession, OpsOutbox], Awaitable[None]]
_EDIT_MISSING_HOOKS: list[EditMissingHook] = []


def on_edit_target_missing(fn: EditMissingHook) -> EditMissingHook:
    """Register fn(db, outbox_row) called after an edit failed because the message is gone (deleted, too old).
    Typical use (flows): re-post the order card and register the new message. The hook may enqueue outbox rows;
    the gateway commits after all hooks ran. Idempotent."""
    if fn not in _EDIT_MISSING_HOOKS:
        _EDIT_MISSING_HOOKS.append(fn)
    return fn


def clear_hooks() -> None:
    """Tests only."""
    _EDIT_MISSING_HOOKS.clear()


# ---------------------------------------------------------------- one row
@dataclass
class Outcome:
    status: str                      # sent | queued | failed | dead | skipped
    result: Any = None
    error: Optional[str] = None
    retry_after: Optional[int] = None


@dataclass
class DrainStats:
    sent: int = 0
    deferred: int = 0       # rate-limited this pass (still queued)
    retried: int = 0        # sent back to queued after an error
    failed: int = 0
    dead: int = 0
    chats_blocked: list[int] = field(default_factory=list)


def _is_edit_missing(e: TelegramError) -> bool:
    d = (e.description or "").lower()
    return isinstance(e, BadRequest) and any(s in d for s in _EDIT_MISSING)


INLINE_FILE_FIELDS = ("photo", "document", "video", "animation", "audio", "voice")


def decode_inline_files(params: dict[str, Any]) -> dict[str, Any]:
    """{"_b64": "<base64>", "filename": "x.jpg", "mime": "image/jpeg"} → (filename, bytes, mime), the tuple
    client.send_photo / send_document upload as multipart. Other values pass through unchanged."""
    import base64
    out = dict(params)
    for k in INLINE_FILE_FIELDS:
        v = out.get(k)
        if isinstance(v, Mapping) and "_b64" in v:
            data = base64.b64decode(v["_b64"])
            name = str(v.get("filename") or f"{k}.bin")
            out[k] = (name, data, v["mime"]) if v.get("mime") else (name, data)
    return out


def _call_params(row: OpsOutbox, hub: config.HubConfig, now: datetime) -> dict[str, Any]:
    params = decode_inline_files(dict(row.payload or {}))
    meta = row.meta or {}
    if row.chat_id is not None:
        params.setdefault("chat_id", row.chat_id)
    if row.method in SEND_METHODS:
        if row.thread_id is not None:
            params.setdefault("message_thread_id", row.thread_id)
        chat = params.get("chat_id")
        if (isinstance(chat, int) and chat < 0 and not meta.get("urgent")
                and (row.thread_id is None or row.thread_id != hub.topic("escalations"))
                and in_quiet_hours(now, hub.quiet_hours, hub.timezone)):
            params.setdefault("disable_notification", True)
        if not hub.flag("ephemeral"):
            dm = ephemeral_dm_params(params, meta)
            if dm is not None:
                return dm
    return params


_EPHEMERAL_ONLY = ("ephemeral_message_parameters", "reply_parameters", "message_thread_id", "disable_notification")


def ephemeral_dm_params(params: Mapping[str, Any], meta: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    """The DM form of an ephemeral group send (``meta.ephemeral_fallback_dm`` = user id), or None."""
    uid = meta.get("ephemeral_fallback_dm")
    if not uid or not str(uid).lstrip("-").isdigit() or "ephemeral_message_parameters" not in params:
        return None
    out = {k: v for k, v in params.items() if k not in _EPHEMERAL_ONLY}
    out["chat_id"] = int(uid)
    return out


def _trim_result(result: Any) -> dict[str, Any]:
    if isinstance(result, dict):
        out = {k: result[k] for k in ("message_id", "message_thread_id") if k in result}
        if isinstance(result.get("chat"), dict):
            out["chat_id"] = result["chat"].get("id")
        return out or {"ok": True}
    return {"ok": True, "value": result if isinstance(result, (bool, int, str)) else None}


def _as_uuid(v: Any) -> Optional[UUID]:
    if v is None or isinstance(v, UUID):
        return v
    try:
        return UUID(str(v))
    except ValueError:
        return None


def _ids(v: Any) -> list[int]:
    if v is None:
        return []
    vs = v if isinstance(v, (list, tuple)) else [v]
    return [int(x) for x in vs if str(x).lstrip("-").isdigit()]


def registration(row_method: str, meta: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    """What to insert into ops_tg_messages after a successful send, or None.

    Flows contract: ``meta.register = {kind, order_id, action_id, stage, render_hash}``.
    Gateway's own rows (welcome pins, approval cards): top-level ``meta.kind`` (+ stage/render_hash/action_id)."""
    if row_method not in SEND_METHODS:
        return None
    reg = meta.get("register")
    if isinstance(reg, Mapping) and reg.get("kind"):
        return dict(reg)
    if meta.get("kind"):
        return {k: meta.get(k) for k in ("kind", "order_id", "action_id", "stage", "render_hash")}
    return None


async def _register(db: AsyncSession, row: OpsOutbox, params: Mapping[str, Any], result: Any, now: datetime) -> None:
    """ops_tg_messages bookkeeping in a SAVEPOINT: a registry problem never un-sends a message.

    Sends: insert the registry row described by ``registration()``. Gateway-owned rows only (top-level meta.kind):
    ``meta.supersedes`` marks older messages superseded, and edits refresh edited_at / render_hash / stage.
    Rows registered through ``meta.register`` (flows) get no further bookkeeping here: flows owns it."""
    meta = row.meta or {}
    chat = params.get("chat_id")
    reg = registration(row.method, meta)
    try:
        async with db.begin_nested():
            if reg is not None and isinstance(result, dict) and result.get("message_id"):
                chat = (result.get("chat") or {}).get("id", chat)
                await db.execute(pg_insert(OpsTgMessage).values(
                    chat_id=chat, message_id=int(result["message_id"]),
                    thread_id=row.thread_id if row.thread_id is not None else result.get("message_thread_id"),
                    kind=str(reg["kind"])[:16], order_id=_as_uuid(reg.get("order_id")) or row.order_id,
                    action_id=reg.get("action_id"), stage=reg.get("stage"), render_hash=reg.get("render_hash"),
                    created_at=now, superseded=False,
                ).on_conflict_do_nothing(index_elements=["chat_id", "message_id"]))
                old = _ids(meta.get("supersedes")) if meta.get("kind") else []
                if old:
                    await db.execute(update(OpsTgMessage).where(OpsTgMessage.chat_id == chat,
                                                                OpsTgMessage.message_id.in_(old))
                                     .values(superseded=True))
            elif (row.method in EDIT_METHODS and params.get("message_id") is not None
                  and (meta.get("kind") or meta.get("superseded"))):
                values: dict[str, Any] = {"edited_at": now}
                for k in ("render_hash", "stage"):
                    if meta.get(k) is not None:
                        values[k] = meta[k]
                if meta.get("superseded"):
                    values["superseded"] = True
                await db.execute(update(OpsTgMessage).where(OpsTgMessage.chat_id == chat,
                                                            OpsTgMessage.message_id == int(params["message_id"]))
                                 .values(**values))
    except Exception as e:  # pragma: no cover - defensive
        logger.warning("ops_outbox_register_failed", outbox_id=row.id, error=type(e).__name__)


def strip_styles(markup: Any) -> Any:
    """Inline keyboard without the 9.4 `style` / `icon_custom_emoji_id` fields (fallback for older servers)."""
    if not isinstance(markup, dict) or not isinstance(markup.get("inline_keyboard"), list):
        return markup
    rows = [[{k: v for k, v in b.items() if k not in ("style", "icon_custom_emoji_id")} if isinstance(b, dict) else b
             for b in row] for row in markup["inline_keyboard"]]
    return dict(markup, inline_keyboard=rows)


async def call_with_fallback(bot: TelegramClient, method: str, params: Mapping[str, Any]) -> Any:
    """bot.call, retried once with plain buttons if Telegram rejects a coloured/emoji button."""
    try:
        return await bot.call(method, **params)
    except BadRequest as e:
        markup = params.get("reply_markup")
        d = (e.description or "").lower()
        if (isinstance(e, MessageNotModified) or strip_styles(markup) == markup
                or not any(w in d for w in ("button", "keyboard", "style", "reply markup", "reply_markup"))):
            raise
        return await bot.call(method, **dict(params, reply_markup=strip_styles(markup)))


async def _finish(db: AsyncSession, row_id: int, **values: Any) -> None:
    await db.execute(update(OpsOutbox).where(OpsOutbox.id == row_id).values(**values))


async def process_row(db: AsyncSession, bot: TelegramClient, row_id: int, *, hub: Optional[config.HubConfig] = None,
                      limiter: Optional[Limiter] = None, now: Optional[datetime] = None) -> Outcome:
    """Claim one queued row, call Telegram, record the outcome. Commits. The caller has checked rate limits."""
    limiter = limiter or LIMITER
    hub = hub or await config.hub(db)
    t = now or utcnow()
    claimed = await db.scalar(update(OpsOutbox).where(OpsOutbox.id == row_id, OpsOutbox.status == "queued")
                              .values(status="sending", attempts=OpsOutbox.attempts + 1, next_attempt_at=t)
                              .returning(OpsOutbox.id))
    if claimed is None:
        await db.commit()
        return Outcome("skipped")
    row = await db.get(OpsOutbox, row_id, populate_existing=True)
    await db.commit()                                   # no Telegram call inside a transaction
    assert row is not None
    params = _call_params(row, hub, t)
    chat = params.get("chat_id") if isinstance(params.get("chat_id"), int) else row.chat_id
    meta = dict(row.meta or {})
    limiter.note(chat, row.method in VISIBLE_METHODS)
    try:
        result = await call_with_fallback(bot, row.method, params)
    except MessageNotModified:
        await _finish(db, row_id, status="sent", result={"not_modified": True}, last_error=None)
        await db.commit()
        return Outcome("sent", {"not_modified": True})
    except RetryAfter as e:
        wait = max(1, e.retry_after)
        until = utcnow() + timedelta(seconds=wait)
        limiter.block(chat, wait)
        await _finish(db, row_id, status="queued", next_attempt_at=until, last_error=f"retry_after {wait}s")
        if chat is not None:
            await db.execute(update(OpsOutbox).where(OpsOutbox.chat_id == chat, OpsOutbox.status == "queued",
                                                     OpsOutbox.next_attempt_at < until).values(next_attempt_at=until))
        await db.commit()
        logger.info("ops_outbox_retry_after", chat_id=chat, seconds=wait)
        return Outcome("queued", error="retry_after", retry_after=wait)
    except ChatMigrated as e:
        new = e.migrate_to_chat_id
        await _finish(db, row_id, status="queued", next_attempt_at=utcnow(), last_error="chat migrated")
        if new and chat is not None:
            await db.execute(update(OpsOutbox).where(OpsOutbox.chat_id == chat, OpsOutbox.status == "queued")
                             .values(chat_id=new))
            if hub.chat_id == chat:
                await config.patch(db, "hub", {"chat_id": new}, updated_by="outbox", commit=False)
        await db.commit()
        return Outcome("queued", error="chat_migrated")
    except TelegramError as e:
        err = redact(f"{type(e).__name__}: {e.description}")[:500]
        if row.method in EDIT_METHODS and _is_edit_missing(e):
            await _finish(db, row_id, status="failed", last_error=f"edit_target_missing: {err}")
            if params.get("message_id") is not None and chat is not None and meta.get("kind"):
                await db.execute(update(OpsTgMessage).where(OpsTgMessage.chat_id == chat,
                                                            OpsTgMessage.message_id == int(params["message_id"]))
                                 .values(superseded=True))
            await db.commit()
            await _run_edit_missing_hooks(db, row)
            return Outcome("failed", error=err)
        if (row.method in SEND_METHODS and isinstance(e, (BadRequest, Forbidden))
                and ephemeral_dm_params(params, meta) is not None):
            # the ephemeral send was refused (old client, rights, ...): deliver it once as a DM instead
            payload = {k: v for k, v in (row.payload or {}).items() if k not in _EPHEMERAL_ONLY}
            await _finish(db, row_id, status="queued", chat_id=int(meta["ephemeral_fallback_dm"]), thread_id=None,
                          payload=payload, next_attempt_at=utcnow(), last_error=f"ephemeral_fallback_dm: {err}"[:500])
            await db.commit()
            return Outcome("queued", error="ephemeral_fallback_dm")
        permanent = isinstance(e, (BadRequest, Forbidden, NotFound, Unauthorized, Conflict))
        attempts = int(row.attempts or 1)
        if meta.get("best_effort") or attempts >= (PERMANENT_ATTEMPTS if permanent else MAX_ATTEMPTS):
            await _finish(db, row_id, status="dead", last_error=err)
            await db.commit()
            logger.warning("ops_outbox_dead", outbox_id=row_id, method=row.method, error=err[:200])
            return Outcome("dead", error=err)
        backoff = 30 * attempts if permanent else min(2 ** attempts, 300)
        await _finish(db, row_id, status="queued", next_attempt_at=utcnow() + timedelta(seconds=backoff),
                      last_error=err)
        await db.commit()
        return Outcome("queued", error=err)
    except Exception as e:  # a bug or unexpected transport problem: back off, never lose the row
        err = redact(f"{type(e).__name__}: {e}")[:500]
        attempts = int(row.attempts or 1)
        status = "dead" if attempts >= MAX_ATTEMPTS else "queued"
        await _finish(db, row_id, status=status, last_error=err,
                      next_attempt_at=utcnow() + timedelta(seconds=min(2 ** attempts, 300)))
        await db.commit()
        logger.error("ops_outbox_unexpected", outbox_id=row_id, error=err[:200])
        return Outcome(status, error=err)
    sent_at = utcnow()
    await _finish(db, row_id, status="sent", result=_trim_result(result), last_error=None, next_attempt_at=sent_at)
    await _register(db, row, params, result, sent_at)
    await db.commit()
    if meta.get("pin") and isinstance(result, dict) and result.get("message_id") and chat is not None:
        try:
            limiter.note(chat, True)
            await bot.pin_chat_message(chat, int(result["message_id"]), disable_notification=True)
        except TelegramError as e:
            logger.info("ops_outbox_pin_failed", error=str(e)[:200])
    return Outcome("sent", result)


async def _run_edit_missing_hooks(db: AsyncSession, row: OpsOutbox) -> None:
    for fn in list(_EDIT_MISSING_HOOKS):
        try:
            await fn(db, row)
            await db.commit()
        except Exception as e:
            await db.rollback()
            logger.error("ops_edit_missing_hook_failed", hook=getattr(fn, "__name__", "?"), error=type(e).__name__)


# ---------------------------------------------------------------- drain + interactive send
async def drain(db: AsyncSession, *, budget_s: float = TICK_BUDGET_S, bot: Optional[TelegramClient] = None,
                limiter: Optional[Limiter] = None, now: Optional[datetime] = None, batch: int = 100) -> DrainStats:
    """Send due queued rows by priority (lower first), then id, within `budget_s` seconds."""
    stats = DrainStats()
    bot = bot or get_bot()
    if bot is None:
        return stats
    limiter = limiter or LIMITER
    started = time.monotonic()
    t = now or utcnow()
    hub = await config.hub(db)
    rows = (await db.execute(select(OpsOutbox.id, OpsOutbox.chat_id, OpsOutbox.method)
                             .where(OpsOutbox.status == "queued", OpsOutbox.channel == "telegram",
                                    OpsOutbox.next_attempt_at <= t)
                             .order_by(OpsOutbox.priority, OpsOutbox.id).limit(batch))).all()
    await db.commit()
    skip: set[Optional[int]] = set()
    usage: dict[int, Usage] = {}
    for row_id, chat, method in rows:
        if time.monotonic() - started > budget_s:
            break
        if chat in skip:
            stats.deferred += 1
            continue
        visible = method in VISIBLE_METHODS
        if visible and chat is not None and chat not in usage:
            usage[chat] = await db_usage(db, chat, now)
        if limiter.wait(chat, visible, usage.get(chat)) > 0:
            if chat is not None:
                skip.add(chat)
                stats.chats_blocked.append(chat)
            stats.deferred += 1
            if chat is None:
                break                                   # global limit reached: stop this pass
            continue
        out = await process_row(db, bot, row_id, hub=hub, limiter=limiter, now=now)
        if out.status == "sent":
            stats.sent += 1
            if visible and chat is not None:
                u = usage.setdefault(chat, Usage())
                usage[chat] = Usage(u.sent_last_min + 1, 0.0)
        elif out.status == "queued":
            stats.retried += 1
            if out.retry_after:
                skip.add(chat)
        elif out.status == "failed":
            stats.failed += 1
        elif out.status == "dead":
            stats.dead += 1
    return stats


async def send_now(db: AsyncSession, method: str, chat_id: Optional[int], payload: Mapping[str, Any], *,
                   thread_id: Optional[int] = None, order_id: Optional[UUID] = None,
                   meta: Optional[Mapping[str, Any]] = None, priority: int = 1, dedupe_key: Optional[str] = None,
                   bot: Optional[TelegramClient] = None, limiter: Optional[Limiter] = None) -> Optional[Any]:
    """Interactive path: queue durably, then send at once if the rate budget allows. Commits `db`.

    Returns the Telegram result (e.g. the Message dict) when sent now; None when it stays queued for the drain
    (rate limit, retry) or was a dedupe hit. Use a session without pending business work."""
    from app.services.ops import engine
    rid = await engine.enqueue_outbox(db, method, chat_id, payload, thread_id=thread_id, order_id=order_id,
                                      dedupe_key=dedupe_key, priority=priority, meta=meta)
    await db.commit()
    if rid is None:
        return None
    bot = bot or get_bot()
    if bot is None:
        return None
    limiter = limiter or LIMITER
    visible = method in VISIBLE_METHODS
    u = await db_usage(db, chat_id) if visible else None
    if limiter.wait(chat_id, visible, u) > 0:
        await db.commit()
        return None
    out = await process_row(db, bot, rid, limiter=limiter)
    return out.result if out.status == "sent" else None


# ---------------------------------------------------------------- maintenance + arq
async def recover_stuck(db: AsyncSession, *, now: Optional[datetime] = None) -> int:
    """Rows left in 'sending' by a process that died mid-call go back to the queue (a rare double send is
    preferred over a lost card)."""
    now = now or utcnow()
    ids = (await db.scalars(update(OpsOutbox).where(OpsOutbox.status == "sending",
                                                    OpsOutbox.next_attempt_at < now - timedelta(seconds=STUCK_SENDING_S))
                            .values(status="queued", next_attempt_at=now).returning(OpsOutbox.id))).all()
    await db.commit()
    return len(ids)


async def backlog(db: AsyncSession) -> dict[str, Any]:
    """Counts for /status: queued, sending, dead (24 h), oldest queued age in seconds, last error."""
    since = utcnow() - timedelta(hours=24)
    rows = dict((await db.execute(select(OpsOutbox.status, func.count()).where(
        (OpsOutbox.status.in_(("queued", "sending"))) | (OpsOutbox.created_at > since)).group_by(OpsOutbox.status))).all())
    oldest = await db.scalar(select(func.min(OpsOutbox.created_at)).where(OpsOutbox.status == "queued"))
    last_err = (await db.execute(select(OpsOutbox.last_error, OpsOutbox.method).where(OpsOutbox.last_error.is_not(None))
                                 .order_by(OpsOutbox.id.desc()).limit(1))).first()
    return {"queued": int(rows.get("queued", 0)), "sending": int(rows.get("sending", 0)),
            "dead_24h": int(rows.get("dead", 0)), "failed_24h": int(rows.get("failed", 0)),
            "sent_24h": int(rows.get("sent", 0)),
            "oldest_queued_s": int((utcnow() - oldest).total_seconds()) if oldest else 0,
            "last_error": f"{last_err[1]}: {last_err[0]}"[:160] if last_err else None}


async def ops_outbox_tick_task(ctx: Any, *, run_for_s: float = LOOP_RUN_S, interval_s: float = LOOP_INTERVAL_S) -> None:
    """arq cron, once a minute: drain every `interval_s` (each pass within TICK_BUDGET_S) for `run_for_s` seconds.

    One long-lived job per minute instead of a cron every second: arq starts cron jobs ~1 s late and logs two lines
    per run (172k lines/day at 1/s). Effective latency for queued rows is ≤ interval_s. Returns at once (and stops
    mid-loop within ~30 s cache time) when ops_config.hub.enabled is off."""
    import asyncio
    from app.core.database import async_session_maker
    started = time.monotonic()
    while time.monotonic() - started < run_for_s:
        t0 = time.monotonic()
        async with async_session_maker() as db:
            if not await config.is_enabled(db):
                return
            try:
                await drain(db, budget_s=TICK_BUDGET_S)
            except Exception as e:
                await db.rollback()
                logger.error("ops_outbox_drain_failed", error=f"{type(e).__name__}: {e}"[:200])
        await asyncio.sleep(max(0.05, interval_s - (time.monotonic() - t0)))
