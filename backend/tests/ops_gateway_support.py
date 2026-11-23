"""Shared helpers for tests/test_ops_gateway_*.py: FakeBot extensions, update builders, DB fixture. Fake data only."""
from __future__ import annotations

import itertools
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import uuid4

import pytest_asyncio
from sqlalchemy import text

from app.core.database import Base, async_session_maker, engine
from app.models.ops import OpsStaff
from app.services.ops import config as ops_config, engine as ops_engine
from app.services.ops.telegram import dispatcher, outbox, registry
from app.services.ops.telegram.client import BadRequest
from app.services.ops.telegram.fake import BOT_USER, FakeBot
from tests.ops_plugin_support import GATEWAY, pin_plugins, unpin_plugins

_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
ALL_RIGHTS = {"can_manage_topics": True, "can_pin_messages": True, "can_delete_messages": True,
              "can_invite_users": True, "can_manage_tags": True}
_uid = itertools.count(random.randint(10_000_000, 90_000_000))


def next_update_id() -> int:
    return next(_uid)


def rnd_tg() -> int:
    return random.randint(1_000_000_000, 8_000_000_000)


def rnd_chat() -> int:
    return -1000000000000 - random.randint(1, 999_999_999)


class GwBot(FakeBot):
    """FakeBot + the few methods the gateway uses that core's fake does not model."""

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        self.rights: dict[str, Any] = {"status": "administrator", **ALL_RIGHTS}
        self.topics: dict[int, str] = {}
        self.dead_topics: set[int] = set()

    def _m_getChatMember(self, p: dict) -> dict:
        return dict(self.rights, user=BOT_USER)

    def _m_createChatInviteLink(self, p: dict) -> dict:
        return {"invite_link": f"https://t.me/+fakeInvite{len(self.calls)}", "name": p.get("name"),
                "creates_join_request": p.get("creates_join_request"), "member_limit": p.get("member_limit")}

    def _m_createForumTopic(self, p: dict) -> dict:
        t = super()._m_createForumTopic(p)
        self.topics[t["message_thread_id"]] = p["name"]
        return t

    def _m_editForumTopic(self, p: dict) -> bool:
        tid = p["message_thread_id"]
        if tid in self.dead_topics or tid not in self.topics:
            raise BadRequest("editForumTopic", "Bad Request: TOPIC_ID_INVALID", 400)
        if self.topics[tid] == p.get("name"):
            raise BadRequest("editForumTopic", "Bad Request: TOPIC_NOT_MODIFIED", 400)
        self.topics[tid] = p.get("name") or self.topics[tid]
        return True

    def _m_pinChatMessage(self, p: dict) -> bool:
        return True


def user(uid: int, username: Optional[str] = None, first: str = "Tester", lang: str = "en") -> dict:
    d = {"id": uid, "is_bot": False, "first_name": first, "language_code": lang}
    if username:
        d["username"] = username
    return d


def chat(chat_id: int, kind: str = "supergroup", forum: bool = True) -> dict:
    if kind == "private":
        return {"id": chat_id, "type": "private", "first_name": "Tester"}
    return {"id": chat_id, "type": kind, "title": "Ops", "is_forum": forum}


def msg_update(chat_d: dict, from_d: dict, text: str = "", *, thread: Optional[int] = None,
               message_id: Optional[int] = None, extra: Optional[dict] = None, kind: str = "message") -> dict:
    m: dict[str, Any] = {"message_id": message_id or random.randint(1, 10 ** 6), "date": int(time.time()),
                         "chat": chat_d, "from": from_d}
    if text:
        m["text"] = text
    if thread is not None:
        m["message_thread_id"] = thread
        m["is_topic_message"] = True
    m.update(extra or {})
    return {"update_id": next_update_id(), kind: m}


def cb_update(chat_d: Optional[dict], from_d: dict, data: str, *, message_id: int = 77,
              thread: Optional[int] = None) -> dict:
    cq: dict[str, Any] = {"id": str(random.randint(1, 10 ** 12)), "from": from_d, "data": data,
                          "chat_instance": "x"}
    if chat_d is not None:
        cq["message"] = {"message_id": message_id, "date": int(time.time()), "chat": chat_d,
                         **({"message_thread_id": thread, "is_topic_message": True} if thread else {})}
    return {"update_id": next_update_id(), "callback_query": cq}


async def enable_hub(db, chat_id: Optional[int], topics: Optional[dict] = None, **extra: Any) -> None:
    value: dict[str, Any] = {"enabled": True, "chat_id": chat_id}
    if topics is not None:
        value["topics"] = topics
    value.update(extra)
    await ops_config.set(db, "hub", value)
    ops_config.invalidate()


async def mk_staff(db, *roles: str, tg: Optional[int] = None, key: Optional[str] = None, lang: str = "en",
                   name: str = "Tester") -> OpsStaff:
    s = OpsStaff(key=key or ("t" + uuid4().hex[:12]), display_name=name, roles=list(roles), active=True,
                 telegram_user_id=tg, lang=lang)
    db.add(s)
    await db.commit()
    return s


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


async def drain_all(db, bot, *, passes: int = 40, step_s: float = 2.0) -> int:
    """Drain repeatedly, moving both the in-process clock and the DB 'now' forward, until nothing is sent."""
    clock = Clock()
    lim = outbox.Limiter(clock=clock)
    sent = 0
    base = datetime.now(timezone.utc)
    for i in range(passes):
        clock.t += step_s
        st = await outbox.drain(db, bot=bot, limiter=lim, now=base + timedelta(seconds=step_s * (i + 1)),
                                budget_s=30)
        sent += st.sent
        if st.sent == 0 and st.deferred == 0 and st.retried == 0:
            break
    return sent


def reset_gateway() -> None:
    registry.clear()
    ops_engine.clear_effects()
    # interactive tests fire several replies into one chat within a second; the limits themselves are covered by
    # test_ops_gateway_outbox with explicit limiters
    outbox.LIMITER = outbox.Limiter(chat_interval_s=0.0)
    outbox.clear_hooks()
    outbox.set_bot(None)
    ops_config.invalidate()
    dispatcher.ENQUEUE = _no_enqueue


async def _no_enqueue(*a: Any, **k: Any) -> None:
    raise AssertionError(f"unexpected arq enqueue {a} {k}")


@pytest_asyncio.fixture
async def db():
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # tables are emptied per file, not per test: retire rows earlier tests left queued
        await conn.execute(text("UPDATE ops_outbox SET status = 'dead' WHERE status IN ('queued', 'sending')"))
    pin_plugins(GATEWAY)          # gateway unit tests: only the gateway's own plugins (tests/ops_plugin_support.py)
    reset_gateway()
    async with async_session_maker() as session:
        yield session
    reset_gateway()
    unpin_plugins()
