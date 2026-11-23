"""Private replies inside the group (ARCHITECTURE.md §5 "Ephemeral").

Bot API 10.2+: a message sent to a group with ``ephemeral_message_parameters = {receiver_user_id, callback_query_id?}``
is visible only to that member (T1 §3.2). It is not guaranteed to arrive and old clients may not show it, so:

1. try the ephemeral send in the group (same topic);
2. on any Telegram error, fall back to a DM to that person, and leave a one-line pointer in the group
   ("📬 Sent to your DM") unless the caller is answering a button tap (it toasts instead);
3. if the DM also fails (they never pressed Start), post one short line asking them to open the bot once.

Ephemeral messages are never the record of truth; callers only use them for views (/where, /mytasks, card details).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional

import structlog

from app.services.ops.telegram.client import TelegramClient, TelegramError

logger = structlog.get_logger(__name__)

POINTER = "📬 Sent to your DM"
OPEN_BOT = "👋 Open @{bot} and tap <b>Start</b> once, so I can reply to you privately."


@dataclass(frozen=True)
class EphemeralResult:
    mode: str                         # ephemeral | dm | failed
    message_id: Optional[int] = None  # id of the delivered message (ephemeral or DM)
    pointer_id: Optional[int] = None  # id of the group pointer / open-the-bot line, if one was posted
    error: Optional[str] = None


def ephemeral_params(receiver_user_id: int, callback_query_id: Optional[str] = None) -> dict[str, Any]:
    """The Bot API 10.2/10.3 EphemeralMessageParameters object."""
    p: dict[str, Any] = {"receiver_user_id": int(receiver_user_id)}
    if callback_query_id:
        p["callback_query_id"] = callback_query_id
    return p


async def send_ephemeral(bot: TelegramClient, chat_id: int, user_id: int, text: str, *,
                         thread_id: Optional[int] = None, reply_markup: Optional[Mapping[str, Any]] = None,
                         parse_mode: str = "HTML", callback_query_id: Optional[str] = None,
                         reply_to_message_id: Optional[int] = None, allow_ephemeral: bool = True,
                         pointer: bool = True, bot_username: str = "mira_carboncraft_bot") -> EphemeralResult:
    """Show `text` only to `user_id` inside group `chat_id`; DM fallback. Never raises TelegramError."""
    err: Optional[str] = None
    if allow_ephemeral:
        try:
            msg = await bot.send_message(chat_id, text, message_thread_id=thread_id, parse_mode=parse_mode,
                                         reply_markup=reply_markup, disable_notification=True,
                                         ephemeral_message_parameters=ephemeral_params(user_id, callback_query_id))
            return EphemeralResult("ephemeral", _mid(msg))
        except TelegramError as e:
            err = f"{type(e).__name__}: {e.description}"
            logger.info("ops_ephemeral_fallback_dm", error=err[:200])
    try:
        msg = await bot.send_message(user_id, text, parse_mode=parse_mode, reply_markup=reply_markup)
    except TelegramError as e:
        err = f"{type(e).__name__}: {e.description}"
        line = await _group_line(bot, chat_id, OPEN_BOT.format(bot=bot_username), thread_id, reply_to_message_id)
        return EphemeralResult("failed", None, line, err[:200])
    pid = None
    if pointer and not callback_query_id:
        pid = await _group_line(bot, chat_id, POINTER, thread_id, reply_to_message_id)
    return EphemeralResult("dm", _mid(msg), pid, err)


async def _group_line(bot: TelegramClient, chat_id: int, text: str, thread_id: Optional[int],
                      reply_to_message_id: Optional[int]) -> Optional[int]:
    rp = {"message_id": reply_to_message_id, "allow_sending_without_reply": True} if reply_to_message_id else None
    try:
        return _mid(await bot.send_message(chat_id, text, message_thread_id=thread_id, disable_notification=True,
                                           reply_parameters=rp))
    except TelegramError as e:
        logger.warning("ops_ephemeral_pointer_failed", error=str(e)[:200])
        return None


def _mid(msg: Any) -> Optional[int]:
    return msg.get("message_id") if isinstance(msg, dict) else None
