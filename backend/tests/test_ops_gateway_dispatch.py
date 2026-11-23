"""Ops Hub gateway dispatcher against a disposable PostgreSQL DB (scripts/test.sh) with FakeBot: routing, priority,
permissions, scopes, ephemeral replies + DM fallback, unknown people, foreign chats, defer, default proposal handler."""
import pytest
from sqlalchemy import select

from app.models.ops import OpsOutbox
from app.services.ops import actions, config as ops_config
from app.services.ops.telegram import dispatcher, registry
from app.services.ops.telegram.client import BadRequest
from tests.ops_gateway_support import (_ISOLATED, GwBot, cb_update, chat, db, enable_hub, mk_staff,  # noqa: F401
                                       msg_update, rnd_chat, rnd_tg, user)

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]


async def _hub(db, **topics):
    hub_chat = rnd_chat()
    await enable_hub(db, hub_chat, topics=topics or None)
    return hub_chat


async def run(db, bot, update):
    return await dispatcher.handle_update(db, bot, update)


# ---------------------------------------------------------------- gating
async def test_disabled_hub_is_a_noop(db):
    bot = GwBot()
    await ops_config.set(db, "hub", {"enabled": False})
    ops_config.invalidate()
    assert await run(db, bot, msg_update(chat(5, "private"), user(5), "/help")) == "disabled"
    assert bot.calls == []


async def test_foreign_chats_and_bots_ignored(db):
    bot = GwBot()
    hub = await _hub(db)
    founder = await mk_staff(db, "founder", tg=rnd_tg())
    u = user(founder.telegram_user_id)
    assert await run(db, bot, msg_update(chat(rnd_chat()), u, "/help")) == "ignored:foreign_chat"
    assert await run(db, bot, msg_update(chat(rnd_chat(), "group"), u, "hi")) == "ignored:foreign_chat"
    botu = dict(user(rnd_tg()), is_bot=True)
    assert await run(db, bot, msg_update(chat(hub), botu, "hi")) == "ignored:from_bot"
    assert bot.calls == []


async def test_context_fields(db):
    bot = GwBot()
    hub = await _hub(db, production=41, dispatch=42)
    s = await mk_staff(db, "production", tg=rnd_tg())
    seen = {}

    async def h(ctx):
        seen.update(topic=ctx.topic_key, thread=ctx.thread_id, staff=ctx.staff.id, hub=ctx.is_hub_group,
                    reply=ctx.reply_to_message_id, text=ctx.text)
        return True
    registry.on_message(priority=1, name="probe")(h)
    up = msg_update(chat(hub), user(s.telegram_user_id), "made 98", thread=41,
                    extra={"reply_to_message": {"message_id": 41, "forum_topic_created": {"name": "x"}}})
    assert await run(db, bot, up) == "message:probe"
    assert seen == {"topic": "production", "thread": 41, "staff": s.id, "hub": True, "reply": None, "text": "made 98"}


# ---------------------------------------------------------------- callbacks
async def test_callback_routing_most_specific_and_default_toast(db):
    bot = GwBot()
    hub = await _hub(db)
    s = await mk_staff(db, "production", tg=rnd_tg())
    got = []

    async def generic(ctx, cb):
        got.append(("n1", cb.kind))

    async def timeline(ctx, cb):
        got.append(("n1:tl", cb.arg))
        await ctx.toast("Timeline 👇")

    registry.on_callback("n1")(generic)
    registry.on_callback("n1:tl")(timeline)
    assert await run(db, bot, cb_update(chat(hub), user(s.telegram_user_id), "n1:tl:CC-1")) == "callback:n1:tl"
    assert await run(db, bot, cb_update(chat(hub), user(s.telegram_user_id), "n1:det:CC-1")) == "callback:n1:det"
    assert got == [("n1:tl", "CC-1"), ("n1", "det")]
    toasts = [p.get("text") for p in bot.sent("answerCallbackQuery")]
    assert toasts == ["Timeline 👇", dispatcher.DEFAULT_TOAST]


async def test_callback_unknown_expired_and_errors(db):
    bot = GwBot()
    hub = await _hub(db)
    s = await mk_staff(db, "production", tg=rnd_tg())

    async def boom(ctx, cb):
        raise RuntimeError("bug")
    registry.on_callback("t1")(boom)
    stranger = user(rnd_tg())
    assert await run(db, bot, cb_update(chat(hub), stranger, "t1:CC-1:made:3")) == "callback:unknown_user"
    assert await run(db, bot, cb_update(chat(hub), user(s.telegram_user_id), "zz:junk")) == "callback:undecodable"
    assert await run(db, bot, cb_update(chat(hub), user(s.telegram_user_id), "n1:zzz:1")) == "callback:no_handler"
    with pytest.raises(RuntimeError):
        await run(db, bot, cb_update(chat(hub), user(s.telegram_user_id), "t1:CC-1:made:3"))
    toasts = [p.get("text") for p in bot.sent("answerCallbackQuery")]
    assert toasts == [dispatcher.UNKNOWN_TAP, dispatcher.EXPIRED_TAP, dispatcher.INACTIVE_TAP, dispatcher.ERROR_TOAST]


# ---------------------------------------------------------------- commands
async def test_command_permission_scope_and_ephemeral(db):
    bot = GwBot()
    hub = await _hub(db)
    sales = await mk_staff(db, "sales", tg=rnd_tg())
    founder = await mk_staff(db, "founder", tg=rnd_tg())
    ran = []

    async def secret(ctx):
        ran.append(ctx.staff.key)
        await ctx.reply("🔐 card: 4111")

    registry.on_command("cardx", scopes=("group",), ephemeral=True, permission="refund", description="x")(secret)
    registry.on_command("dmonly", scopes=("private",), description="y")(secret)
    # forbidden → ephemeral denial, handler not run
    assert await run(db, bot, msg_update(chat(hub), user(sales.telegram_user_id), "/cardx")) == "command:forbidden"
    deny = bot.sent("sendMessage")[-1]
    assert deny["ephemeral_message_parameters"]["receiver_user_id"] == sales.telegram_user_id
    assert deny["text"].startswith("🔒 Only")
    # wrong scope
    assert await run(db, bot, msg_update(chat(hub), user(sales.telegram_user_id), "/dmonly")) == "command:wrong_scope"
    assert "DM" in bot.sent("sendMessage")[-1]["text"]
    # allowed → ephemeral by default (spec.ephemeral)
    assert await run(db, bot, msg_update(chat(hub), user(founder.telegram_user_id), "/cardx@mira_carboncraft_bot")) \
        == "command:cardx"
    p = bot.sent("sendMessage")[-1]
    assert p["text"] == "🔐 card: 4111" and p["ephemeral_message_parameters"]["receiver_user_id"] == founder.telegram_user_id
    assert ran == [founder.key]
    # unknown command
    assert await run(db, bot, msg_update(chat(hub), user(sales.telegram_user_id), "/nope")) == "command:unknown"
    # addressed to another bot → plain message path, not a command
    assert (await run(db, bot, msg_update(chat(hub), user(sales.telegram_user_id), "/cardx@other_bot"))) \
        .startswith("message:")


async def test_ephemeral_fallback_to_dm_and_pointer(db):
    bot = GwBot()
    hub = await _hub(db, dispatch=9)
    s = await mk_staff(db, "dispatch", tg=rnd_tg())

    async def where(ctx):
        await ctx.reply("📍 CC-1 · SHIPPED")
    registry.on_command("wherex", scopes=("group", "private"), ephemeral=True, description="z")(where)
    bot.fail_next("sendMessage", BadRequest("sendMessage", "Bad Request: unknown field ephemeral_message_parameters", 400))
    up = msg_update(chat(hub), user(s.telegram_user_id), "/wherex 98", thread=9)
    assert await run(db, bot, up) == "command:wherex"
    sends = bot.sent("sendMessage")
    assert sends[1]["chat_id"] == s.telegram_user_id and sends[1]["text"] == "📍 CC-1 · SHIPPED"
    assert sends[2]["chat_id"] == hub and sends[2]["text"] == "📬 Sent to your DM" and sends[2]["message_thread_id"] == 9


async def test_non_ephemeral_group_reply_threads_and_replies(db):
    bot = GwBot()
    hub = await _hub(db, team=5)
    s = await mk_staff(db, "sales", tg=rnd_tg())

    async def hi(ctx):
        await ctx.reply("hello", silent=True)
    registry.on_command("hix", scopes=("group",), description="hi")(hi)
    up = msg_update(chat(hub), user(s.telegram_user_id), "/hix", thread=5, message_id=321)
    assert await run(db, bot, up) == "command:hix"
    p = bot.sent("sendMessage")[-1]
    assert p["chat_id"] == hub and p["message_thread_id"] == 5 and p["disable_notification"] is True
    assert p["reply_parameters"] == {"message_id": 321, "allow_sending_without_reply": True}
    row = await db.scalar(select(OpsOutbox).where(OpsOutbox.chat_id == hub).order_by(OpsOutbox.id.desc()).limit(1))
    assert row.status == "sent"                          # durable: interactive sends are recorded in the outbox


async def test_help_lists_only_what_you_may_run(db):
    bot = GwBot()
    await _hub(db)
    sales = await mk_staff(db, "sales", tg=rnd_tg())
    founder = await mk_staff(db, "founder", tg=rnd_tg())
    await run(db, bot, msg_update(chat(sales.telegram_user_id, "private"), user(sales.telegram_user_id), "/help"))
    t_sales = bot.sent("sendMessage")[-1]["text"]
    await run(db, bot, msg_update(chat(founder.telegram_user_id, "private"), user(founder.telegram_user_id), "/help"))
    t_founder = bot.sent("sendMessage")[-1]["text"]
    assert "/invite" not in t_sales and "/status" not in t_sales
    assert "/invite" in t_founder and "/status" in t_founder and "/setup" not in t_founder   # setup is group-only


# ---------------------------------------------------------------- messages
async def test_message_chain_priority_and_errors(db):
    bot = GwBot()
    hub = await _hub(db)
    s = await mk_staff(db, "sales", tg=rnd_tg())
    order = []

    async def first(ctx):
        order.append("first")
        raise ValueError("broken parser")

    async def second(ctx):
        order.append("second")
        return False

    async def third(ctx):
        order.append("third")
        return True

    async def never(ctx):
        order.append("never")
        return True
    registry.on_message(priority=30, name="third")(third)
    registry.on_message(priority=10, name="first")(first)
    registry.on_message(priority=20, name="second")(second)
    registry.on_message(priority=40, name="never")(never)
    registry.on_message(priority=5, name="dm_only", chats=("private",))(never)
    tg = s.telegram_user_id

    async def needs_staff(ctx):
        order.append(ctx.staff.display_name)              # usable after the failed handler's rollback
        return False
    registry.on_message(priority=15, name="needs_staff")(needs_staff)
    assert await run(db, bot, msg_update(chat(hub), user(tg), "98xxxx shipment")) == "message:third"
    assert order == ["first", "Tester", "second", "third"]
    # service messages (no content) are skipped
    assert await run(db, bot, msg_update(chat(hub), user(tg), "",
                                         extra={"new_chat_members": [{}]})) == "message:service"


async def test_unknown_people(db):
    bot = GwBot()
    hub = await _hub(db)
    stranger = rnd_tg()
    dm = chat(stranger, "private")
    assert await run(db, bot, msg_update(dm, user(stranger), "hello")) == "message:unknown_user"
    assert await run(db, bot, msg_update(dm, user(stranger), "hello again")) == "message:unknown_user"
    assert await run(db, bot, msg_update(dm, user(stranger), "/help")) == "command:unknown_user"
    greets = [p for p in bot.sent("sendMessage") if p["chat_id"] == stranger]
    assert len(greets) == 1 and greets[0]["text"] == dispatcher.UNKNOWN_DM      # once per day
    # in the group: silence
    assert await run(db, bot, msg_update(chat(hub), user(stranger), "hi")) == "message:unknown_user"
    assert await run(db, bot, msg_update(chat(hub), user(stranger), "/help")) == "command:unknown_user"
    assert len(bot.sent("sendMessage")) == 1


async def test_unhandled_private_message_hint_once(db):
    bot = GwBot()
    await _hub(db)
    s = await mk_staff(db, "sales", tg=rnd_tg())
    dm = chat(s.telegram_user_id, "private")
    for _ in range(3):
        assert await run(db, bot, msg_update(dm, user(s.telegram_user_id), "kasa ahe")) == "message:unhandled"
    assert len(bot.sent("sendMessage")) == 1


async def test_events_and_edited_messages(db):
    bot = GwBot()
    hub = await _hub(db)
    s = await mk_staff(db, "sales", tg=rnd_tg())
    seen = []

    async def on_react(ctx):
        seen.append((ctx.kind, ctx.user.id, ctx.chat_id))
    registry.on_event("message_reaction", name="r")(on_react)
    registry.on_event("edited_message", name="e")(on_react)
    react = {"update_id": 1, "message_reaction": {"chat": chat(hub), "message_id": 4, "user": user(s.telegram_user_id),
                                                  "date": 1, "old_reaction": [],
                                                  "new_reaction": [{"type": "emoji", "emoji": "👍"}]}}
    assert await run(db, bot, react) == "event:message_reaction:1"
    assert await run(db, bot, msg_update(chat(hub), user(s.telegram_user_id), "fix", kind="edited_message")) \
        == "event:edited_message:1"
    assert seen == [("message_reaction", s.telegram_user_id, hub), ("edited_message", s.telegram_user_id, hub)]


async def test_defer_routes(db):
    bot = GwBot()
    hub = await _hub(db)
    s = await mk_staff(db, "sales", tg=rnd_tg())
    calls = []

    async def fake_enqueue(*a, **k):
        calls.append((a, k))
    dispatcher.ENQUEUE = fake_enqueue

    @dispatcher.job("ops_test_job")
    async def _job(db, **kw):
        return None

    async def slow(ctx):
        if not ctx.extra.get("deferred"):
            await ctx.defer("redispatch")
            await ctx.defer("ops_test_job", order="CC-1")
            await ctx.defer("some_arq_task", x=1)
        return True
    registry.on_message(priority=1, name="slow")(slow)
    up = msg_update(chat(hub), user(s.telegram_user_id), "where is it")
    assert await run(db, bot, up) == "message:slow"
    assert calls == [(("ops_process_update_task", up["update_id"]), {"redispatch": True}),
                     (("ops_job_task", "ops_test_job", {"order": "CC-1"}), {}),
                     (("some_arq_task",), {"x": 1})]


async def test_default_proposal_handler(db):
    bot = GwBot()
    hub = await _hub(db)
    founder = await mk_staff(db, "founder", tg=rnd_tg())
    payments = await mk_staff(db, "payments", tg=rnd_tg())
    done = []

    async def ex(db_, action, decider):
        done.append(action.id)
        return {"message": "Refund noted ✓"}
    actions.register_executor("gw_test", ex)
    act = await actions.create(db, "gw_test", allowed_roles=("founder",))
    sent = await bot.send_message(hub, "Refund 500?", reply_markup={"inline_keyboard": [[{"text": "Yes",
                                                                                          "callback_data": "x"}]]})
    mid = sent["message_id"]
    assert await run(db, bot, cb_update(chat(hub), user(payments.telegram_user_id), f"a1:{act.id}:yes",
                                        message_id=mid)) == "callback:a1"
    assert bot.sent("answerCallbackQuery")[-1]["text"].startswith("Only")
    assert await run(db, bot, cb_update(chat(hub), user(founder.telegram_user_id), f"a1:{act.id}:yes",
                                        message_id=mid)) == "callback:a1"
    assert done == [act.id]
    assert bot.sent("answerCallbackQuery")[-1]["text"] == "Refund noted ✓"
    kb = bot.messages[(hub, mid)]["reply_markup"]["inline_keyboard"]
    assert kb[0][0]["text"].startswith("✅ Done")
