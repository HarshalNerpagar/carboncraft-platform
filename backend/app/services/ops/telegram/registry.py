"""Handler registry: how flows, brain and the board plug into Telegram updates without editing the gateway.

Frozen contract (Stage-2). The gateway (webhook + dispatcher) builds an UpdateContext for every update and calls
``dispatch(ctx)``. Other modules register handlers from their plugin ``register()`` function, e.g.::

    from app.services.ops.telegram import registry

    def register() -> None:
        registry.on_callback("t1")(_on_transition_tap)       # order-card buttons (flows)
        registry.on_command("where", scopes=("group", "private"), ephemeral=True)(_where)   # brain
        registry.on_message(priority=50, name="parse")(_parse_team_message)                 # brain

Rules
- Handlers are async and receive the UpdateContext (plus the decoded callback for callbacks).
- A callback handler MUST finish with ``await ctx.toast(...)`` (or leave it to the dispatcher's default toast) quickly:
  Telegram expects answerCallbackQuery within a few seconds. Do slow work through the outbox or ``ctx.defer``.
- Message handlers run in ascending priority; the first that returns True stops the chain.
- The gateway owns: building contexts, staff resolution, enable/allow-list checks, the default "unknown" behaviour,
  ``ctx.reply`` / ``ctx.toast`` / ``ctx.defer`` implementations. Everyone else only registers.
- Registration is idempotent (same name → replaced), so plugin ``register()`` may run more than once.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional, Protocol, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ops.telegram.client import TelegramClient


@dataclass
class TgUser:
    id: int
    username: Optional[str] = None
    first_name: Optional[str] = None
    language_code: Optional[str] = None


class Replier(Protocol):
    async def __call__(
        self,
        text: str,
        *,
        buttons: Optional[list[list[dict]]] = None,   # Telegram InlineKeyboardButton dicts, rows
        ephemeral: bool = False,                       # only the sender sees it (group); DM fallback
        parse_mode: str = "HTML",
        reply_to: bool = True,
        silent: bool = False,
    ) -> Optional[int]: ...


@dataclass
class UpdateContext:
    db: AsyncSession
    bot: TelegramClient
    update: dict                                  # raw Telegram update
    kind: str                                     # message | edited_message | callback_query | message_reaction | chat_member | my_chat_member
    chat_id: Optional[int] = None
    chat_type: Optional[str] = None               # private | group | supergroup
    thread_id: Optional[int] = None               # forum topic id (None = General)
    topic_key: Optional[str] = None               # hub topic key resolved from thread_id (today, payments, ...)
    message_id: Optional[int] = None
    user: Optional[TgUser] = None
    staff: Any = None                             # OpsStaff | None (None = unknown person)
    text: str = ""                                # text or caption
    command: Optional[str] = None                 # "where" for "/where@mira_carboncraft_bot 98..." (lower-case)
    args: str = ""                                # text after the command
    reply_to_message_id: Optional[int] = None     # if the message replies to another message
    callback_id: Optional[str] = None
    callback_data: Optional[str] = None
    is_hub_group: bool = False                    # chat_id == hub.chat_id
    extra: dict = field(default_factory=dict)
    # Implemented by the gateway:
    reply: Replier = None                         # type: ignore[assignment]
    toast: Callable[..., Awaitable[None]] = None  # type: ignore[assignment]  toast(text, *, alert=False)
    defer: Callable[..., Awaitable[None]] = None  # type: ignore[assignment]  defer(job_name, **kwargs) -> arq job

    @property
    def is_private(self) -> bool:
        return self.chat_type == "private"


CallbackHandler = Callable[[UpdateContext, Any], Awaitable[None]]
CommandHandler = Callable[[UpdateContext], Awaitable[None]]
MessageHandler = Callable[[UpdateContext], Awaitable[bool]]
EventHandler = Callable[[UpdateContext], Awaitable[None]]


@dataclass
class CommandSpec:
    name: str
    fn: CommandHandler
    scopes: tuple[str, ...]
    ephemeral: bool
    description: str
    permission: Optional[str]
    in_menu: bool


@dataclass
class MessageSpec:
    name: str
    fn: MessageHandler
    priority: int
    chats: tuple[str, ...]


CALLBACKS: dict[str, CallbackHandler] = {}
COMMANDS: dict[str, CommandSpec] = {}
MESSAGES: dict[str, MessageSpec] = {}
EVENTS: dict[str, dict[str, EventHandler]] = {"message_reaction": {}, "chat_member": {}, "my_chat_member": {}}


def on_callback(prefix: str) -> Callable[[CallbackHandler], CallbackHandler]:
    """prefix: 't1' (transition), 'a1' (proposal), 'n1' or 'n1:<kind>' (navigation, most specific wins)."""
    def deco(fn: CallbackHandler) -> CallbackHandler:
        CALLBACKS[prefix] = fn
        return fn
    return deco


def on_command(name: str, *, scopes: Sequence[str] = ("group", "private"), ephemeral: bool = False,
               description: str = "", permission: Optional[str] = None,
               in_menu: bool = True) -> Callable[[CommandHandler], CommandHandler]:
    """scopes: 'group' (hub group), 'private' (DM). permission: staff.can() name, checked by the gateway."""
    def deco(fn: CommandHandler) -> CommandHandler:
        COMMANDS[name.lower()] = CommandSpec(name.lower(), fn, tuple(scopes), ephemeral, description, permission, in_menu)
        return fn
    return deco


def on_message(priority: int = 100, *, name: Optional[str] = None,
               chats: Sequence[str] = ("group", "private")) -> Callable[[MessageHandler], MessageHandler]:
    """Free text, photos, documents (non-command). Return True when handled."""
    def deco(fn: MessageHandler) -> MessageHandler:
        key = name or f"{fn.__module__}.{fn.__name__}"
        MESSAGES[key] = MessageSpec(key, fn, priority, tuple(chats))
        return fn
    return deco


def on_event(kind: str, *, name: Optional[str] = None) -> Callable[[EventHandler], EventHandler]:
    """kind: message_reaction | chat_member | my_chat_member."""
    def deco(fn: EventHandler) -> EventHandler:
        EVENTS.setdefault(kind, {})[name or f"{fn.__module__}.{fn.__name__}"] = fn
        return fn
    return deco


def callback_handler(data: str) -> Optional[CallbackHandler]:
    """Most specific prefix wins: 'n1:tl' before 'n1'."""
    parts = data.split(":")
    if len(parts) >= 2 and f"{parts[0]}:{parts[1]}" in CALLBACKS:
        return CALLBACKS[f"{parts[0]}:{parts[1]}"]
    return CALLBACKS.get(parts[0])


def message_handlers(chat_kind: str) -> list[MessageSpec]:
    return sorted((m for m in MESSAGES.values() if chat_kind in m.chats), key=lambda m: m.priority)


def clear() -> None:
    """Tests only."""
    CALLBACKS.clear(); COMMANDS.clear(); MESSAGES.clear()
    for v in EVENTS.values():
        v.clear()
