"""Onboarding end to end against a disposable PostgreSQL DB (scripts/test.sh) with FakeBot: /invite → deep link +
group link → "Which one are you?" → founder approval card → link + welcome in the person's language + member tag +
team hello; rejection; expired codes; strangers; /start menus. Fake data only."""
import re
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.models.ops import OpsAction
from app.services.ops import config as ops_config, staff as staff_mod
from app.services.ops.telegram import dispatcher
from tests.ops_gateway_support import (_ISOLATED, GwBot, cb_update, chat, db, drain_all, enable_hub,  # noqa: F401
                                       msg_update, rnd_chat, rnd_tg, user)

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]


def last_mid(bot, chat_id):
    return max(mid for (c, mid) in bot.messages if c == chat_id)


def buttons(payload):
    return [b for row in (payload.get("reply_markup") or {}).get("inline_keyboard", []) for b in row]


async def test_full_onboarding_flow(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub, topics={"team": 9})
    await staff_mod.seed_staff(db)
    F = rnd_tg()
    await staff_mod.link_telegram(db, await staff_mod.get_by_key(db, "founder"), F, "founder_test")
    fdm, fu = chat(F, "private"), user(F, "founder_test", "Founder")

    async def run(up):
        return await dispatcher.handle_update(db, bot, up)

    # 1. founder: /invite
    assert await run(msg_update(fdm, fu, "/invite")) == "command:invite"
    inv = bot.sent("createChatInviteLink")[-1]
    assert inv["chat_id"] == hub and inv["creates_join_request"] is False and inv["member_limit"] == 10
    assert inv["expire_date"] > datetime.now(timezone.utc).timestamp() + 6 * 86400
    reply = bot.sent("sendMessage")[-1]
    code = re.search(r"t\.me/mira_carboncraft_bot\?start=join_([a-z2-7]{8})", reply["text"]).group(1)
    assert "t.me/+fakeInvite" in reply["text"] and {b.get("url", "")[:13] for b in buttons(reply)} == {
        "https://t.me/"}
    assert len(reply["text"].splitlines()) <= 5

    # 2. newcomer opens the deep link
    N = rnd_tg()
    ndm, nu = chat(N, "private"), user(N, "sayu_test", "Sayali", "mr")
    assert await run(msg_update(ndm, nu, f"/start join_{code}")) == "command:start"
    pick = bot.sent("sendMessage")[-1]
    assert "Which one are you?" in pick["text"]
    datas = [b["callback_data"] for b in buttons(pick)]
    assert f"n1:join:{code}:sayali" in datas and not any(d.endswith(":founder") for d in datas)
    assert all(len(d.encode()) <= 64 for d in datas)
    pick_mid = last_mid(bot, N)

    # 3. newcomer taps "Sayali" → proposal + founder card; tapping twice does not duplicate
    assert await run(cb_update(ndm, nu, f"n1:join:{code}:sayali", message_id=pick_mid)) == "callback:n1:join"
    assert bot.sent("answerCallbackQuery")[-1]["text"] == "Sent to the founder ✓"
    assert "Asked the founder" in bot.messages[(N, pick_mid)]["text"]
    card = [p for p in bot.sent("sendMessage") if p["chat_id"] == F][-1]
    assert "@sayu_test" in card["text"] and "<b>Sayali</b>" in card["text"]
    yes, no = buttons(card)
    assert yes["style"] == "success" and no["style"] == "danger"
    aid = yes["callback_data"].split(":")[2]
    act = await db.get(OpsAction, aid)
    assert act.kind == "staff_link" and act.status == "pending" and act.allowed_roles == ["founder"]
    await run(cb_update(ndm, nu, f"n1:join:{code}:sayali", message_id=pick_mid))
    assert bot.sent("answerCallbackQuery")[-1]["text"] == "Already sent ⏳"
    card_mid = last_mid(bot, F)

    # 4. someone else cannot approve
    P = rnd_tg()
    await staff_mod.link_telegram(db, await staff_mod.get_by_key(db, "piyush"), P)
    await run(cb_update(chat(P, "private"), user(P), yes["callback_data"], message_id=card_mid))
    assert bot.sent("answerCallbackQuery")[-1]["text"].startswith("Only")

    # 5. founder approves
    assert await run(cb_update(fdm, fu, yes["callback_data"], message_id=card_mid)) == "callback:n1:link"
    assert bot.sent("answerCallbackQuery")[-1]["text"] == "Linked ✓"
    assert bot.messages[(F, card_mid)]["text"] == "✅ Linked @sayu_test as <b>Sayali</b>"
    sayali = await staff_mod.get_by_telegram_id(db, N)
    assert sayali is not None and sayali.key == "sayali" and sayali.telegram_username == "sayu_test"
    sent_before = len(bot.calls)
    await drain_all(db, bot)
    new = bot.calls[sent_before:]
    welcome = next(p for m, p in new if m == "sendMessage" and p["chat_id"] == N)
    assert "Welcome" in welcome["text"] and len(welcome["text"].splitlines()) == 4   # English, whatever language_code
    assert buttons(welcome)[0]["callback_data"] == "n1:myq:"
    tag = next(p for m, p in new if m == "setChatMemberTag")
    assert tag == {"chat_id": hub, "user_id": N, "tag": "Dispatch · Sales"}
    hello = next(p for m, p in new if m == "sendMessage" and p["chat_id"] == hub)
    assert hello["message_thread_id"] == 9 and "Sayali" in hello["text"]
    ops_config.invalidate()
    assert (await ops_config.get(db, "invites", fresh=True))["codes"][code]["uses"] == 1
    # tapping approve again
    await run(cb_update(fdm, fu, yes["callback_data"], message_id=card_mid))
    assert bot.sent("answerCallbackQuery")[-1]["text"] == "Already executed"

    # 6. Sayali is now staff: /start → personal hello + My queue
    assert await run(msg_update(ndm, nu, "/start")) == "command:start"
    hi = bot.sent("sendMessage")[-1]
    assert hi["text"].startswith("👋 Hi Sayali") and buttons(hi)[0]["callback_data"] == "n1:myq:"
    assert await run(cb_update(ndm, nu, "n1:myq:", message_id=last_mid(bot, N))) == "callback:n1:myq"
    assert "Nothing waiting" in bot.sent("sendMessage")[-1]["text"]
    assert await run(msg_update(ndm, nu, f"/start join_{code}")) == "command:start"
    assert "already in" in bot.sent("sendMessage")[-1]["text"]
    await run(cb_update(ndm, nu, "n1:fm:today", message_id=1))
    assert bot.sent("answerCallbackQuery")[-1]["text"] == "Only the founder can do this"

    # 7. founder /start → menu; menu buttons work
    assert await run(msg_update(fdm, fu, "/start")) == "command:start"
    menu = bot.sent("sendMessage")[-1]
    assert [b["callback_data"] for b in buttons(menu)] == ["n1:fm:status", "n1:fm:invite", "n1:fm:today"]
    await run(cb_update(fdm, fu, "n1:fm:today", message_id=1))
    assert bot.sent("sendMessage")[-1]["text"].startswith("📋 <b>Today</b>")
    await run(cb_update(fdm, fu, "n1:fm:status", message_id=1))
    assert "Hub status" in bot.sent("sendMessage")[-1]["text"]

    # 8. a second newcomer is rejected
    H = rnd_tg()
    hdm, hu = chat(H, "private"), user(H, None, "Hitu")
    await run(msg_update(hdm, hu, f"/start join_{code}"))
    pick = bot.sent("sendMessage")[-1]
    assert f"n1:join:{code}:sayali" not in [b["callback_data"] for b in buttons(pick)]     # taken now
    await run(cb_update(hdm, hu, f"n1:join:{code}:hitesh", message_id=last_mid(bot, H)))
    card = [p for p in bot.sent("sendMessage") if p["chat_id"] == F][-1]
    assert "Hitu" in card["text"]
    _, no = buttons(card)
    await run(cb_update(fdm, fu, no["callback_data"], message_id=last_mid(bot, F)))
    assert bot.sent("answerCallbackQuery")[-1]["text"] == "Rejected"
    assert "couldn't confirm" in bot.sent("sendMessage")[-1]["text"] and bot.sent("sendMessage")[-1]["chat_id"] == H
    assert (await staff_mod.get_by_key(db, "hitesh")).telegram_user_id is None


async def test_bad_codes_and_strangers(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub)
    await staff_mod.seed_staff(db)
    X = rnd_tg()
    xdm, xu = chat(X, "private"), user(X)
    await dispatcher.handle_update(db, bot, msg_update(xdm, xu, "/start join_zzzzzzzz"))
    assert "expired" in bot.sent("sendMessage")[-1]["text"]
    await dispatcher.handle_update(db, bot, cb_update(xdm, xu, "n1:join:zzzzzzzz:hitesh", message_id=1))
    assert bot.sent("answerCallbackQuery")[-1]["text"] == "Invite expired — ask again"
    await dispatcher.handle_update(db, bot, cb_update(xdm, xu, "n1:myq:", message_id=1))
    assert bot.sent("answerCallbackQuery")[-1]["text"] == dispatcher.UNKNOWN_TAP
    assert await dispatcher.handle_update(db, bot, msg_update(xdm, xu, "/start")) == "command:start"
    assert bot.sent("sendMessage")[-1]["text"] == dispatcher.UNKNOWN_DM
    # no founder linked yet → the newcomer is told, nothing is created
    from app.services.ops.telegram import onboarding
    founder = await staff_mod.get_by_key(db, "founder")
    founder.telegram_user_id = None                        # tables are shared within this file
    await db.commit()
    code, _ = await onboarding.create_invite(db, "founder")
    await dispatcher.handle_update(db, bot, cb_update(xdm, xu, f"n1:join:{code}:hitesh", message_id=1))
    assert bot.sent("answerCallbackQuery")[-1]["text"] == "The founder isn't set up yet"
    assert [a for a in (await db.scalars(select(OpsAction).where(OpsAction.kind == "staff_link"))).all()
            if a.params.get("tg_user_id") == X] == []
