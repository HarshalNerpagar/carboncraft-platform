"""POST /webhooks/telegram (ARCHITECTURE.md §5 "Webhook").

1. Secret: constant-time compare of X-Telegram-Bot-Api-Secret-Token with env TELEGRAM_OPS_WEBHOOK_SECRET.
   Secret not configured → 404 (fail closed, the endpoint looks absent). Wrong secret → 403.
2. Record: INSERT ops_tg_updates ON CONFLICT DO NOTHING. A conflict is a redelivery → 200, nothing else.
   Hub disabled → the row is stored as processed with error "hub_disabled" → 200, nothing else.
3. Handle: media messages go to the worker (arq ``ops_process_update_task``); everything else is dispatched inline
   in a background task the request waits on for at most INLINE_BUDGET_S. A slower handler keeps running (it is
   never cancelled half-way) and the request returns anyway. Telegram always gets a fast 200 once authenticated.
4. Claim: processing starts with ``UPDATE ... SET processed_at = now() WHERE processed_at IS NULL``, so an update
   is handled at most once (web, worker, or the minute sweep for rows nobody claimed within 30 s).

Worker entry points (wired in app/queue/worker.py): ``ops_process_update_task``, ``ops_minute_tick_task``.
"""
from __future__ import annotations

import asyncio
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.database import async_session_maker
from app.models.ops import OpsTgMessage, OpsTgUpdate
from app.services.ops import actions, config, engine
from app.services.ops.telegram import dispatcher, outbox
from app.services.ops.telegram.client import TelegramClient, redact

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Telegram Ops Webhook"])

SECRET_ENV = "TELEGRAM_OPS_WEBHOOK_SECRET"
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
ALLOWED_UPDATES = ["message", "edited_message", "callback_query", "message_reaction", "chat_member", "my_chat_member"]
INLINE_BUDGET_S = 2.0
SWEEP_AFTER_S = 30
SWEEP_WINDOW = timedelta(hours=1)
PRUNE_AFTER = timedelta(days=30)

_background: set[asyncio.Task] = set()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def secret_ok(provided: Optional[str], expected: Optional[str]) -> bool:
    if not expected:
        return False
    return hmac.compare_digest((provided or "").encode("utf-8"), expected.encode("utf-8"))


def _ok(**extra: Any) -> JSONResponse:
    return JSONResponse({"ok": True, **extra})


@router.post("/telegram")
async def telegram_webhook(request: Request) -> JSONResponse:
    expected = os.environ.get(SECRET_ENV, "")
    if not expected:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    if not secret_ok(request.headers.get(SECRET_HEADER), expected):
        logger.warning("ops_tg_webhook_bad_secret")
        return JSONResponse({"detail": "Forbidden"}, status_code=403)
    try:
        update = await request.json()
    except ValueError:
        return _ok(ignored="bad_json")
    if not isinstance(update, dict) or not isinstance(update.get("update_id"), int):
        return _ok(ignored="no_update_id")
    uid = int(update["update_id"])
    kind, from_id, chat_id = dispatcher.summarize(update)
    try:
        async with async_session_maker() as db:
            enabled = await config.is_enabled(db)
            now = utcnow()
            values: dict[str, Any] = dict(update_id=uid, kind=(kind or "unknown")[:32], from_user_id=from_id,
                                          chat_id=chat_id, received_at=now, payload=dispatcher.trim_update(update))
            if not enabled:
                values.update(processed_at=now, error="hub_disabled")
            inserted = await db.scalar(pg_insert(OpsTgUpdate).values(**values)
                                       .on_conflict_do_nothing(index_elements=["update_id"])
                                       .returning(OpsTgUpdate.update_id))
            await db.commit()
    except Exception as e:  # DB trouble: never make Telegram retry-storm us
        logger.error("ops_tg_webhook_record_failed", error=type(e).__name__)
        return _ok(recorded=False)
    if inserted is None:
        return _ok(duplicate=True)
    if not enabled:
        return _ok(disabled=True)
    if dispatcher.should_defer(update):
        try:
            await dispatcher.ENQUEUE("ops_process_update_task", uid)
            return _ok(deferred=True)
        except Exception as e:
            logger.warning("ops_tg_defer_failed_inline", error=type(e).__name__)
    task = asyncio.create_task(process_update(uid))
    _background.add(task)
    task.add_done_callback(_background.discard)
    done, _ = await asyncio.wait({task}, timeout=INLINE_BUDGET_S)
    if not done:
        logger.warning("ops_tg_update_over_budget", update_id=uid, kind=kind)
        return _ok(slow=True)
    return _ok()


async def process_update(update_id: int, *, deferred: bool = False, claim: bool = True,
                         bot: Optional[TelegramClient] = None) -> str:
    """Claim the stored update and dispatch it. Never raises.

    deferred: running in the worker (handlers see ctx.extra["deferred"] = True and may do slow work).
    claim=False: a deliberate re-run (ctx.defer("redispatch")) of an update that was already claimed."""
    async with async_session_maker() as db:
        now = utcnow()
        if not claim:
            payload = await db.scalar(select(OpsTgUpdate.payload).where(OpsTgUpdate.update_id == update_id))
            await db.execute(update(OpsTgUpdate).where(OpsTgUpdate.update_id == update_id,
                                                       OpsTgUpdate.processed_at.is_(None)).values(processed_at=now))
        else:
            payload = await db.scalar(update(OpsTgUpdate).where(OpsTgUpdate.update_id == update_id,
                                                                OpsTgUpdate.processed_at.is_(None))
                                      .values(processed_at=now).returning(OpsTgUpdate.payload))
        await db.commit()
        if payload is None:
            return "not_claimed"
        bot = bot or outbox.get_bot()
        if bot is None:
            await _record_error(db, update_id, "no_bot_token")
            return "no_bot"
        try:
            outcome = await dispatcher.handle_update(db, bot, payload, deferred=deferred)
            await db.commit()
        except Exception as e:
            await db.rollback()
            err = redact(f"{type(e).__name__}: {e}")[:500]
            logger.error("ops_tg_update_failed", update_id=update_id, error=err[:200])
            await _record_error(db, update_id, err)
            return "error"
        logger.info("ops_tg_update", update_id=update_id, outcome=outcome)
        return outcome


async def _record_error(db: Any, update_id: int, err: str) -> None:
    try:
        await db.execute(update(OpsTgUpdate).where(OpsTgUpdate.update_id == update_id).values(error=err))
        await db.commit()
    except Exception:
        await db.rollback()


# ---------------------------------------------------------------- worker side
async def ops_process_update_task(ctx: Any, update_id: int, redispatch: bool = False) -> None:
    """arq: handle one stored update in the worker (media messages; redispatch=True for ctx.defer("redispatch"))."""
    async with async_session_maker() as db:
        if not await config.is_enabled(db):
            return
    await process_update(int(update_id), deferred=True, claim=not redispatch)


async def sweep_unprocessed(db: Any, *, now: Optional[datetime] = None, limit: int = 20) -> int:
    """Handle updates nobody claimed (web process died, arq enqueue lost). Last hour only: older taps are stale."""
    now = now or utcnow()
    ids = (await db.scalars(select(OpsTgUpdate.update_id).where(
        OpsTgUpdate.processed_at.is_(None), OpsTgUpdate.received_at < now - timedelta(seconds=SWEEP_AFTER_S),
        OpsTgUpdate.received_at > now - SWEEP_WINDOW).order_by(OpsTgUpdate.update_id).limit(limit))).all()
    await db.commit()
    for uid in ids:
        await process_update(int(uid), deferred=True)
    return len(ids)


async def expire_proposals(db: Any, *, now: Optional[datetime] = None) -> list[str]:
    """actions.expire_due + swap the buttons of their messages for a single '⌛ Expired' (via the outbox)."""
    ids = await actions.expire_due(db, now=now, commit=False)
    if ids:
        msgs = (await db.scalars(select(OpsTgMessage).where(OpsTgMessage.action_id.in_(ids),
                                                            OpsTgMessage.superseded.is_(False)))).all()
        for m in msgs:
            await engine.enqueue_outbox(db, "editMessageReplyMarkup", m.chat_id, {
                "message_id": m.message_id,
                "reply_markup": {"inline_keyboard": [[{"text": "⌛ Expired", "callback_data": "n1:expired:"}]]}},
                dedupe_key=f"expired:{m.action_id}:{m.chat_id}:{m.message_id}", priority=6,
                meta={"superseded": True})
    await db.commit()
    return ids


async def _run_scheduler(db: Any, now: datetime) -> None:
    try:
        from app.services.ops import scheduler
    except ModuleNotFoundError as e:
        if e.name in ("app.services.ops.scheduler",):
            return                                     # core scheduler not merged yet: nothing registered
        raise
    await scheduler.run_minute(db, now)


async def ops_minute_tick_task(ctx: Any) -> None:
    """arq cron, each minute: expire proposals, scheduler.run_minute (reminders, intake, digests registered by
    flows/brain), re-queue stuck outbox rows, sweep unclaimed updates, daily prune. No-op unless hub.enabled."""
    async with async_session_maker() as db:
        if not await config.is_enabled(db):
            return
        now = utcnow()
        try:
            engine.load_plugins()
        except Exception as e:
            logger.error("ops_plugins_load_failed", error=type(e).__name__)
        steps = (("expire", lambda: expire_proposals(db, now=now)),
                 ("scheduler", lambda: _run_scheduler(db, now)),
                 ("outbox_recover", lambda: outbox.recover_stuck(db, now=now)),
                 ("sweep", lambda: sweep_unprocessed(db, now=now)))
        for name, step in steps:
            try:
                await step()
            except Exception as e:
                await db.rollback()
                logger.error("ops_minute_step_failed", step=name, error=f"{type(e).__name__}: {e}"[:200])
        if now.hour == 21 and now.minute == 30:        # 03:00 IST
            try:
                await db.execute(delete(OpsTgUpdate).where(OpsTgUpdate.received_at < now - PRUNE_AFTER))
                await db.commit()
            except Exception:
                await db.rollback()
