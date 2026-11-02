"""IG Lead Bridge: understanding, wording safety, decisions and guarded sends.

Real comments/DMs from @carboncraft.india (Oct 2026) drive the classifier tests.
Database tests run on disposable *_customer_pilot_test PostgreSQL with a fake
Instagram client: nothing reaches Meta.
"""
import io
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
        self.fail_if = None  # callable(call tuple) -> exception to raise, or None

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
        if self.fail_if and (err := self.fail_if(call)):
            raise err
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


async def test_a_keyword_shared_by_different_designs_points_to_the_newest_reel(bridge):
    old, new = "18" + str(uuid4().int)[:15], "18" + str(uuid4().int)[:15]
    async with async_session_maker() as db:
        await C.register(db, media_id=old, keyword="PHOTO", design="Billionaires Club", posted_at="2026-10-30T02:30:00+0000", verify=_meta)
        await C.register(db, media_id=new, keyword="PHOTO", design="Royal Portrait", posted_at="2026-11-01T02:30:00+0000", verify=_meta)
        assert B.keyword_reel("photo please", await B.active_reels(db)).media_id == new
        assert B.keyword_reel("Onyx", await B.active_reels(db)).card_name == "Premier Onyx"
        assert B.keyword_reel("nothing here", await B.active_reels(db)) is None


# --- keyword DMs: the reel asks people to DM a word (2026-11-03) ------------------------------------

LIVE_KEYWORDS = ["PHOTO", "BITCOIN", "FIFA", "ONYX", "onix", "oniks", "onex", "SOVEREIGN", "soverign", "CROWN", "CIRCUIT"]


@pytest.mark.parametrize("text", [
    "PHOTO", "photo", "Photo", "pHoTo", "PHOTO 🔥", "🔥photo", "Photoo", "Photoo 🔥", "phto", "Pohto", "Fhoto", "foto", "photos",
    "PHOTO!!", "PHOTO bhejo", "photo wala card", "photo bhej do", "Photo chahiye", "photo price?", "bhai photo", "send photo",
    "bitcoin price?", "BITCOIN", "Bitcion", "Bitcoinn", "Bitcoin card kitna?", "bitcoin 🔥🔥", "BITCOIN bhejo",
    "FIFA", "fifa", "Fifaa", "FIFA wala card", "fifa price", "FIFA bhejo", "Fifa card chahiye",
    "ONYX", "Onix", "Onyxx 🔥", "oynx", "onyx bhejo", "Onyx price?", "SOVEREIGN", "Soverign", "sovreign", "SOVEREIGN bhejo",
    "Crown 7 price", "CROWN bhejo", "Circuit board wala", "Crwon",
])
async def test_keyword_only_dms_are_keyword_intent(text):
    assert I.classify(text, keywords=LIVE_KEYWORDS).name == I.KEYWORD


@pytest.mark.parametrize("text", ["phone number", "Nice", "wow", "hi", "price?", "9876543210 photo"])
async def test_ordinary_words_are_not_the_keyword(text):
    assert I.classify(text, keywords=["PHOTO"]).name != I.KEYWORD


async def test_photo_keyword_loses_to_an_attached_picture_and_wins_without_one():
    kws = ["PHOTO", "ONYX"]
    assert I.classify("photo", keywords=kws).name == I.KEYWORD
    assert I.classify("PHOTO 🔥", attachment=None, keywords=kws).name == I.KEYWORD
    assert I.classify("photo", attachment="image", keywords=kws).name == I.PHOTO
    assert I.classify("Photo bhejo", attachment="image", keywords=kws).name == I.PHOTO
    assert I.classify("[image]", attachment="image", keywords=kws).name == I.PHOTO
    assert I.classify("[image]", attachment="image", keywords=[]).name == I.PHOTO
    assert I.classify("Onyx", attachment="image", keywords=kws).name == I.KEYWORD  # not a photo-like keyword
    assert I.classify("photo", attachment="ig_reel", keywords=kws).name == I.SHARED_REEL


async def test_a_swapped_pair_of_letters_is_one_slip():
    assert I._edit_distance("pohto", "photo") == 1 and I._edit_distance("photo", "photo") == 0
    assert I._edit_distance("abc", "xyz") == 3 and I._edit_distance("kitten", "sitting") == 3


def _reel(media, posted=None, created=None, kw="PHOTO", card="X"):
    return NS(media_id=media, keyword=kw, aliases=[], card_name=card, posted_at=posted, created_at=created)


async def test_keyword_reel_prefers_the_most_recently_posted():
    d = lambda day: datetime(2026, 10, day, tzinfo=timezone.utc)
    reels = {r.media_id: r for r in [_reel("a", posted=d(30), created=d(30), card="Old"),
                                     _reel("b", posted=d(31), created=d(31), card="New"),
                                     _reel("c", posted=d(29), created=d(31), card="Registered late"),
                                     _reel("d", kw="FIFA", posted=d(31), created=d(31))]}
    assert B.keyword_reel("photo", reels).media_id == "b"
    assert B.keyword_reel("fifa", reels).media_id == "d"
    assert B.keyword_reel("nothing", reels) is None and B.keyword_reel("photo", {}) is None
    # No posted_at: the day it was registered counts; a posted_at beats an unposted reel registered earlier.
    reels = {r.media_id: r for r in [_reel("p", posted=None, created=d(28)), _reel("q", posted=d(30), created=d(20))]}
    assert B.keyword_reel("photo", reels).media_id == "q"
    assert B.keyword_reel("photo", {"x": _reel("x", created=datetime(2026, 10, 1))}).media_id == "x"  # naive datetimes


async def test_keyword_dm_matrix_in_the_database(bridge):
    """A reel with a fact line and a card picture: every keyword-like DM gets the card; without a picture, the fact."""
    messages = ["onyx", "ONYX", "Onix 🔥", "Onyxx", "oynx", "Onyx bhejo", "onyx wala card", "Onyx price?", "🔥onyx"]
    for text in messages:
        action, _, _ = await bridge.dm(text)
        assert action.intent == I.KEYWORD and action.kind == "dm", text
        assert action.text_key == "dm_card" and action.text.startswith("Premier Onyx"), text
        assert action.payload["elements"][0]["image_url"].endswith("/w/card/premier-onyx.jpg"), text
        assert action.media_id == bridge.media, text
    # no picture for the design -> the reel's own fact line
    async with async_session_maker() as db:
        await db.execute(update(IgReel).where(IgReel.media_id == bridge.media).values(card_name="Premier Zircon"))
        await db.commit()
    action, _, _ = await bridge.dm("ONYX bhejo")
    assert action.text_key == "dm_reel_fact" and action.text.startswith("Premier Onyx is a Spartan helmet")
    assert action.payload == {"buttons": [{"type": "web_url", "url": action.payload["buttons"][0]["url"], "title": "Open WhatsApp"}]}
    # no fact line either -> the generic bridge text, never nothing
    async with async_session_maker() as db:
        await db.execute(update(IgReel).where(IgReel.media_id == bridge.media).values(fact_line=None))
        await db.commit()
    action, _, _ = await bridge.dm("onyx")
    assert action.text_key == "dm_bridge" and action.intent == I.KEYWORD


async def test_photo_keyword_dms_in_the_database(bridge, tmp_path, monkeypatch):
    monkeypatch.setattr(B, "CARD_UPLOADS", tmp_path / "ig_cards")
    media = "18" + str(uuid4().int)[:15]
    async with async_session_maker() as db:
        await C.register(db, media_id=media, keyword="PHOTO", design="Billionaires Club", verify=_meta,
                         fact="A gold crown on matte black metal.", image=_png_or_jpg(1200, 628))
    for text in ["PHOTO", "photo bhejo", "photo wala card", "Photoo 🔥", "Fhoto", "send photo please"]:
        action, _, _ = await bridge.dm(text)
        assert action.intent == I.KEYWORD and action.text_key == "dm_card", text
        assert action.media_id == media, text
        assert action.payload["elements"][0]["image_url"].startswith(B._public_base() + "/w/card/billionaires-club.jpg?v=")
    # the same word with a picture attached is somebody's own photo
    action, _, _ = await bridge.dm("photo", attachment="image")
    assert action.intent == I.PHOTO and action.text_key == "dm_photo"
    action, _, _ = await bridge.dm("[image]", attachment="image")
    assert action.intent == I.PHOTO
    async with async_session_maker() as db:  # the handoff names the newest PHOTO reel's design
        handoffs = (await db.execute(select(IgHandoff).where(IgHandoff.media_id == media))).scalars().all()
        assert handoffs and all(h.card_name == "Billionaires Club" for h in handoffs)


async def test_keyword_dm_without_a_picture_or_fact_for_a_new_reel_is_the_generic_text(bridge, tmp_path, monkeypatch):
    monkeypatch.setattr(B, "CARD_UPLOADS", tmp_path / "ig_cards")
    async with async_session_maker() as db:
        await C.register(db, media_id="18" + str(uuid4().int)[:15], keyword="BITCOIN", design="Bitcoin", verify=_meta)
    action, _, _ = await bridge.dm("bitcoin price?")
    assert action.intent == I.KEYWORD and action.text_key == "dm_bridge" and "Bitcoin" in action.text


# --- Meta errors: one item vs the account ---------------------------------------------------------------

def _meta_err(code, sub=None, msg="error"):
    return InstagramAPIError(msg, error_code=code, details={"error": {"code": code, **({"error_subcode": sub} if sub else {})}})


FRENCH_2534066 = ("Vérifiez si le token d’accès a assez d’étendues granulaires pour les autorisations Instagram pour les "
                  "réponses privées Instagram. Sinon, vérifiez si l’ID du commentaire est valide")


@pytest.mark.parametrize("code,sub,msg,verdict", [
    (10, 2534066, FRENCH_2534066, "per_item"), (200, 2534066, FRENCH_2534066, "per_item"), (100, 2534066, "x", "per_item"),
    (10, 2534014, "L’utilisateur demandé est introuvable.", "per_item"), (200, 2534014, "x", "per_item"),
    (10, 2534022, "outside window", "per_item"), (100, 2018001, "no matching user", "per_item"),
    (10, 2018108, "x", "per_item"), (10, 2018278, "x", "per_item"), (551, None, "user unavailable", "per_item"),
    (10, 2534066, "your account is restricted for spam", "per_item"),   # the subcode decides, not the words
    (368, None, "Action blocked", "enforcement"), (190, None, "token expired", "enforcement"),
    (10, None, "Permission denied", "enforcement"), (200, None, "Permissions error", "enforcement"),
    (None, 2534029, "x", "enforcement"), (368, 2534066, "x", "per_item"),
    (100, None, "your messaging is restricted", "enforcement"), (None, None, "Account suspended", "enforcement"),
    (10, 2534999, "unknown subcode", "suspect"), (200, 2535000, "unknown subcode", "suspect"),
    (10, 2534999, "this account is restricted", "enforcement"),
    (4, None, "Application request limit reached", "rate_limit"), (613, None, "x", "rate_limit"),
    (10, 2534040, "rate", "rate_limit"), (100, None, "Invalid parameter", "other"), (None, None, "timeout", "other"),
])
async def test_error_classification(code, sub, msg, verdict):
    exc = _meta_err(code, sub, msg) if code or sub else InstagramAPIError(msg)
    assert B.classify_error(exc) == verdict
    assert B._is_enforcement(exc) == (verdict == "enforcement") and B._is_rate_limit(exc) == (verdict == "rate_limit")
    if sub in (2534066, 2534014):
        assert B._error_code(exc) == str(sub)


@pytest.mark.parametrize("code", [10, 200])
async def test_one_refused_private_reply_does_not_pause_the_bridge(bridge, code):
    await bridge.go_live()
    first, _ = await bridge.comment("Onyx")
    bridge.fake.fail = _meta_err(code, 2534066, FRENCH_2534066)
    out = await bridge.tick()
    assert out["failed"] == 1
    refused = await bridge.get(first.id)
    assert refused.status == "failed" and refused.error_code == "2534066"
    async with async_session_maker() as db:
        st = await B.get_state(db)
        assert not st.paused and st.backoff_until is None
    bridge.fake.fail = None
    second, _ = await bridge.comment("Onyx")
    assert (await bridge.tick())["sent"] == 1 and (await bridge.get(second.id)).status == "sent"


async def test_user_not_found_dm_does_not_pause_either(bridge):
    await bridge.go_live()
    gone, _, _ = await bridge.dm("Onyx")
    bridge.fake.fail = _meta_err(100, 2534014, "L’utilisateur demandé est introuvable.")
    await bridge.tick()
    assert (await bridge.get(gone.id)).error_code == "2534014"
    async with async_session_maker() as db:
        assert not (await B.get_state(db)).paused


async def test_a_bare_permission_error_still_pauses(bridge):
    await bridge.go_live()
    await bridge.comment("Onyx")
    bridge.fake.fail = _meta_err(10, None, "Application does not have permission for this action")
    await bridge.tick()
    async with async_session_maker() as db:
        assert (await B.get_state(db)).paused


async def test_an_unknown_subcode_pauses_only_when_it_keeps_happening(bridge):
    await bridge.go_live()
    await bridge.comment("Onyx")
    bridge.fake.fail = _meta_err(10, 2534999, "something new")
    await bridge.tick()
    async with async_session_maker() as db:
        assert not (await B.get_state(db)).paused  # one odd refusal is one item
    for _ in range(2):
        await bridge.comment("Onyx")
    await bridge.tick()
    async with async_session_maker() as db:
        st = await B.get_state(db)
        assert st.paused and "2534999" in st.pause_reason


async def test_an_unknown_subcode_among_many_good_sends_is_just_that_item(bridge):
    await bridge.go_live()
    await bridge.set_state(settings={"dms_per_hour": 100})
    for _ in range(15):
        await bridge.dm("Onyx")
    bridge.fake.fail_if = lambda call: _meta_err(10, 2534999, "odd") if len(bridge.fake.calls) >= 12 else None
    await bridge.tick(); await bridge.tick()
    assert len(bridge.fake.calls) == 12
    async with async_session_maker() as db:
        assert not (await B.get_state(db)).paused


async def test_the_failure_rate_backstop_still_pauses(bridge):
    await bridge.go_live()
    await bridge.set_state(settings={"dms_per_hour": 100})
    for _ in range(6):
        await bridge.dm("Onyx")
    n = {"i": 0}

    def flaky(call):
        n["i"] += 1
        return _meta_err(100, 2534014, "not found") if n["i"] in (2, 4) else None
    bridge.fake.fail_if = flaky
    await bridge.tick()
    async with async_session_maker() as db:
        st = await B.get_state(db)
        assert st.paused and "2 of 6" in st.pause_reason


async def test_one_failure_among_many_sends_stays_below_the_backstop(bridge):
    await bridge.go_live()
    await bridge.set_state(settings={"dms_per_hour": 100})
    for _ in range(10):
        await bridge.dm("Onyx")
    n = {"i": 0}

    def flaky(call):
        n["i"] += 1
        return _meta_err(10, 2534066, FRENCH_2534066) if n["i"] == 3 else None
    bridge.fake.fail_if = flaky
    out = await bridge.tick()
    assert out["sent"] == 9 and out["failed"] == 1
    async with async_session_maker() as db:
        assert not (await B.get_state(db)).paused


# --- throughput -------------------------------------------------------------------------------------------

async def _backoff_minutes(bridge):
    async with async_session_maker() as db:
        until = (await B.get_state(db)).backoff_until
    return round((until - NOW()).total_seconds() / 60) if until else None


async def test_dm_rate_limit_backoff_grows_and_resets_after_a_good_send(bridge):
    await bridge.go_live()
    await bridge.set_state(settings={"dms_per_hour": 400})
    steps = []
    bridge.fake.fail = _meta_err(4, None, "Application request limit reached")
    for _ in range(7):
        await bridge.dm("Onyx")
        await bridge.tick()
        steps.append(await _backoff_minutes(bridge))
        await bridge.set_state(backoff_until=None)  # time passes
    assert steps == [5, 10, 20, 40, 60, 60, 60]
    bridge.fake.fail = None
    await bridge.dm("Onyx")
    assert (await bridge.tick())["sent"] >= 1
    bridge.fake.fail = _meta_err(4, None, "Application request limit reached")
    await bridge.dm("Onyx")
    await bridge.tick()
    assert await _backoff_minutes(bridge) == 5
    async with async_session_maker() as db:
        assert not (await B.get_state(db)).paused


async def test_backoff_blocks_sends_until_it_ends(bridge):
    await bridge.go_live()
    bridge.fake.fail = _meta_err(4, None, "limit")
    await bridge.dm("Onyx"); await bridge.tick()
    bridge.fake.fail = None
    await bridge.dm("Onyx")
    assert (await bridge.tick())["sent"] == 0
    await bridge.set_state(backoff_until=NOW() - timedelta(seconds=1))
    assert (await bridge.tick())["sent"] == 1


async def test_private_reply_rate_limit_keeps_the_flat_hour(bridge):
    await bridge.go_live()
    bridge.fake.fail = _meta_err(4, None, "limit")
    await bridge.comment("Onyx")
    await bridge.tick()
    assert await _backoff_minutes(bridge) == 60


async def _queue_in_order(bridge, n):
    """n planned DMs, scheduled one second apart (oldest first), all due."""
    base = NOW() - timedelta(hours=1)
    ids, authors = [], []
    for i in range(n):
        action, _, igsid = await bridge.dm("Onyx")
        ids.append(action.id); authors.append(igsid)
    async with async_session_maker() as db:
        for i, action_id in enumerate(ids):
            await db.execute(update(IgBridgeAction).where(IgBridgeAction.id == action_id)
                             .values(scheduled_at=base + timedelta(seconds=i)))
        await db.commit()
    return ids, authors


async def test_a_backlog_drains_oldest_first_ten_per_tick(bridge):
    await bridge.go_live()
    await bridge.set_state(settings={"dms_per_hour": 400})
    ids, authors = await _queue_in_order(bridge, 14)
    assert (await B.tick(client_for=lambda ch: bridge.fake))["sent"] == 10
    assert (await B.tick(client_for=lambda ch: bridge.fake))["sent"] == 4
    assert [c[1] for c in bridge.fake.calls] == authors
    assert B.DM_BACKOFF_STEPS[0] == timedelta(minutes=5)


async def test_the_hourly_dm_cap_holds_the_rest_in_place_and_resumes_in_order(bridge):
    await bridge.go_live()
    await bridge.set_state(settings={"dms_per_hour": 3})
    ids, authors = await _queue_in_order(bridge, 6)
    assert (await B.tick(client_for=lambda ch: bridge.fake))["sent"] == 3
    async with async_session_maker() as db:
        before = {a.id: a.scheduled_at for a in (await db.execute(select(IgBridgeAction).where(IgBridgeAction.id.in_(ids[3:])))).scalars()}
    assert (await B.tick(client_for=lambda ch: bridge.fake))["sent"] == 0
    async with async_session_maker() as db:
        rows = (await db.execute(select(IgBridgeAction).where(IgBridgeAction.id.in_(ids[3:])))).scalars().all()
        assert {a.id: a.scheduled_at for a in rows} == before and all(a.status == "planned" for a in rows)
        await db.execute(update(IgBridgeAction).where(IgBridgeAction.id.in_(ids[:3]))
                         .values(sent_at=NOW() - timedelta(minutes=61)))  # the first hour is over
        await db.commit()
    assert (await B.tick(client_for=lambda ch: bridge.fake))["sent"] == 3
    assert [c[1] for c in bridge.fake.calls] == authors


async def test_a_full_dm_hour_does_not_starve_comment_replies(bridge):
    await bridge.go_live()
    await bridge.set_state(settings={"dms_per_hour": 1})
    ids, authors = await _queue_in_order(bridge, 12)
    assert (await B.tick(client_for=lambda ch: bridge.fake))["sent"] == 1
    reply, _ = await bridge.comment("Onyx")
    out = await B.tick(client_for=lambda ch: bridge.fake)
    assert out["sent"] == 0  # the reply is not due yet (15-45 s after the comment) ...
    async with async_session_maker() as db:
        await db.execute(update(IgBridgeAction).where(IgBridgeAction.id == reply.id).values(scheduled_at=NOW()))
        await db.commit()
    assert (await B.tick(client_for=lambda ch: bridge.fake))["sent"] == 1  # ... and then goes out although 11 DMs are older
    assert [c[0] for c in bridge.fake.calls] == ["card", "private_reply"]


# --- campaign registration: fact, aliases and image ---------------------------------------------------------

def _png_or_jpg(w, h, fmt="JPEG", mode="RGB"):
    from PIL import Image
    buf = io.BytesIO()
    Image.new(mode, (w, h), (30, 60, 90) if mode == "RGB" else (30, 60, 90, 128)).save(buf, fmt)
    return buf.getvalue()


@pytest.mark.parametrize("fact", [
    "A gold crown on matte black metal.", "Premier Onyx is a Spartan helmet laser-engraved on hand-finished metal.",
    "Orange bitcoin symbol on carbon black", "  Circuit   traces glowing in green  ",
])
async def test_good_facts_are_accepted_and_tidied(fact):
    out = C.validate_fact(fact, "Crown 7")
    assert out == " ".join(fact.split()) + ("" if fact.strip()[-1] in ".!?" else ".") and len(out) <= C.FACT_MAX
    assert C.validate_fact("", "Crown 7") == "" and C.validate_fact(None, "Crown 7") is None


@pytest.mark.parametrize("fact", [
    "x" * 121, "Only ₹999 for this card", "Get it for Rs 500", "Costs 2 lakh", "Best price in town", "50% off today",
    "Order at https://example.com now", "see carboncraft.in", "Follow @carboncraft", "Delivered in 3 days", "Fast delivery",
    "We guarantee the best finish", "Lifetime warranty", "Free shipping", "Works like an Amex", "Visa style design",
    "Copy of your card", "Discount for you", "Limited offer", "100% safe", "Pay the balance later",
])
async def test_unsafe_facts_are_refused(fact):
    with pytest.raises(C.CampaignError):
        C.validate_fact(fact, "Crown 7")


async def test_aliases_are_cleaned_and_limited():
    assert C.validate_aliases("Foto, FOTOS photu", "PHOTO") == ["foto", "fotos", "photu"]
    assert C.validate_aliases(["photo", "Pic", "pic"], "PHOTO") == ["pic"]
    assert C.validate_aliases("", "PHOTO") == [] and C.validate_aliases(None, "PHOTO") is None
    for bad in ("ph0to", "price", "ab", "x" * 21):
        with pytest.raises(C.CampaignError):
            C.validate_aliases(bad, "PHOTO")
    with pytest.raises(C.CampaignError):
        C.validate_aliases(",".join(f"alias{c}" for c in "abcdefghi"), "PHOTO")


async def test_card_images_are_checked_and_normalised():
    from PIL import Image
    ok = C.prepare_card_image(_png_or_jpg(2400, 1256))
    assert Image.open(io.BytesIO(ok)).size == (1200, 628) and ok[:3] == b"\xff\xd8\xff"
    assert C.prepare_card_image(_png_or_jpg(800, 800)) and C.prepare_card_image(_png_or_jpg(700, 400, "PNG", "RGBA"))[:3] == b"\xff\xd8\xff"
    for bad in (_png_or_jpg(1080, 1920), _png_or_jpg(300, 200), b"", b"not an image", _png_or_jpg(100, 100, "GIF", "RGB"), b"x" * 9_000_000):
        with pytest.raises(C.CampaignError):
            C.prepare_card_image(bad)


async def test_register_stores_fact_aliases_and_image_and_serves_them(bridge, tmp_path, monkeypatch):
    import httpx
    from fastapi import FastAPI
    from app.api import ig_handoff
    monkeypatch.setattr(B, "CARD_UPLOADS", tmp_path / "ig_cards")
    media = "18" + str(uuid4().int)[:15]
    assert B.card_image_url("Billionaires Club") is None
    async with async_session_maker() as db:
        first = await C.register(db, media_id=media, keyword="PHOTO", design="Billionaires Club", verify=_meta,
                                 fact="A gold crown on matte black metal", aliases="foto, fotos",
                                 image=_png_or_jpg(1600, 840))
    assert first["fact"] == "A gold crown on matte black metal." and first["aliases"] == ["foto", "fotos"]
    assert first["card_image"] and first["image_stored"] and first["changed"]
    stored = tmp_path / "ig_cards" / "billionaires-club.jpg"
    assert stored.is_file() and (stored.stat().st_mode & 0o777) == 0o644
    assert not [p for p in (tmp_path / "ig_cards").iterdir() if p.name != "billionaires-club.jpg"]  # no temp files left
    assert B.card_image_url("Billionaires Club").startswith(B._public_base() + "/w/card/billionaires-club.jpg?v=")

    app = FastAPI(); app.include_router(ig_handoff.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        r = await client.get("/w/card/billionaires-club.jpg")
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == stored.read_bytes()
        assert (await client.get("/w/card/premier-onyx.jpg")).status_code == 200      # baked-in cards still served
        assert (await client.get("/w/card/no-such-card.jpg")).status_code == 404
        assert (await client.get("/w/card/NOPE.jpg")).status_code == 404 and (await client.get("/w/card/a.jpg")).status_code == 404
        # an uploaded picture wins over the baked-in one of the same name
        B.CARD_UPLOADS.joinpath("premier-onyx.jpg").write_bytes(C.prepare_card_image(_png_or_jpg(900, 500)))
        assert (await client.get("/w/card/premier-onyx.jpg")).content == B.CARD_UPLOADS.joinpath("premier-onyx.jpg").read_bytes()

    # Leaving the options out keeps what is stored; naming them updates; "" clears.
    async with async_session_maker() as db:
        again = await C.register(db, media_id=media, keyword="PHOTO", design="Billionaires Club", verify=_meta)
        assert again["fact"] == first["fact"] and again["aliases"] == ["foto", "fotos"] and not again["changed"]
        assert not again["image_stored"] and again["card_image"]
        newer = await C.register(db, media_id=media, keyword="PHOTO", design="Billionaires Club", verify=_meta,
                                 fact="Gold crown, black card.", aliases="fotu", image=_png_or_jpg(1200, 628))
        assert newer["changed"] and newer["fact"] == "Gold crown, black card." and newer["aliases"] == ["fotu"]
        cleared = await C.register(db, media_id=media, keyword="PHOTO", design="Billionaires Club", verify=_meta, fact="", aliases="")
        assert cleared["fact"] is None and cleared["aliases"] == [] and cleared["changed"]
        row = await db.scalar(select(IgReel).where(IgReel.media_id == media))
        assert row.fact_line is None and row.aliases == []
    assert B.card_image_url("Billionaires Club")  # the picture stays: only fact and aliases were cleared


async def test_registration_with_a_bad_fact_or_image_changes_nothing(bridge, tmp_path, monkeypatch):
    monkeypatch.setattr(B, "CARD_UPLOADS", tmp_path / "ig_cards")
    media = "18" + str(uuid4().int)[:15]
    async with async_session_maker() as db:
        for kwargs in ({"fact": "Only ₹999"}, {"aliases": "ph0to"}, {"image": _png_or_jpg(1080, 1920)}):
            with pytest.raises(C.CampaignError):
                await C.register(db, media_id=media, keyword="PHOTO", design="Billionaires Club", verify=_meta, **kwargs)
        assert await db.scalar(select(IgReel).where(IgReel.media_id == media)) is None
    assert not (tmp_path / "ig_cards").exists()


async def test_an_alias_registered_with_a_reel_matches_in_dms_and_comments(bridge):
    media = "18" + str(uuid4().int)[:15]
    async with async_session_maker() as db:
        await C.register(db, media_id=media, keyword="PHOTO", design="Billionaires Club", verify=_meta, aliases="picture")
    action, _, _ = await bridge.dm("picture bhejo")
    assert action.intent == I.KEYWORD
    action, _ = await bridge.comment("Picture", media_id=media)
    assert action.kind == "private_reply" and action.intent == I.KEYWORD


def _cli():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("ig_campaign_cli", Path(__file__).resolve().parent.parent / "scripts" / "ig_campaign.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_cli_reads_the_image_from_a_path_or_stdin(tmp_path, monkeypatch):
    cli = _cli()
    jpeg = _png_or_jpg(1200, 628)
    (tmp_path / "card.jpg").write_bytes(jpeg)
    assert cli._read_image(None) is None and cli._read_image(str(tmp_path / "card.jpg")) == jpeg
    monkeypatch.setattr(cli.sys, "stdin", NS(buffer=io.BytesIO(jpeg)))
    assert cli._read_image("-") == jpeg
    monkeypatch.setattr(cli.sys, "stdin", NS(buffer=io.BytesIO(b"")))
    with pytest.raises(C.CampaignError):
        cli._read_image("-")
    with pytest.raises(C.CampaignError):
        cli._read_image(str(tmp_path / "missing.jpg"))
