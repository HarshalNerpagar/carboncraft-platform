"""IG Lead Bridge: understanding, wording safety, decisions and guarded sends.

Real comments/DMs from @carboncraft.india (Oct 2026) drive the classifier tests.
Database tests run on disposable *_customer_pilot_test PostgreSQL with a fake
Instagram client: nothing reaches Meta.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, text, update

from app.core.database import Base, engine, async_session_maker
from app.integrations.instagram_client import InstagramAPIError
from app.models import Brand, Channel, Conversation, Customer, Message, SenderType
from app.models.comment import Comment, CommentStatus
from app.models.conversation import ConversationChannel, ConversationStatus
from app.models.ig_bridge import IgBridgeAction, IgBridgeState, IgHandoff, IgReel
from app.services import ig_bridge as B, ig_bridge_campaigns as C, ig_bridge_intent as I, ig_bridge_texts as T

_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]
NOW = lambda: datetime.now(timezone.utc)
# Real Instagram ids are long: a message id is ~170 characters (the first live
# send failed on exactly this). Every synthetic id here has the real shape.
LONG_MID = lambda: "aWdfZAG1faXRlbToxOklHTWVzc2FnZAUlEOjE3ODQx" + str(uuid4().int) * 3 + "NgZDZD"


# --- understanding (pure) -----------------------------------------------------

@pytest.mark.parametrize("text,intent", [
    ("Onyx", I.KEYWORD), ("Onix🔥", I.KEYWORD), ("Onez6", I.KEYWORD), ("Onyxx🔥", I.KEYWORD), ("Onix bhai", I.KEYWORD),
    ("Price", I.PRICE), ("Kitna padega bay", I.PRICE), ("Paric batao", I.PRICE), ("How Mach", I.PRICE), ("Cost jii", I.PRICE),
    ("Mujhe bhi banwana hai", I.WANT), ("I need this", I.WANT), ("Details send on DM", I.WANT), ("Bhai hamara bhi karna hai", I.WANT),
    ("American Express ban jayega", I.NETWORK), ("Convert to American express platinum available", I.NETWORK),
    ("Atm me chalega?", I.ATM_NFC), ("will NFC WORK??🛜", I.ATM_NFC), ("Swipe karke payment nahi ho paayega.....", I.ATM_NFC),
    ("Bro ye chiz legal hai", I.LEGAL), ("Bro it's illigal?", I.LEGAL), ("Kya yeh legel hai ATM machine k liye 👏👏", I.LEGAL),
    ("Location 📍", I.LOCATION), ("Bro your address", I.LOCATION), ("Apki shop kha hai bhai", I.LOCATION),
    ("Bhi Bangladesh a delivery hobe?!", I.INTERNATIONAL),
    ("I want duplicate of black metal card", I.DUPLICATE), ("Aadhar card ban jayega", I.ID_REQUEST),
    ("Bhai licence bana do ga lya", I.ID_REQUEST), ("Bro Free fire ki id ki photo print kar sakte ho", I.ID_REQUEST),
    ("❤️❤️", I.PRAISE), ("Nice work🔥🔥", I.PRAISE), ("#saniya", I.PRAISE), ("Thala for a reason 😂", I.PRAISE),
    ("Pehle ki tarah aawaj me dam nahi raha hai 🌚", I.FEEDBACK),
    ("Like comment share.,......❤️‍🔥", I.JUNK), ("Vote for A Aaaaaaaa 👈", I.JUNK),
    ("Check out this free app — It Pays to Walk 🚶 https://swcapp.com/i/x", I.JUNK), ("Story and mention me", I.JUNK),
    ("Hi", I.GREETING), ("Hello sir", I.GREETING), ("Hlo 👋 sir", I.GREETING),
    ("9876543210", I.PHONE), ("stop", I.OPT_OUT), ("ye fraud hai", I.NEGATIVE),
    ("Muje bi", I.WANT), ("Ye bna dega", I.WANT), ("Bhai mera card ban jayega", I.WANT), ("Hollo", I.GREETING),
    ("[message]", I.EMPTY), ("https://www.instagram.com/channel/AbalG1IetlQxuZNT/", I.JUNK), ("Like pls 🙏", I.JUNK),
    ("only", I.OTHER), ("Soverign", I.KEYWORD), ("Onxy", I.KEYWORD),
])
async def test_real_messages_are_understood(text, intent):
    assert I.classify(text, keywords=["ONYX", "SOVEREIGN"]).name == intent


async def test_shared_content_is_understood():
    assert I.classify("[ig_reel]", attachment="ig_reel").name == I.SHARED_REEL
    assert I.classify("[ig_post]", attachment="ig_post").name == I.SHARED_POST
    assert I.classify("[image]", attachment="image").name == I.PHOTO


async def test_language_follows_the_person():
    assert I.is_hinglish("Kitna padega bhai") and I.is_hinglish("मुझे चाहिए")
    assert not I.is_hinglish("Price please") and not I.is_hinglish("Hi")


# --- wording safety (pure) -------------------------------------------------------------

async def test_every_text_passes_the_lint_and_is_short():
    for item in T.catalogue():
        assert item["lint"] == [], item["key"]


@pytest.mark.parametrize("bad", [
    "Confirm for just ₹1,000. Pay the balance before delivery.", "Get an Amex style card", "We clone your card",
    "Transfer the chip into metal", "Visit https://bit.ly/x now", "Share your OTP", "LIMITED OFFER today",
    "duplicate card available", "Rs 2999 only",
])
async def test_lint_blocks_the_metalexpress_failure_modes(bad):
    assert T.lint(bad)


async def test_messages_read_like_a_brand():
    for key, langs in T.TEXTS.items():
        for v in (v for vs in langs.values() for v in vs):
            assert "auto-reply" not in v.lower(), key
    assert "Premier Onyx" in T.render("pr_opener", seed=1, card="Premier Onyx")
    assert "'details'" not in T.render("pr_opener", seed=2, card="Sovereign")
    assert len(T.DETAILS_BUTTON) <= 20 and len(T.WA_BUTTON) <= 15
    title, subtitle = T.card_lines(T.render("dm_card", seed=0, card="Premier Onyx"))
    assert title.startswith("Premier Onyx") and 0 < len(subtitle) <= 80 and "WhatsApp" in subtitle
    assert T.prefill("Premier Onyx", "price", "K7F2Q").endswith("(ref K7F2Q)")
    assert B.card_image_url("Premier Onyx").endswith("/w/card/premier-onyx.jpg")
    assert B.card_image_url("Sovereign").endswith("/w/card/sovereign.jpg") and B.card_image_url("Nope") is None


# --- database fixtures ------------------------------------------------------------------

class FakeIG:
    def __init__(self):
        self.calls, self.fail, self.refuse_buttons = [], None, False

    async def send_private_reply(self, comment_id, message, buttons=None):
        if buttons and self.refuse_buttons:
            raise InstagramAPIError("Invalid parameter", error_code=100)
        return self._go("private_reply", comment_id, message, buttons)

    async def send_button_template(self, to_igsid, text_, buttons):
        return self._go("dm", to_igsid, text_, buttons)

    async def send_generic_template(self, to_igsid, elements):
        return self._go("card", to_igsid, elements)

    async def hide_comment(self, comment_id, hide=True):
        return self._go("hide", comment_id, hide)

    def _go(self, *call):
        if self.fail:
            raise self.fail
        self.calls.append(call)
        return {"message_id": LONG_MID()}


@pytest_asyncio.fixture
async def bridge():
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("ALTER TABLE channels ADD COLUMN IF NOT EXISTS token_expires_at timestamptz"))
        await conn.execute(text("ALTER TABLE channels ADD COLUMN IF NOT EXISTS token_refreshed_at timestamptz"))
        for t in ("ig_bridge_actions", "ig_handoffs", "ig_reels", "ig_bridge_state"):
            await conn.execute(text(f"DELETE FROM {t}"))
    account, media = "1784" + str(uuid4().int)[:13], "18" + str(uuid4().int)[:15]
    async with async_session_maker() as db:
        brand = Brand(id=uuid4(), slug="igb-" + uuid4().hex, name="Synthetic")
        db.add(brand); await db.flush()
        channel = Channel(id=uuid4(), brand_id=brand.id, phone_number_id=account, is_active=True,
                          channel_type=ConversationChannel.INSTAGRAM, access_token="IGAA" + "x" * 150)
        db.add(channel)
        db.add(IgReel(media_id=media, keyword="ONYX", aliases=["onix"], card_name="Premier Onyx",
                      fact_line="Premier Onyx is a Spartan helmet laser-engraved on hand-finished metal."))
        db.add(IgBridgeState(id=1, mode="shadow"))
        await db.commit()
    fake = FakeIG()
    state = NS(account=account, media=media, channel=channel, fake=fake)

    async def set_state(**kw):
        async with async_session_maker() as db:
            await db.execute(update(IgBridgeState).where(IgBridgeState.id == 1).values(**kw))
            await db.commit()

    async def go_live(comments=True):
        await set_state(mode="auto", comments_enabled=comments,
                        approved_texts={k: T.text_hash(k) for k in T.TEXTS})

    async def comment(text_, *, author=None, age=timedelta(0), media_id=None):
        async with async_session_maker() as db:
            c = Comment(channel_id=channel.id, ig_comment_id="1" + str(uuid4().int)[:17], ig_media_id=media_id or media,
                        text=text_, author_ig_id=author or str(uuid4().int)[:16], author_username="synthetic",
                        status=CommentStatus.KEPT, is_reply=False, comment_created_time=NOW() - age)
            db.add(c); await db.commit()
            ch = await db.get(Channel, channel.id)
            return await B.plan_comment(db, ch, c), c

    async def dm(text_, *, igsid=None, attachment=None, minutes_ago=0):
        igsid = igsid or str(uuid4().int)[:16]
        async with async_session_maker() as db:
            cust = await db.scalar(select(Customer).where(Customer.instagram_id == igsid))
            if cust is None:
                cust = Customer(id=uuid4(), instagram_id=igsid, name="Synthetic"); db.add(cust); await db.flush()
            conv = await db.scalar(select(Conversation).where(Conversation.customer_id == cust.id))
            if conv is None:
                conv = Conversation(id=uuid4(), brand_id=brand.id, channel_id=channel.id, customer_id=cust.id,
                                    channel=ConversationChannel.INSTAGRAM, needs_attention=True)
                db.add(conv)
            conv.last_customer_message_at = NOW() - timedelta(minutes=minutes_ago)
            msg = Message(id=uuid4(), conversation_id=conv.id, content=text_, sender_type=SenderType.CUSTOMER,
                          instagram_message_id=LONG_MID())
            db.add(msg); await db.commit()
            ch = await db.get(Channel, channel.id)
            return await B.plan_dm(db, ch, conv, cust, msg, attachment=attachment), conv, igsid

    async def due_now():
        async with async_session_maker() as db:
            await db.execute(update(IgBridgeAction).where(IgBridgeAction.status == "planned")
                             .values(scheduled_at=NOW() - timedelta(seconds=1)))
            await db.commit()

    async def tick():
        await due_now()
        return await B.tick(client_for=lambda ch: fake)

    async def get(action_id):
        async with async_session_maker() as db:
            return await db.get(IgBridgeAction, action_id)

    state.set_state, state.go_live, state.comment, state.dm, state.tick, state.get = set_state, go_live, comment, dm, tick, get
    yield state
    await engine.dispose()


# --- comments ------------------------------------------------------------------------------

async def test_shadow_mode_decides_but_never_sends(bridge):
    action, _ = await bridge.comment("Onix🔥")
    assert action.kind == "private_reply" and action.status == "shadow" and action.intent == I.KEYWORD
    assert "Premier Onyx" in action.text and action.text.startswith("H") and action.text_key == "pr_opener"
    assert action.payload["buttons"] == [{"type": "postback", "title": "Send me the details", "payload": B.DETAILS_PAYLOAD}]
    await bridge.tick()
    assert bridge.fake.calls == []


async def test_comment_decisions_follow_the_rules(bridge):
    assert (await bridge.comment("❤️❤️"))[0].kind == "none"
    assert (await bridge.comment("RIP NFC😂"))[0].kind == "none"
    assert (await bridge.comment("will NFC WORK??🛜"))[0].kind == "private_reply"
    assert (await bridge.comment("Bro ye chiz legal hai"))[0].kind == "human"
    assert (await bridge.comment("Aadhar card ban jayega"))[0].kind == "none"
    assert (await bridge.comment("Price", age=timedelta(days=8)))[0] is None  # private-reply right expired


async def test_live_private_reply_once_per_person_per_reel(bridge):
    await bridge.go_live()
    author = str(uuid4().int)[:16]
    first, c = await bridge.comment("Onyx", author=author)
    assert first.status == "planned"
    assert (await bridge.tick())["sent"] == 1
    assert bridge.fake.calls[0][:2] == ("private_reply", c.ig_comment_id)
    assert bridge.fake.calls[0][3][0]["title"] == "Send me the details"
    assert len((await bridge.get(first.id)).provider_message_id) > 160
    again, _ = await bridge.comment("Price?", author=author)
    assert again.kind == "none" and "already replied" in again.reason


async def test_comment_replies_have_their_own_switch(bridge):
    await bridge.go_live(comments=False)
    action, _ = await bridge.comment("Onyx")
    assert action.status == "shadow"


async def test_unapproved_or_unsafe_text_is_never_sent(bridge):
    await bridge.go_live()
    await bridge.set_state(approved_texts={})
    a, _ = await bridge.comment("Onyx")
    await bridge.tick()
    assert (await bridge.get(a.id)).status == "skipped" and bridge.fake.calls == []
    await bridge.go_live()
    b, _ = await bridge.comment("Price")
    async with async_session_maker() as db:
        await db.execute(update(IgBridgeAction).where(IgBridgeAction.id == b.id)
                         .values(text="Confirm for just ₹1,000. Pay the balance before delivery."))
        await db.commit()
    await bridge.tick()
    assert (await bridge.get(b.id)).status == "failed" and bridge.fake.calls == []


async def test_hourly_cap_holds_the_rest_back(bridge):
    await bridge.go_live()
    await bridge.set_state(settings={"private_replies_per_hour": 1})
    await bridge.comment("Onyx"); await bridge.comment("Price")
    out = await bridge.tick()
    assert out["sent"] == 1 and len(bridge.fake.calls) == 1


async def test_junk_comments_are_hidden_not_answered(bridge):
    action, c = await bridge.comment("Like pls 🙏 follow back")
    assert action.kind == "hide_comment" and action.status == "shadow"
    await bridge.go_live()
    action, c = await bridge.comment("15agegirl")
    await bridge.tick()
    assert ("hide", c.ig_comment_id, True) in bridge.fake.calls
    async with async_session_maker() as db:
        assert (await db.get(Comment, c.id)).status == CommentStatus.HIDDEN


# --- enforcement ------------------------------------------------------------------------------

async def test_meta_warning_pauses_everything_until_a_person_resumes(bridge):
    await bridge.go_live()
    a, _ = await bridge.comment("Onyx")
    b, _ = await bridge.comment("Price")
    bridge.fake.fail = InstagramAPIError("Action blocked", error_code=368)
    await bridge.tick()
    async with async_session_maker() as db:
        st = await B.get_state(db)
        assert st.paused and "368" in st.pause_reason
    statuses = {(await bridge.get(a.id)).status, (await bridge.get(b.id)).status}
    assert statuses == {"failed", "cancelled"}
    bridge.fake.fail = None
    c, _ = await bridge.comment("Onix")
    assert c.status == "shadow"  # nothing queues while paused
    await bridge.tick()
    assert bridge.fake.calls == []


async def test_per_person_window_error_does_not_pause(bridge):
    await bridge.go_live()
    await bridge.comment("Onyx")
    bridge.fake.fail = InstagramAPIError("outside window", error_code=10,
                                         details={"error": {"error_subcode": 2534022}})
    await bridge.tick()
    async with async_session_maker() as db:
        assert not (await B.get_state(db)).paused


# --- DMs ---------------------------------------------------------------------------------------------

async def test_first_dm_reply_is_english_with_whatsapp_button(bridge):
    await bridge.go_live()
    action, conv, igsid = await bridge.dm("Kitna padega bhai")
    assert action.kind == "dm" and action.text_key == "dm_bridge" and "auto-reply" not in action.text
    assert "WhatsApp" in action.text and "padega" not in action.text  # English first
    assert (await bridge.tick())["sent"] == 1
    buttons = bridge.fake.calls[0][3]
    assert buttons == [{"type": "web_url", "url": buttons[0]["url"], "title": "Open WhatsApp"}]
    assert buttons[0]["url"].endswith("/w/" + action.handoff_code)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, conv.id)
        assert conv.needs_attention is False
        assert await db.scalar(select(Message.id).where(Message.conversation_id == conv.id,
                                                        Message.sender_type == SenderType.AI))


async def test_two_step_reply_gets_the_link_in_their_language(bridge):
    await bridge.go_live()
    author = str(uuid4().int)[:16]
    await bridge.comment("Onyx", author=author)
    await bridge.tick()
    action, _, _ = await bridge.dm("haan bhai bhejo", igsid=author)
    assert action.kind == "dm" and action.text_key == "dm_card" and "WhatsApp pe" in action.text
    assert action.payload["elements"][0]["buttons"][0]["title"] == "Open WhatsApp"


async def test_tapping_send_me_the_details_gets_the_design_card(bridge):
    await bridge.go_live()
    author = str(uuid4().int)[:16]
    await bridge.comment("Onyx", author=author)
    await bridge.tick()
    action, _, _ = await bridge.dm(T.DETAILS_BUTTON, igsid=author)
    assert action.kind == "dm" and action.text_key == "dm_card" and action.text.startswith("Premier Onyx")
    el = action.payload["elements"][0]
    assert el["image_url"].endswith("/w/card/premier-onyx.jpg") and len(el["subtitle"]) <= 80
    assert el["buttons"] == [{"type": "web_url", "url": el["buttons"][0]["url"], "title": "Open WhatsApp"}]
    assert (await bridge.tick())["sent"] == 1
    assert bridge.fake.calls[-1][0] == "card" and bridge.fake.calls[-1][1] == author


async def test_a_refused_button_falls_back_to_one_plain_reply(bridge):
    await bridge.go_live()
    bridge.fake.refuse_buttons = True
    action, c = await bridge.comment("Onyx")
    await bridge.tick()
    after = await bridge.get(action.id)
    assert after.status == "sent" and after.text_key == "pr_two_step" and "'details'" in after.text
    assert len(bridge.fake.calls) == 1 and bridge.fake.calls[0][3] is None


async def test_a_message_is_never_sent_twice(bridge, monkeypatch):
    await bridge.go_live()
    action, _ = await bridge.comment("Onyx")

    async def broken_inbox(*a, **k):
        raise RuntimeError("inbox write failed")
    monkeypatch.setattr(B, "_store_outbound", broken_inbox)
    await bridge.tick(); await bridge.tick(); await bridge.tick()
    assert len(bridge.fake.calls) == 1 and (await bridge.get(action.id)).status == "sent"
    # A send that never reported back is not retried either.
    other, _ = await bridge.comment("Price")
    async with async_session_maker() as db:
        await db.execute(update(IgBridgeAction).where(IgBridgeAction.id == other.id).values(
            status="sending", updated_at=NOW() - timedelta(minutes=30)))
        await db.commit()
    await bridge.tick()
    assert (await bridge.get(other.id)).status == "unknown" and len(bridge.fake.calls) == 1


async def test_our_own_echo_is_not_mistaken_for_a_person(bridge):
    await bridge.go_live()
    action, _ = await bridge.comment("Onyx")
    await bridge.tick()
    sent = await bridge.get(action.id)
    async with async_session_maker() as db:
        assert await B.is_own_echo(db, sent.provider_message_id, sent.author_id)
        assert not await B.is_own_echo(db, LONG_MID(), "999")


async def test_sensitive_dm_is_pointed_to_the_team_without_answering(bridge):
    await bridge.go_live()
    legal, _, _ = await bridge.dm("Bro it's illigal?")
    assert legal.text_key in ("dm_hello", "dm_team") and "legal" not in legal.text.lower()
    dup, _, _ = await bridge.dm("I want duplicate of black metal card")
    assert dup.kind == "human" and dup.text is None


async def test_junk_dm_is_closed_silently(bridge):
    await bridge.go_live()
    action, conv, _ = await bridge.dm("Like comment share.,......❤️‍🔥")
    assert action.kind == "junk"
    await bridge.tick()
    async with async_session_maker() as db:
        conv = await db.get(Conversation, conv.id)
        assert conv.status == ConversationStatus.CLOSED and conv.needs_attention is False
    assert bridge.fake.calls == []
    async with async_session_maker() as db:
        assert await B.junk_senders(db, minimum=1)


async def test_a_person_replying_silences_the_bridge(bridge):
    await bridge.go_live()
    action, conv, igsid = await bridge.dm("Price please")
    async with async_session_maker() as db:  # someone answers from the Instagram app before the send
        db.add(Message(id=uuid4(), conversation_id=conv.id, content="Hi, check WhatsApp", sender_type=SenderType.AGENT))
        await db.commit()
    await bridge.tick()
    assert (await bridge.get(action.id)).status == "cancelled" and bridge.fake.calls == []
    later, _, _ = await bridge.dm("ok", igsid=igsid)
    assert later.kind == "none" and "person" in later.reason


async def test_closed_window_is_never_used(bridge):
    await bridge.go_live()
    action, _, _ = await bridge.dm("Price", minutes_ago=60 * 24)
    await bridge.tick()
    assert (await bridge.get(action.id)).status == "skipped" and bridge.fake.calls == []


async def test_one_link_per_chat_per_day_and_opt_out_is_final(bridge):
    await bridge.go_live()
    first, _, igsid = await bridge.dm("Price")
    second, _, _ = await bridge.dm("Hello?", igsid=igsid)
    assert second.kind == "none" and "already sent" in second.reason
    stop, _, _ = await bridge.dm("stop", igsid=igsid)
    assert stop.intent == I.OPT_OUT


# --- WhatsApp handoff ----------------------------------------------------------------------------

async def test_click_and_whatsapp_ref_close_the_loop(bridge):
    await bridge.go_live()
    action, _, _ = await bridge.dm("Onyx")
    async with async_session_maker() as db:
        url = await B.record_click(db, action.handoff_code)
        assert url.startswith("https://api.whatsapp.com/send?phone=918999010753") and action.handoff_code in url
        wa_cust = Customer(id=uuid4(), phone="+919" + str(uuid4().int)[:9], name="WA")
        db.add(wa_cust); await db.flush()
        wa_conv = Conversation(id=uuid4(), brand_id=(await db.get(Channel, bridge.channel.id)).brand_id,
                               channel_id=bridge.channel.id, customer_id=wa_cust.id, channel=ConversationChannel.WHATSAPP)
        db.add(wa_conv); await db.commit()
        code = await B.link_whatsapp_ref(db, f"Hi CarbonCraft! ... (ref {action.handoff_code})", wa_cust, wa_conv)
        await db.commit()
        h = await db.get(IgHandoff, action.handoff_code)
        assert code == action.handoff_code and h.clicks == 1 and h.wa_customer_id == wa_cust.id
        rows = await B.funnel(db, NOW() - timedelta(days=1))
        assert isinstance(rows, list)


# --- campaigns (ContentStudio registers each reel it posts) -------------------------------

@pytest.mark.parametrize("text", ["PHOTO", "Photo", "photos", "foto", "Photoo 🔥", "photo bhejo", "photu", "Fhoto"])
async def test_campaign_keyword_variants_match(text):
    assert I.matches_keyword(text, ["PHOTO"]) == "PHOTO"


@pytest.mark.parametrize("text", ["Nice", "wow", "beautiful work", "hot"])
async def test_campaign_keyword_does_not_match_everything(text):
    assert I.matches_keyword(text, ["PHOTO"]) is None


@pytest.mark.parametrize("media,keyword,design", [
    ("abc", "PHOTO", "Billionaires Club"), ("18000000000000001", "PRICE", "Billionaires Club"),
    ("18000000000000001", "PH0TO", "Billionaires Club"), ("18000000000000001", "PHOTO", "Amex Black"),
    ("18000000000000001", "PHOTO", "Duplicate card"), ("18000000000000001", "PHOTO", "x"),
])
async def test_campaign_registration_refuses_unsafe_input(media, keyword, design):
    with pytest.raises(C.CampaignError):
        C.validate(media, keyword, design, None)


async def _meta(channel, media_id):
    return {"id": media_id, "permalink": f"https://www.instagram.com/reel/{media_id}/", "timestamp": "2026-10-30T02:30:00+0000"}


async def test_register_is_idempotent_and_catches_up_early_comments(bridge):
    await bridge.go_live()
    media = "18" + str(uuid4().int)[:15]
    early, _ = await bridge.comment("Photo 🔥", media_id=media)  # arrived before the reel was registered
    assert early.kind == "none"
    old, _ = await bridge.comment("photo", media_id=media, age=timedelta(hours=60))  # outside the catch-up window
    async with async_session_maker() as db:
        first = await C.register(db, media_id=media, keyword="photo", design="Billionaires  Club",
                                 slug="billionaire_v2_A", trial=True, verify=_meta)
    assert first["created"] and first["keyword"] == "PHOTO" and first["design"] == "Billionaires Club"
    assert first["comments_caught_up"] == 1 and first["trial"] and first["posted_at"].startswith("2026-10-30")
    async with async_session_maker() as db:
        again = await C.register(db, media_id=media, keyword="PHOTO", design="Billionaires Club", verify=_meta)
        planned = (await db.execute(select(IgBridgeAction).where(
            IgBridgeAction.media_id == media, IgBridgeAction.kind == "private_reply"))).scalars().all()
        assert (await db.get(IgBridgeAction, old.id)).kind == "none"
    assert again["campaign_id"] == first["campaign_id"] and not again["created"] and not again["changed"]
    assert len(planned) == 1 and "Billionaires Club" in planned[0].text and planned[0].status == "planned"
    late, _ = await bridge.comment("Fotu", media_id=media)
    assert late.kind == "private_reply" and late.intent == I.KEYWORD


async def test_a_keyword_shared_by_different_designs_names_no_design_in_dms(bridge):
    async with async_session_maker() as db:
        await C.register(db, media_id="18" + str(uuid4().int)[:15], keyword="PHOTO", design="Billionaires Club", verify=_meta)
        await C.register(db, media_id="18" + str(uuid4().int)[:15], keyword="PHOTO", design="Royal Portrait", verify=_meta)
        assert B.keyword_reel("photo please", await B.active_reels(db)) is None
        assert B.keyword_reel("Onyx", await B.active_reels(db)).card_name == "Premier Onyx"
