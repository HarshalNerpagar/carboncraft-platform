"""
IG Lead Bridge — Instagram listens and points; WhatsApp talks.

When someone on Instagram asks for something (comments the reel's keyword or a
buying question, or DMs us), the bridge answers ONCE, privately, in founder-
approved words, with a carboncraft link that opens WhatsApp with the context
typed in. Mira continues there. Everything sensitive goes to a person; junk is
closed silently; praise is left alone.

Safety, by construction rather than by care:
  * It only answers what a person started. Comments get at most one private
    reply per person per reel; DMs are answered only inside Meta's 24h window.
  * It only says approved texts (ig_bridge_texts), linted at render and at send.
  * It yields to people: any human reply (dashboard or Instagram app) in a chat
    silences it there for 7 days, and a queued send re-checks before it goes.
  * Its caps are a small fraction of Meta's limits, with human-like delays.
  * Any sign of Meta enforcement pauses EVERYTHING until the founder resumes.
  * Modes: off | shadow (decide + log only) | assist (a person approves each
    send) | auto. Comment replies have their own switch on top of the mode.

Every decision is a row in ig_bridge_actions with its reason, so "why did it do
that?" always has an answer.
"""
from __future__ import annotations

import random
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import structlog
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.models import Conversation, Customer, Message, SenderType, MessageType
from app.models.comment import Comment, CommentStatus
from app.models.conversation import ConversationStatus
from app.models.ig_bridge import IgBridgeAction, IgBridgeState, IgHandoff, IgReel
from app.services import ig_bridge_intent as I
from app.services import ig_bridge_texts as T

logger = structlog.get_logger(__name__)

WA_NUMBER = "918999010753"  # CarbonCraft WhatsApp (Mira)
# Deliberately slow to start (founder expects Meta to be strict at first); raise
# via ig_bridge_state.settings once weeks pass without a warning.
DEFAULT_CAPS = {
    "private_replies_per_hour": 10,
    "private_replies_per_day": 60,
    "dms_per_hour": 30,
    "per_author_per_day": 3,
}
PRIVATE_REPLY_DELAY = (15, 45)        # seconds after the comment (the 20 s tick adds up to 20 more)
DM_DELAY = (2, 8)                     # they just wrote or tapped: answer promptly
PRIVATE_REPLY_MAX_AGE = timedelta(days=6, hours=20)   # Meta: 7 days; keep a margin
DM_WINDOW = timedelta(hours=23)                        # Meta: 24 hours; keep a margin
HUMAN_QUIET = timedelta(days=7)
RATE_LIMIT_BACKOFF = timedelta(hours=1)
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
SENDING_STALE = timedelta(minutes=10)  # a send that never reported back is NOT retried
CARD_IMAGES = Path(__file__).resolve().parent.parent / "static" / "ig_cards"   # baked into the image
# Pictures registered later (cs-campaign register --image) live on the uploads volume, shared by
# the backend and the worker and untouched by releases, so a new reel's card needs no release.
CARD_UPLOADS = Path(__file__).resolve().parents[2] / "uploads" / "ig_cards"
DETAILS_PAYLOAD = "IGB_DETAILS"

# How a failed call to Meta is read (classify_error). The SUBCODE is read first:
# Meta puts the same top-level code (10 and 200 are permission errors) on
# account-level trouble and on "this one comment/person cannot be reached".
# Observed live 2026-11-02: one private reply refused with 2534066 (check the
# token's granular scopes, or the comment id) paused the whole bridge for 11 h
# although the same reel had 27 good replies. That is a refusal of one item.
#
#  per_item     -> that action fails, everything else carries on (never pauses)
#  rate_limit   -> back off (DMs: progressive ladder), carry on later
#  enforcement  -> pause EVERYTHING until a person resumes
#  suspect      -> code 10/200 with a subcode we do not know: pause only if it repeats
#  other        -> that action fails; the failure-rate backstop in tick() watches the run
PER_ITEM_SUBCODES = {
    "2534066",  # private reply refused for this comment (granular scopes / comment id invalid); seen live
    "2534014",  # requested user not found; seen live
    "2534022",  # outside the allowed messaging window for that person
    "2018001",  # no matching user found
    "2018108",  # that user cannot be messaged
    "2018278",  # message outside the allowed window
    "1545041",  # that person is not reachable
}
PER_ITEM_CODES = {"551"}  # user unavailable
ENFORCEMENT_SUBCODES = {"2534029"}
ENFORCEMENT_CODES = {"368", "10", "200", "190", "2534029"}  # everything that can mean "the account is in trouble"
RATE_LIMIT_CODES = {"4", "17", "32", "613", "80002", "2534040"}
ENFORCEMENT_WORDS = ("restrict", "blocked from", "spam", "violat", "suspend")
PERMISSION_CODES = {"10", "200"}
SUSPECT_REPEATS = 3                     # unknown-subcode permission errors that, together, mean trouble
SUSPECT_WINDOW = timedelta(minutes=30)
PER_PERSON_CODES = PER_ITEM_SUBCODES | PER_ITEM_CODES  # kept for older callers
# Rate-limit backoff for DMs: grows while Meta keeps saying no, resets with the next good send.
DM_BACKOFF_STEPS = (timedelta(minutes=5), timedelta(minutes=10), timedelta(minutes=20),
                    timedelta(minutes=40), timedelta(minutes=60))
RATE_LIMIT_MARK = "rate limited: "


def now() -> datetime:
    return datetime.now(timezone.utc)


# --- state ---------------------------------------------------------------------

async def get_state(db, *, lock: bool = False) -> IgBridgeState:
    q = select(IgBridgeState).where(IgBridgeState.id == 1)
    if lock:
        q = q.with_for_update()
    state = await db.scalar(q)
    if state is None:  # first boot on a fresh database: start safe
        await db.execute(insert(IgBridgeState).values(id=1, mode="shadow").on_conflict_do_nothing())
        await db.flush()
        state = await db.scalar(q)
    return state


def caps(state) -> dict:
    return {**DEFAULT_CAPS, **{k: v for k, v in (state.settings or {}).items() if k in DEFAULT_CAPS}}


def initial_status(state, kind: str) -> str:
    """Where a planned send starts, given the founder's switches."""
    if kind not in ("private_reply", "dm"):
        return "done"
    mode = state.mode
    if mode == "off":
        return "skipped"
    if mode == "shadow" or state.paused:
        return "shadow"
    if kind == "private_reply" and not state.comments_enabled:
        return "shadow"
    return "awaiting_approval" if mode == "assist" else "planned"


async def pause(db, reason: str, *, actor: str = "system") -> None:
    """Stop all sends now. Only a person can resume (resume())."""
    state = await get_state(db, lock=True)
    if not state.paused:
        state.paused, state.pause_reason, state.paused_at = True, reason[:300], now()
        state.updated_by, state.updated_at = actor, now()
    await db.execute(update(IgBridgeAction).where(IgBridgeAction.status.in_(["planned", "awaiting_approval"]))
                     .values(status="cancelled", error_detail=f"paused: {reason}"[:300], updated_at=now()))
    from app.models.error_log import ErrorLog
    db.add(ErrorLog(operation="instagram_bridge", error_type="IG_BRIDGE_PAUSED", error_code="IG_BRIDGE_PAUSED",
                    error_message=f"Instagram automation paused: {reason}"[:500], retry_able=False))
    await db.commit()
    logger.error("IG bridge PAUSED — founder must resume", reason=reason)


async def resume(db, *, actor: str) -> None:
    state = await get_state(db, lock=True)
    state.paused, state.pause_reason, state.paused_at, state.backoff_until = False, None, None, None
    state.updated_by, state.updated_at = actor, now()
    await db.commit()


# --- registry and helpers -----------------------------------------------------------

async def active_reels(db) -> dict:
    rows = (await db.execute(select(IgReel).where(IgReel.active.is_(True)))).scalars().all()
    return {r.media_id: r for r in rows}


def reel_keywords(reel) -> list:
    return [k for k in ([reel.keyword] + list(reel.aliases or [])) if k] if reel else []


def _reel_age_key(reel):
    """Sort key: when the reel went up (posted_at, else when we registered it), newest last."""
    when = reel.posted_at or reel.created_at or datetime.min.replace(tzinfo=timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    created = reel.created_at or when
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return (when, created, reel.media_id or "")


def keyword_reel(text_: str, reels: dict):
    """The reel a DM's keyword points to: the most recently posted of the active reels that match.

    A keyword DM carries no media id. Keywords are shared by several reels (PHOTO sits on four), and the
    reel that people are being asked to DM about is, in practice, the newest one. None when nothing matches."""
    hits = [r for r in reels.values() if I.matches_keyword(text_, reel_keywords(r))]
    return max(hits, key=_reel_age_key) if hits else None


async def human_owned(db, conversation_id, since: Optional[datetime] = None) -> bool:
    """A person (dashboard or Instagram app) replied in this chat recently."""
    if conversation_id is None:
        return False
    since = since or now() - HUMAN_QUIET
    return bool(await db.scalar(select(func.count(Message.id)).where(
        Message.conversation_id == conversation_id, Message.sender_type == SenderType.AGENT,
        Message.created_at >= since)))


async def _author_load(db, author_id: Optional[str]) -> int:
    if not author_id:
        return 0
    return await db.scalar(select(func.count(IgBridgeAction.id)).where(
        IgBridgeAction.author_id == author_id, IgBridgeAction.kind.in_(["private_reply", "dm"]),
        IgBridgeAction.status.in_(["sent", "sending", "planned", "awaiting_approval"]),
        IgBridgeAction.created_at >= now() - timedelta(hours=24))) or 0


async def _opted_out(db, author_id: Optional[str]) -> bool:
    if not author_id:
        return False
    return bool(await db.scalar(select(func.count(IgBridgeAction.id)).where(
        IgBridgeAction.author_id == author_id, IgBridgeAction.intent == I.OPT_OUT)))


async def mint_handoff(db, *, channel_id, author_id, conversation_id, media_id, card, intent, question) -> str:
    for _ in range(8):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(5))
        res = await db.execute(insert(IgHandoff).values(
            code=code, channel_id=channel_id, author_id=author_id, ig_conversation_id=conversation_id,
            media_id=media_id, card_name=card, intent=intent, question=(question or "")[:300],
        ).on_conflict_do_nothing())
        if res.rowcount:
            return code
    raise RuntimeError("could not mint a unique handoff code")


def _public_base() -> str:
    return (settings.public_base_url or "https://api-dashboard.carboncraft.in").rstrip("/")


def handoff_url(code: str) -> str:
    return f"{_public_base()}/w/{code}"


def slugify_card(card: Optional[str]) -> Optional[str]:
    """The file/route name of a design ("Billionaires Club" -> billionaires-club); fits /w/card/<slug>.jpg."""
    slug = re.sub(r"[^a-z0-9]+", "-", (card or "").lower()).strip("-")[:40].strip("-")
    return slug if len(slug) >= 2 else None


def card_image_file(slug: Optional[str]) -> Optional[Path]:
    """Where a design's picture is: the persistent uploads directory first, then the baked-in one."""
    if not slug or not re.fullmatch(r"[a-z0-9-]{2,40}", slug):
        return None
    for folder in (CARD_UPLOADS, CARD_IMAGES):
        path = folder / f"{slug}.jpg"
        if path.is_file():
            return path
    return None


def card_slug(card: Optional[str]) -> Optional[str]:
    slug = slugify_card(card)
    return slug if card_image_file(slug) else None


def card_image_url(card: Optional[str]) -> Optional[str]:
    """Our own picture of the design (never a reel frame: those can show a customer's bank card)."""
    slug = card_slug(card)
    if not slug:
        return None
    url = f"{_public_base()}/w/card/{slug}.jpg"
    path = card_image_file(slug)
    if path is not None and path.parent == CARD_UPLOADS:
        url += f"?v={int(path.stat().st_mtime)}"  # a replaced picture is a new URL for Meta's cache
    return url


def _seed(key: str) -> int:
    return int.from_bytes(key.encode()[-4:].rjust(4, b"\0"), "big")


async def _record(db, **values) -> Optional[IgBridgeAction]:
    """Insert once per idem_key; a replay of the same event is a no-op."""
    res = await db.execute(insert(IgBridgeAction).values(**values).on_conflict_do_nothing(
        index_elements=[IgBridgeAction.idem_key]).returning(IgBridgeAction.id))
    row_id = res.scalar_one_or_none()
    await db.commit()
    return await db.get(IgBridgeAction, row_id) if row_id else None


# --- comments -----------------------------------------------------------------

async def plan_comment(db, channel, comment: Comment) -> Optional[IgBridgeAction]:
    """Decide what (if anything) to say privately to a new top-level comment."""
    if comment is None or comment.is_reply or not comment.author_ig_id:
        return None
    if comment.author_ig_id == channel.phone_number_id:
        return None  # our own comment
    if comment.status in (CommentStatus.DELETED, CommentStatus.HIDDEN):
        return None
    born = comment.comment_created_time or comment.created_at or now()
    if now() - born > PRIVATE_REPLY_MAX_AGE:
        return None  # the one-shot private-reply right has (nearly) expired
    idem = f"comment:{comment.ig_comment_id}"
    if await db.scalar(select(IgBridgeAction.id).where(IgBridgeAction.idem_key == idem)):
        return None

    state = await get_state(db)
    reels = await active_reels(db)
    reel = reels.get(comment.ig_media_id)
    intent = I.classify(comment.text, keywords=reel_keywords(reel))
    if intent.name == I.ATM_NFC and not I.is_question(comment.text):
        intent = I.Intent(I.OTHER, "mentions ATM/tap but asks nothing (e.g. 'RIP NFC😂')")
    base = dict(idem_key=idem, channel_id=channel.id, source="comment", intent=intent.name,
                author_id=comment.author_ig_id, comment_id=comment.ig_comment_id, media_id=comment.ig_media_id,
                mode=state.mode)

    if intent.name in I.BUYING or intent.name in I.FACTUAL:
        already = await db.scalar(select(func.count(IgBridgeAction.id)).where(
            IgBridgeAction.author_id == comment.author_ig_id, IgBridgeAction.media_id == comment.ig_media_id,
            IgBridgeAction.kind == "private_reply", IgBridgeAction.status.in_(["sent", "planned", "awaiting_approval", "shadow"])))
        if already:
            return await _record(db, **base, kind="none", status="done", reason="already replied to this person on this reel")
        if await _opted_out(db, comment.author_ig_id):
            return await _record(db, **base, kind="none", status="done", reason="person opted out")
        if await _author_load(db, comment.author_ig_id) >= caps(state)["per_author_per_day"]:
            return await _record(db, **base, kind="none", status="done", reason="per-person daily limit reached")
        card = reel.card_name if reel else None
        code, link, key, payload = None, None, "pr_opener", {
            "buttons": [{"type": "postback", "title": T.DETAILS_BUTTON, "payload": DETAILS_PAYLOAD}],
            "fallback_key": "pr_two_step", "card": card}
        if state.comment_flow == "one_step":
            payload = None
            key = "pr_one_step"
            code = await mint_handoff(db, channel_id=channel.id, author_id=comment.author_ig_id, conversation_id=None,
                                      media_id=comment.ig_media_id, card=card, intent=intent.name, question=comment.text)
            link = handoff_url(code)
        body = T.render(key, seed=_seed(idem), card=card, link=link)
        status = initial_status(state, "private_reply")
        delay = random.randint(*PRIVATE_REPLY_DELAY)
        return await _record(db, **base, kind="private_reply", status=status, reason=intent.reason,
                             text_key=key, text=body, handoff_code=code, payload=payload,
                             scheduled_at=now() + timedelta(seconds=delay))
    if intent.name in (I.LEGAL, I.DUPLICATE, I.COMPLAINT, I.NEGATIVE, I.PHONE, I.TEAM):
        return await _record(db, **base, kind="human", status="done", reason=f"{intent.reason}: no public or automated answer")
    if intent.name == I.JUNK:
        # Hide (reversible; the author still sees it, nobody else does). Never delete here.
        status = "shadow" if state.mode in ("shadow", "off") or state.paused else "planned"
        return await _record(db, **base, kind="hide_comment", status=status, reason=intent.reason, scheduled_at=now())
    return await _record(db, **base, kind="none", status="done", reason=intent.reason)


# --- DMs ---------------------------------------------------------------------------

_DM_TEXT = {
    I.GREETING: "dm_hello", I.SHARED_REEL: "dm_shared_reel", I.SHARED_POST: "dm_shared_reel", I.PHOTO: "dm_photo",
    I.KEYWORD: "dm_bridge", I.PRICE: "dm_bridge", I.WANT: "dm_bridge", I.NETWORK: "dm_bridge",
    I.ATM_NFC: "dm_atm_nfc", I.LOCATION: "dm_location", I.INTERNATIONAL: "dm_international",
}


async def plan_dm(db, channel, conversation, customer, message, *, attachment: Optional[str] = None) -> Optional[IgBridgeAction]:
    """Decide what to do with one inbound DM (the 24h window is open: they wrote to us)."""
    if message is None or not message.instagram_message_id:
        return None
    idem = f"dm:{message.instagram_message_id}"
    if await db.scalar(select(IgBridgeAction.id).where(IgBridgeAction.idem_key == idem)):
        return None
    state = await get_state(db)
    reels = await active_reels(db)
    keywords = [k for r in reels.values() for k in reel_keywords(r)]
    intent = I.classify(message.content, attachment=attachment, keywords=keywords)
    author = customer.instagram_id
    base = dict(idem_key=idem, channel_id=channel.id, source="dm", intent=intent.name, author_id=author,
                message_mid=message.instagram_message_id, conversation_id=conversation.id, mode=state.mode)

    if intent.name == I.OPT_OUT:
        return await _record(db, **base, kind="none", status="done", reason="asked us to stop: no more automation")
    if intent.name in (I.JUNK, I.ID_REQUEST):
        return await _record(db, **base, kind="junk", status="shadow" if state.mode in ("shadow", "off") else "planned",
                             reason=intent.reason, scheduled_at=now())
    if await human_owned(db, conversation.id):
        return await _record(db, **base, kind="none", status="done", reason="a person is handling this chat")
    if await _opted_out(db, author):
        return await _record(db, **base, kind="none", status="done", reason="person opted out")

    # The person replied to our two-step private reply: now the window is open, send the link.
    awaiting = await db.scalar(select(IgBridgeAction).where(
        IgBridgeAction.author_id == author, IgBridgeAction.kind == "private_reply",
        IgBridgeAction.text_key.in_(["pr_opener", "pr_two_step"]), IgBridgeAction.status == "sent",
        IgBridgeAction.sent_at >= now() - timedelta(days=7)).order_by(IgBridgeAction.sent_at.desc()).limit(1))
    sensitive = {I.DUPLICATE, I.LEGAL, I.COMPLAINT, I.NEGATIVE, I.PHONE, I.TEAM, I.EMPTY}
    if awaiting is not None and intent.name not in sensitive and not await db.scalar(
            select(func.count(IgBridgeAction.id)).where(
                IgBridgeAction.author_id == author, IgBridgeAction.kind == "dm",
                IgBridgeAction.created_at >= awaiting.sent_at)):
        reel = reels.get(awaiting.media_id)
        return await _plan_dm_send(db, state, {**base, "media_id": awaiting.media_id}, "dm_bridge",
                                   "replied to our private reply", reel=reel, intent=intent.name,
                                   question=message.content, conversation=conversation)
    if intent.name == I.DUPLICATE:
        return await _record(db, **base, kind="human", status="done", reason=f"{intent.reason}: never automated")
    if intent.name not in _DM_TEXT and intent.name not in I.HUMAN_ONLY:
        return await _record(db, **base, kind="none", status="done", reason=intent.reason)
    bridged = await db.scalar(select(func.count(IgBridgeAction.id)).where(
        IgBridgeAction.conversation_id == conversation.id, IgBridgeAction.kind == "dm",
        IgBridgeAction.status.in_(["sent", "planned", "awaiting_approval", "shadow"]),
        IgBridgeAction.created_at >= now() - timedelta(hours=24)))
    if bridged:
        return await _record(db, **base, kind="none", status="done", reason="WhatsApp link already sent today")
    if await _author_load(db, author) >= caps(state)["per_author_per_day"]:
        return await _record(db, **base, kind="none", status="done", reason="per-person daily limit reached")
    reel = keyword_reel(message.content or "", reels) if intent.name == I.KEYWORD else None
    if reel is not None:
        base = {**base, "media_id": reel.media_id}  # per-reel attribution for the funnel
    if intent.name in I.HUMAN_ONLY:
        # Nobody answers Instagram by hand: point them to the team on WhatsApp,
        # without answering the sensitive question here. An unrecognised first
        # message gets the plain hello instead.
        first = intent.name == I.OTHER and not await _bot_spoke(db, conversation.id)
        key = "dm_hello" if first else "dm_team"
    else:
        key = _DM_TEXT[intent.name]
        if reel and reel.fact_line and intent.name == I.KEYWORD:
            key = "dm_reel_fact"
    return await _plan_dm_send(db, state, base, key, intent.reason, reel=reel, intent=intent.name,
                               question=message.content, conversation=conversation)


async def _bot_spoke(db, conversation_id) -> bool:
    return bool(await db.scalar(select(func.count(Message.id)).where(
        Message.conversation_id == conversation_id, Message.sender_type == SenderType.AI)))


async def _plan_dm_send(db, state, base, key, reason, *, reel, intent, question, conversation):
    card = reel.card_name if reel else None
    code = await mint_handoff(db, channel_id=base["channel_id"], author_id=base["author_id"],
                              conversation_id=conversation.id,
                              media_id=base.get("media_id") or (reel.media_id if reel else None),
                              card=card, intent=intent, question=question)
    first = not await _bot_spoke(db, conversation.id)
    # First automated message is English; afterwards follow the person's language.
    lang = "hi" if (not first and I.is_hinglish(question)) else "en"
    buttons = [{"type": "web_url", "url": handoff_url(code), "title": T.WA_BUTTON}]
    image = card_image_url(card) if key in ("dm_bridge", "dm_reel_fact", "dm_shared_reel") else None
    if image:
        # The design itself, with one button: what a customer expects from a brand.
        key = "dm_card"
        body = T.render(key, seed=_seed(base["idem_key"]), lang=lang, card=card)
        title, subtitle = T.card_lines(body)
        payload = {"template": "generic", "elements": [
            {"title": title, "subtitle": subtitle, "image_url": image, "buttons": buttons}]}
    else:
        body = T.render(key, seed=_seed(base["idem_key"]), lang=lang, card=card,
                        fact=reel.fact_line if reel else None)
        payload = {"buttons": buttons}
    return await _record(db, **{**base, "intent": intent}, kind="dm", status=initial_status(state, "dm"),
                         reason=reason, text_key=key, text=body, payload=payload, handoff_code=code,
                         scheduled_at=now() + timedelta(seconds=random.randint(*DM_DELAY)))


async def plan_dm_isolated(channel_id, conversation_id, customer_id, message_id, *, attachment=None):
    """plan_dm in a session of its own: a planning error can never touch the caller's work."""
    from app.core.database import async_session_maker
    from app.models import Channel
    async with async_session_maker() as db:
        channel, conversation = await db.get(Channel, channel_id), await db.get(Conversation, conversation_id)
        customer, message = await db.get(Customer, customer_id), await db.get(Message, message_id)
        if None in (channel, conversation, customer, message):
            return None
        return await plan_dm(db, channel, conversation, customer, message, attachment=attachment)


async def plan_comment_isolated(channel_id, ig_comment_id):
    """plan_comment in a session of its own (see plan_dm_isolated)."""
    from app.core.database import async_session_maker
    from app.models import Channel
    async with async_session_maker() as db:
        channel = await db.get(Channel, channel_id)
        comment = await db.scalar(select(Comment).where(Comment.ig_comment_id == ig_comment_id))
        if channel is None or comment is None:
            return None
        return await plan_comment(db, channel, comment)


async def is_own_echo(db, mid: str, igsid: Optional[str]) -> bool:
    """An echo of a bridge send: by its message id, or a send still in flight to that person."""
    if await db.scalar(select(IgBridgeAction.id).where(IgBridgeAction.provider_message_id == mid).limit(1)):
        return True
    return bool(igsid and await db.scalar(select(IgBridgeAction.id).where(
        IgBridgeAction.author_id == igsid, IgBridgeAction.status.in_(["sending", "unknown"]),
        IgBridgeAction.updated_at >= now() - timedelta(minutes=15)).limit(1)))


# Messages our own Meta Business Suite automations send (founder's "instant reply"
# pointing to WhatsApp). They echo to us like a reply typed in the app, but no
# person wrote them, so they must not silence the bridge.
AUTOMATION_ECHO_PREFIXES = ("⚡ FOR INSTANT REPLIES",)


def is_automation_echo(text_: Optional[str], attachment_types=()) -> bool:
    """A person in the Instagram app cannot send templates or cards; automations can."""
    if any(t in ("template", "generic", "button") for t in (attachment_types or ())):
        return True
    return bool(text_) and text_.strip().upper().startswith(tuple(p.upper() for p in AUTOMATION_ECHO_PREFIXES))


async def on_human_reply(db, conversation_id) -> int:
    """A person answered: cancel anything the bridge had queued in that chat."""
    res = await db.execute(update(IgBridgeAction).where(
        IgBridgeAction.conversation_id == conversation_id,
        IgBridgeAction.status.in_(["planned", "awaiting_approval"])).values(
        status="cancelled", error_detail="a person replied", updated_at=now()))
    await db.commit()
    return res.rowcount or 0


# --- sending -----------------------------------------------------------------------

def _codes(exc) -> tuple[str, str]:
    """(top-level code, subcode) of a Meta error as strings; "" when absent."""
    code = str(getattr(exc, "error_code", "") or "")
    err = (getattr(exc, "details", None) or {}).get("error")
    sub = str((err.get("error_subcode") if isinstance(err, dict) else "") or "")
    return code, sub


def _error_code(exc) -> str:
    code, sub = _codes(exc)
    return str(sub or code or type(exc).__name__)[:32]


def classify_error(exc) -> str:
    """per_item | rate_limit | enforcement | suspect | other. Subcode first, then code, then words."""
    code, sub = _codes(exc)
    if sub in PER_ITEM_SUBCODES:
        return "per_item"
    if sub in RATE_LIMIT_CODES:
        return "rate_limit"
    if sub in ENFORCEMENT_SUBCODES:
        return "enforcement"
    if code in PER_ITEM_CODES:
        return "per_item"
    if code in ENFORCEMENT_CODES - PERMISSION_CODES:
        return "enforcement"
    msg = str(exc).lower()
    if any(w in msg for w in ENFORCEMENT_WORDS):
        return "enforcement"
    if code in PERMISSION_CODES:
        return "suspect" if sub else "enforcement"  # a bare 10/200 stays what it always was
    if code in RATE_LIMIT_CODES:
        return "rate_limit"
    return "other"


def _is_enforcement(exc) -> bool:
    """Would this error pause the bridge at once? (A 'suspect' one pauses only if it repeats: see tick.)"""
    return classify_error(exc) == "enforcement"


def _is_rate_limit(exc) -> bool:
    return classify_error(exc) == "rate_limit"


async def _dm_backoff(db) -> timedelta:
    """How long to hold off after a DM was refused for rate limiting (that refusal is already stored).

    Counts the rate-limit refusals since the last good DM (at most 24 h back): 5, 10, 20, 40, then 60 min.
    A successful DM ends the run, so the next refusal starts again at 5 minutes."""
    day_ago = now() - timedelta(days=1)
    last_ok = await db.scalar(select(func.max(IgBridgeAction.sent_at)).where(
        IgBridgeAction.kind == "dm", IgBridgeAction.status == "sent"))
    since = max(last_ok, day_ago) if last_ok else day_ago
    refused = await db.scalar(select(func.count(IgBridgeAction.id)).where(
        IgBridgeAction.kind == "dm", IgBridgeAction.status == "failed",
        IgBridgeAction.error_detail.like(RATE_LIMIT_MARK + "%"), IgBridgeAction.updated_at >= since)) or 0
    return DM_BACKOFF_STEPS[min(max(refused, 1), len(DM_BACKOFF_STEPS)) - 1]


async def _suspect_is_trouble(db, error_code: str) -> bool:
    """A permission error whose subcode we do not know: trouble only if it keeps happening and is
    most of what is going out (one odd refusal among many good sends is just that item)."""
    since = now() - SUSPECT_WINDOW
    rows = dict((await db.execute(select(IgBridgeAction.status, func.count()).where(
        IgBridgeAction.kind.in_(["private_reply", "dm"]), IgBridgeAction.status.in_(["sent", "failed"]),
        IgBridgeAction.updated_at >= since).group_by(IgBridgeAction.status))).all())
    same = await db.scalar(select(func.count(IgBridgeAction.id)).where(
        IgBridgeAction.kind.in_(["private_reply", "dm"]), IgBridgeAction.status == "failed",
        IgBridgeAction.error_code == error_code, IgBridgeAction.updated_at >= since)) or 0
    return same >= SUSPECT_REPEATS and same * 2 >= sum(rows.values())


async def _sent_count(db, kind: str, since: datetime) -> int:
    return await db.scalar(select(func.count(IgBridgeAction.id)).where(
        IgBridgeAction.kind == kind, IgBridgeAction.status == "sent", IgBridgeAction.sent_at >= since)) or 0


async def _skip(db, action, status, detail):
    action.status, action.error_detail, action.updated_at = status, detail[:300], now()
    await db.commit()


async def _store_outbound(db, channel, action, mid: Optional[str]) -> None:
    """Record the bot's message in the inbox thread (so its echo is recognised as ours)."""
    from app.services.whatsapp_service import WhatsAppService
    service = WhatsAppService()
    conv_id = action.conversation_id
    if conv_id is None and action.author_id:
        customer, _ = await service.get_or_create_customer_by_instagram(db, action.author_id)
        conv = await service.get_or_create_conversation(db=db, customer_id=customer.id, channel_account=channel)
        conv_id = action.conversation_id = conv.id
    if conv_id is None:
        return
    await service.save_message(db=db, conversation_id=conv_id, content=action.text or "", sender_type=SenderType.AI,
                               message_type=MessageType.TEXT, instagram_message_id=mid, commit=False)
    if action.kind == "dm":
        conv = await db.get(Conversation, conv_id)
        if conv is not None:
            conv.needs_attention = False  # answered and pointed to WhatsApp; a new message re-flags it


async def _close_junk(db, action) -> None:
    conv = await db.get(Conversation, action.conversation_id) if action.conversation_id else None
    if conv is not None:
        conv.needs_attention = False
        conv.status = ConversationStatus.CLOSED
    action.status, action.sent_at, action.updated_at = "done", now(), now()
    await db.commit()


async def _hide_junk_comment(db, action, client_for) -> None:
    from app.models import Channel
    comment = await db.scalar(select(Comment).where(Comment.ig_comment_id == action.comment_id))
    channel = await db.get(Channel, action.channel_id)
    if comment is None or channel is None or comment.status in (CommentStatus.DELETED, CommentStatus.HIDDEN):
        await _skip(db, action, "skipped", "comment already gone or hidden")
        return
    try:
        await client_for(channel).hide_comment(action.comment_id, hide=True)
    except Exception as exc:
        action.status, action.error_code, action.error_detail = "failed", _error_code(exc), str(exc)[:300]
        await db.commit()
        if _is_enforcement(exc):
            await pause(db, f"Meta error {action.error_code} while hiding a junk comment")
        return
    comment.status, comment.action_taken = CommentStatus.HIDDEN, "hidden_junk"
    comment.moderated_at = now()
    action.status, action.sent_at, action.updated_at = "done", now(), now()
    await db.commit()


async def _deliver(client, action, approved: dict) -> dict:
    """One call to Meta for one action. A private reply whose button Meta refuses
    (a validation error, so nothing was delivered) goes out once as plain text."""
    payload = action.payload or {}
    if action.kind == "private_reply":
        if not payload.get("buttons"):
            return await client.send_private_reply(action.comment_id, action.text)
        try:
            return await client.send_private_reply(action.comment_id, action.text, buttons=payload["buttons"])
        except Exception as exc:
            if str(getattr(exc, "error_code", "")) != "100" or _is_enforcement(exc):
                raise
            key = payload.get("fallback_key") or "pr_two_step"
            text_ = T.render(key, seed=_seed(action.idem_key), card=payload.get("card"))
            if T.lint(text_) or approved.get(key) != T.text_hash(key):
                raise
            logger.warning("IG bridge: button refused, sending the plain private reply", error=str(exc)[:160])
            resp = await client.send_private_reply(action.comment_id, text_)
            action.text, action.text_key = text_, key
            return resp
    if payload.get("template") == "generic":
        return await client.send_generic_template(action.author_id, payload["elements"])
    return await client.send_button_template(action.author_id, action.text, payload.get("buttons") or [])


async def tick(client_for=None, limit: int = 10) -> dict:
    """Send what is due. Called every 20 s by the queue worker. Safe to overlap."""
    from app.core.database import async_session_maker
    from app.integrations.instagram_client import instagram_client_for
    from app.models import Channel
    client_for = client_for or instagram_client_for
    out = {"sent": 0, "skipped": 0, "failed": 0, "junk_closed": 0}
    async with async_session_maker() as db:
        state = await get_state(db)
        if state.mode in ("off", "shadow") or state.paused:
            return out
        if state.backoff_until and state.backoff_until > now():
            return out
        limits = caps(state)
        # Plain values: a rollback below must not leave us reading expired ORM state.
        approved, comments_on = dict(state.approved_texts or {}), bool(state.comments_enabled)
        await db.execute(update(IgBridgeAction).where(
            IgBridgeAction.status == "sending", IgBridgeAction.updated_at < now() - SENDING_STALE).values(
            status="unknown", error_detail="no answer from the send; not retried", updated_at=now()))
        await db.commit()
        # At the hourly DM cap, DMs wait where they are (never re-queued behind newer ones, so a
        # backlog is served oldest first) and must not crowd the other kinds out of this batch.
        dm_room = limits["dms_per_hour"] - await _sent_count(db, "dm", now() - timedelta(hours=1))
        batch = select(IgBridgeAction).where(IgBridgeAction.status == "planned", IgBridgeAction.scheduled_at <= now())
        if dm_room <= 0:
            batch = batch.where(IgBridgeAction.kind != "dm")
        due = (await db.execute(batch.order_by(IgBridgeAction.scheduled_at, IgBridgeAction.created_at)
                                .limit(limit).with_for_update(skip_locked=True))).scalars().all()
        for action in due:
            if action.kind == "junk":
                await _close_junk(db, action)
                out["junk_closed"] += 1
                continue
            if action.kind == "hide_comment":
                await _hide_junk_comment(db, action, client_for)
                out["junk_closed"] += 1
                continue
            channel = await db.get(Channel, action.channel_id)
            if channel is None or not channel.is_active:
                await _skip(db, action, "skipped", "channel inactive"); out["skipped"] += 1; continue
            # Re-check everything at send time: the world may have changed since planning.
            if await human_owned(db, action.conversation_id):
                await _skip(db, action, "cancelled", "a person is handling this chat"); out["skipped"] += 1; continue
            if T.text_hash(action.text_key) != approved.get(action.text_key):
                await _skip(db, action, "skipped", "text not approved by the founder"); out["skipped"] += 1; continue
            problems = T.lint(action.text or "")
            if problems:
                await _skip(db, action, "failed", "lint: " + "; ".join(problems)); out["failed"] += 1; continue
            if action.kind == "private_reply":
                if not comments_on:
                    await _skip(db, action, "skipped", "comment replies switched off"); out["skipped"] += 1; continue
                comment = await db.scalar(select(Comment).where(Comment.ig_comment_id == action.comment_id))
                born = (comment.comment_created_time or comment.created_at) if comment else None
                if comment is None or comment.status in (CommentStatus.DELETED, CommentStatus.HIDDEN) or \
                        born is None or now() - born > PRIVATE_REPLY_MAX_AGE:
                    await _skip(db, action, "skipped", "comment gone or too old"); out["skipped"] += 1; continue
                if await _sent_count(db, "private_reply", now() - timedelta(hours=1)) >= limits["private_replies_per_hour"] or \
                        await _sent_count(db, "private_reply", now() - timedelta(days=1)) >= limits["private_replies_per_day"]:
                    action.scheduled_at = now() + timedelta(minutes=10); await db.commit(); continue
            else:
                conv = await db.get(Conversation, action.conversation_id)
                if conv is None or conv.last_customer_message_at is None or now() - conv.last_customer_message_at > DM_WINDOW:
                    await _skip(db, action, "skipped", "24h window closed"); out["skipped"] += 1; continue
                if await _sent_count(db, "dm", now() - timedelta(hours=1)) >= limits["dms_per_hour"]:
                    continue  # over the hourly cap: stays planned, in its place in the queue

            # At most once: mark the row before calling Meta. If anything dies after the
            # call (a crash, a database error), the row stays "sending" and is never
            # retried; a message lost is better than the same message twice.
            # The claim is conditional, so two overlapping ticks can never both send it.
            claimed = await db.execute(update(IgBridgeAction).where(
                IgBridgeAction.id == action.id, IgBridgeAction.status == "planned").values(
                status="sending", updated_at=now()))
            await db.commit()
            if not claimed.rowcount:
                continue
            await db.refresh(action)
            action_id = action.id
            try:
                resp = await _deliver(client_for(channel), action, approved)
            except Exception as exc:
                verdict = classify_error(exc)
                detail = str(exc)[:300]
                if verdict == "rate_limit":
                    detail = (RATE_LIMIT_MARK + detail)[:300]  # a refusal to wait out, not a sign of trouble
                action.status, action.error_code = "failed", _error_code(exc)
                action.error_detail, action.updated_at = detail, now()
                await db.commit()
                out["failed"] += 1
                if verdict == "enforcement":
                    await pause(db, f"Meta error {action.error_code} on {action.kind}: {str(exc)[:160]}")
                    return out
                if verdict == "suspect" and await _suspect_is_trouble(db, action.error_code):
                    await pause(db, f"Meta permission error {action.error_code} keeps repeating on {action.kind}")
                    return out
                if verdict == "rate_limit":
                    wait = await _dm_backoff(db) if action.kind == "dm" else RATE_LIMIT_BACKOFF
                    st = await get_state(db, lock=True)
                    st.backoff_until = now() + wait
                    await db.commit()
                    return out
                # Anything else is about this one comment/person: log the class, never who or what.
                logger.warning("IG bridge: one send refused, carrying on", kind=action.kind,
                               error_code=action.error_code, verdict=verdict)
                continue
            mid = resp.get("message_id") or resp.get("mid")
            action.status, action.sent_at, action.provider_message_id, action.updated_at = "sent", now(), mid, now()
            await db.commit()
            out["sent"] += 1
            try:
                await _store_outbound(db, channel, action, mid)
                await db.commit()
            except Exception as exc:  # the send happened; only the inbox copy is missing
                await db.rollback()
                logger.error("IG bridge: sent but not stored in the inbox", action_id=str(action_id),
                             error_type=type(exc).__name__, error=str(exc)[:200])

        # A run of failures is itself a warning sign.
        # Rate-limit refusals are handled by the backoff and do not count here.
        recent = await db.execute(select(IgBridgeAction.status, func.count()).where(
            IgBridgeAction.kind.in_(["private_reply", "dm"]), IgBridgeAction.status.in_(["sent", "failed"]),
            or_(IgBridgeAction.error_detail.is_(None), ~IgBridgeAction.error_detail.like(RATE_LIMIT_MARK + "%")),
            IgBridgeAction.updated_at >= now() - timedelta(hours=1)).group_by(IgBridgeAction.status))
        counts = dict(recent.all())
        total = sum(counts.values())
        if total >= 5 and counts.get("failed", 0) / total > 0.2:
            await pause(db, f"{counts.get('failed', 0)} of {total} Instagram sends failed in the last hour")
    if any(out.values()):
        logger.info("IG bridge tick", **out)
    return out


async def tick_task(ctx) -> None:
    await tick()


# --- WhatsApp side -----------------------------------------------------------------

REF_RE = re.compile(r"\(ref ([A-Z0-9]{4,8})\)")


async def link_whatsapp_ref(db, content: Optional[str], customer, conversation) -> Optional[str]:
    """A WhatsApp message carrying '(ref XXXXX)' came over the bridge: link it once."""
    m = REF_RE.search(content or "")
    if not m:
        return None
    res = await db.execute(update(IgHandoff).where(IgHandoff.code == m.group(1), IgHandoff.wa_customer_id.is_(None))
                           .values(wa_customer_id=customer.id, wa_conversation_id=conversation.id, wa_started_at=now()))
    return m.group(1) if res.rowcount else None


async def record_click(db, code: str) -> Optional[str]:
    """Count a click on carboncraft.in/w/<code>; return the WhatsApp URL to open."""
    handoff = await db.scalar(select(IgHandoff).where(IgHandoff.code == code).with_for_update())
    if handoff is None:
        return None
    handoff.clicks = (handoff.clicks or 0) + 1
    handoff.first_clicked_at = handoff.first_clicked_at or now()
    await db.commit()
    return f"https://api.whatsapp.com/send?phone={WA_NUMBER}&text={quote(T.prefill(handoff.card_name, handoff.intent, code))}"


# --- measurement -------------------------------------------------------------------

async def funnel(db, since: datetime) -> list[dict]:
    """Per reel: comments → replies → clicks → WhatsApp → orders → ₹. For ContentStudio."""
    rows = (await db.execute(text("""
        WITH c AS (SELECT ig_media_id AS media_id, count(*) AS comments FROM comments
                   WHERE created_at >= :since AND NOT is_reply GROUP BY 1),
        a AS (SELECT media_id,
                count(*) FILTER (WHERE source='comment' AND intent IN ('keyword','price','want','network','atm_nfc','location','international')) AS lead_comments,
                count(*) FILTER (WHERE kind='private_reply' AND status='sent') AS private_replies,
                count(*) FILTER (WHERE kind='dm' AND status='sent') AS dms,
                count(*) FILTER (WHERE kind='human') AS for_team
              FROM ig_bridge_actions WHERE created_at >= :since AND media_id IS NOT NULL GROUP BY 1),
        h AS (SELECT media_id, count(*) AS links, count(*) FILTER (WHERE clicks > 0) AS clicked,
                count(*) FILTER (WHERE wa_customer_id IS NOT NULL) AS whatsapp_starts
              FROM ig_handoffs WHERE created_at >= :since AND media_id IS NOT NULL GROUP BY 1),
        o AS (SELECT h.media_id, count(DISTINCT o.id) AS orders, coalesce(sum(o.amount), 0) AS order_value
              FROM ig_handoffs h JOIN orders o ON o.customer_id = h.wa_customer_id AND o.created_at >= h.wa_started_at
              WHERE h.created_at >= :since AND h.media_id IS NOT NULL GROUP BY 1)
        SELECT coalesce(c.media_id, a.media_id, h.media_id) AS media_id, r.card_name, r.keyword,
               coalesce(c.comments,0) comments, coalesce(a.lead_comments,0) lead_comments,
               coalesce(a.private_replies,0) private_replies, coalesce(a.dms,0) dms, coalesce(a.for_team,0) for_team,
               coalesce(h.links,0) links, coalesce(h.clicked,0) clicked, coalesce(h.whatsapp_starts,0) whatsapp_starts,
               coalesce(o.orders,0) orders, coalesce(o.order_value,0) order_value
        FROM c FULL JOIN a ON a.media_id = c.media_id
               FULL JOIN h ON h.media_id = coalesce(c.media_id, a.media_id)
               LEFT JOIN o ON o.media_id = coalesce(c.media_id, a.media_id, h.media_id)
               LEFT JOIN ig_reels r ON r.media_id = coalesce(c.media_id, a.media_id, h.media_id)
        ORDER BY comments DESC"""), {"since": since})).mappings().all()
    return [dict(r) for r in rows]


async def junk_senders(db, days: int = 30, minimum: int = 2) -> list[dict]:
    """Repeat junk senders, for a person to block by hand in the Instagram app."""
    rows = (await db.execute(text("""
        SELECT a.author_id, max(cu.instagram_username) AS username, count(*) AS junk_messages,
               max(a.created_at) AS last_seen
        FROM ig_bridge_actions a LEFT JOIN customers cu ON cu.instagram_id = a.author_id
        WHERE a.kind = 'junk' AND a.created_at >= now() - make_interval(days => :days)
        GROUP BY a.author_id HAVING count(*) >= :minimum ORDER BY count(*) DESC LIMIT 100"""),
        {"days": days, "minimum": minimum})).mappings().all()
    return [dict(r) for r in rows]
