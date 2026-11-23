"""/setup and /status against a disposable PostgreSQL DB (scripts/test.sh) with FakeBot: topics created once,
welcome posts pinned once, re-run safe, deleted topic re-created, missing rights reported, menus published."""
import re

import pytest
from sqlalchemy import func, select

from app.models.ops import OpsTgMessage
from app.services.ops import config as ops_config
from app.services.ops.telegram import dispatcher, setup
from tests.ops_gateway_support import (_ISOLATED, GwBot, chat, db, drain_all, enable_hub, mk_staff,  # noqa: F401
                                       msg_update, rnd_chat, rnd_tg, user)

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]


async def welcome_rows(db, hub):
    return (await db.scalars(select(OpsTgMessage).where(OpsTgMessage.chat_id == hub, OpsTgMessage.kind == "welcome")
                             .execution_options(populate_existing=True))).all()


async def test_setup_is_idempotent(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, None)                              # bootstrap: no chat bound yet
    founder = await mk_staff(db, "founder", tg=rnd_tg(), key="founder")
    up = msg_update(chat(hub), user(founder.telegram_user_id), "/setup@mira_carboncraft_bot")
    assert await dispatcher.handle_update(db, bot, up) == "command:setup"
    ops_config.invalidate()
    h = await ops_config.hub(db)
    assert h.chat_id == hub
    assert set(h.topics) >= {t.key for t in setup.TOPICS} and all(h.topics[t.key] for t in setup.TOPICS)
    created = bot.sent("createForumTopic")
    assert [c["name"] for c in created] == [t.name for t in setup.TOPICS]
    assert {c["icon_color"] for c in created} <= {0x6FB9F0, 0xFFD67E, 0xCB86DB, 0x8EEE98, 0xFF93B2, 0xFB6F5F}
    report = bot.sent("sendMessage")[-1]
    assert "Hub is set up" in report["text"] and "9/9" in report["text"] and "all good" in report["text"]
    assert report["ephemeral_message_parameters"]["receiver_user_id"] == founder.telegram_user_id
    scopes = [c.get("scope", {}).get("type") for c in bot.sent("setMyCommands")]
    assert scopes == ["all_private_chats", "chat", "chat_administrators", "chat"]
    admin_cmds = [c["command"] for c in bot.sent("setMyCommands")[2]["commands"]]
    group_cmds = [c["command"] for c in bot.sent("setMyCommands")[1]["commands"]]
    assert "setup" in admin_cmds and "setup" not in group_cmds and "help" in group_cmds

    assert await drain_all(db, bot) == 9
    rows = await welcome_rows(db, hub)
    assert len(rows) == 9 and len({r.thread_id for r in rows}) == 9
    assert len(bot.sent("pinChatMessage")) == 9
    posted = {p["message_thread_id"]: p for p in bot.sent("sendMessage") if p.get("message_thread_id")}
    assert all(p["disable_notification"] is True for p in posted.values())
    assert "Your day at a glance" in posted[h.topics["today"]]["text"] and not re.search("[\u0900-\u097F]", posted[h.topics["today"]]["text"])

    # run it again: nothing new is created or posted
    n_calls = len(bot.calls)
    assert await dispatcher.handle_update(db, bot, msg_update(chat(hub), user(founder.telegram_user_id), "/setup")) \
        == "command:setup"
    assert len(bot.sent("createForumTopic")) == 9
    assert await drain_all(db, bot) == 0
    assert len(await welcome_rows(db, hub)) == 9 and len(bot.sent("pinChatMessage")) == 9
    assert "already pinned" in bot.sent("sendMessage")[-1]["text"]
    assert len(bot.calls) > n_calls

    # a topic deleted by hand is re-created; the others are reused
    ops_config.invalidate()
    dead = (await ops_config.hub(db)).topics["refunds"]
    bot.dead_topics.add(dead)
    await dispatcher.handle_update(db, bot, msg_update(chat(hub), user(founder.telegram_user_id), "/setup"))
    assert len(bot.sent("createForumTopic")) == 10 and bot.sent("createForumTopic")[-1]["name"] == "💸 Refunds & disputes"
    ops_config.invalidate()
    assert (await ops_config.hub(db)).topics["refunds"] != dead
    assert await drain_all(db, bot) == 1                     # only the new topic gets its welcome


async def test_setup_permissions_and_other_group(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub)
    sales = await mk_staff(db, "sales", tg=rnd_tg())
    founder = await mk_staff(db, "founder", tg=rnd_tg())
    assert await dispatcher.handle_update(db, bot, msg_update(chat(hub), user(sales.telegram_user_id), "/setup")) \
        == "command:forbidden"
    assert bot.sent("createForumTopic") == []
    # another group while the hub is bound elsewhere: ignored (foreign chat), never re-bound
    other = rnd_chat()
    assert await dispatcher.handle_update(db, bot, msg_update(chat(other), user(founder.telegram_user_id), "/setup")) \
        == "ignored:foreign_chat"
    r = await setup.run_setup(db, bot, other)
    assert r.error == "other_group"
    # forum off
    await dispatcher.handle_update(db, bot, msg_update(chat(hub, forum=False), user(founder.telegram_user_id), "/setup"))
    assert "Topics" in bot.sent("sendMessage")[-1]["text"] and bot.sent("createForumTopic") == []


async def test_missing_rights_reported(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub)
    founder = await mk_staff(db, "founder", tg=rnd_tg())
    bot.rights.update(can_manage_tags=False, can_pin_messages=False)
    await dispatcher.handle_update(db, bot, msg_update(chat(hub), user(founder.telegram_user_id), "/setup"))
    text = bot.sent("sendMessage")[-1]["text"]
    assert "Missing rights: Pin messages, Manage tags" in text
    bot.rights = {"status": "member"}
    assert await setup.missing_rights(bot, hub) == list(setup.REQUIRED_RIGHTS.values())


async def test_status(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub, topics={"today": 5})
    founder = await mk_staff(db, "founder", tg=rnd_tg())
    await bot.set_webhook("https://api-dashboard.carboncraft.in/webhooks/telegram", secret_token="x")
    dm = chat(founder.telegram_user_id, "private")
    assert await dispatcher.handle_update(db, bot, msg_update(dm, user(founder.telegram_user_id), "/status")) \
        == "command:status"
    t = bot.sent("sendMessage")[-1]["text"]
    assert "Hub status" in t and "ON ✅" in t and "api-dashboard.carboncraft.in · 0 pending" in t
    assert "Outbox:" in t and "Topics: 1/9" in t and "Linked:" in t
    assert t.count("\n") <= 10                                # scannable on a phone
