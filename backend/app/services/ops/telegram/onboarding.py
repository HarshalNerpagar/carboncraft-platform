"""Team onboarding (ARCHITECTURE.md §5 "Onboarding").

1. Founder: /invite → a join code (ops_config "invites", 7 days, 10 uses) → the deep link
   t.me/<bot>?start=join_<code> plus a group invite link (createChatInviteLink, no join request, member limit, expiry).
2. Newcomer opens the deep link: "Which one are you?" with one button per unlinked staff profile (n1:join:<code>:<key>).
3. Tap → an ops_actions proposal kind "staff_link" (founder only) and an Approve / Reject card in the founder's DM
   (n1:link:<action_id>:yes|no). Strangers can tap only the join buttons; everything else is staff-only.
4. Approve → executor links the Telegram id (staff.link_telegram), counts the code use, and queues: a 4-line welcome
   in their language, their member tag in the group (best effort, setChatMemberTag) and a one-line hello in 💬 Team chat.
/start from known staff: personal hello + "📋 My queue". From the founder: a small founder menu.
"""
from __future__ import annotations

import base64
import html
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsAction, OpsStaff
from app.services.ops import actions, config, engine, queries, stages
from app.services.ops import staff as staff_mod
from app.services.ops.telegram import callbacks, registry
from app.services.ops.telegram.client import TelegramError

logger = structlog.get_logger(__name__)

INVITE_TTL = timedelta(days=7)
INVITE_MAX_USES = 10
LINK_TTL = timedelta(hours=48)
KIND = "staff_link"
ROLE_ORDER = (stages.FOUNDER, stages.PAYMENTS, stages.PRODUCTION, stages.DISPATCH, stages.SALES, stages.VIEWER)

WELCOME = {
    "en": ("👋 Welcome to CarbonCraft Ops, {name}!\n"
           "📌 Your orders show up in the group topics, with buttons to move them.\n"
           "✅ Tap a button when a step is done — I'll handle the rest.\n"
           "🧭 /mytasks · /where &lt;phone or code&gt; · /help"),
    "mr": ("👋 CarbonCraft Ops मध्ये स्वागत, {name}!\n"
           "📌 तुमच्या ऑर्डर्स ग्रुपच्या टॉपिक्समध्ये बटणांसह दिसतील.\n"
           "✅ काम झालं की बटण दाबा — बाकी मी बघते.\n"
           "🧭 /mytasks · /where &lt;फोन किंवा कोड&gt; · /help"),
    "hi": ("👋 CarbonCraft Ops में स्वागत है, {name}!\n"
           "📌 आपके ऑर्डर ग्रुप के टॉपिक्स में बटन के साथ दिखेंगे।\n"
           "✅ काम हो जाए तो बटन दबाइए — बाकी मैं देख लूँगी।\n"
           "🧭 /mytasks · /where &lt;फ़ोन या कोड&gt; · /help"),
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def welcome_text(name: str, lang: Optional[str]) -> str:
    return WELCOME.get((lang or "en").lower(), WELCOME["en"]).format(name=html.escape(name))


def member_tag(s: Any) -> str:
    roles = [r for r in ROLE_ORDER if r in set(s.roles or ())]
    return " · ".join(stages.ROLE_LABELS[r] for r in roles[:2])[:16] or "Team"


def who(username: Optional[str], first_name: Optional[str], user_id: Any = None) -> str:
    if username:
        return "@" + html.escape(username)
    return html.escape(first_name or f"user {user_id}")


def my_queue_button() -> list[list[dict]]:
    return [[{"text": "📋 My queue", "callback_data": callbacks.encode_nav("myq"), "style": "primary"}]]


# ---------------------------------------------------------------- invite codes (ops_config "invites")
def new_code() -> str:
    return base64.b32encode(secrets.token_bytes(5)).decode("ascii").lower()


async def create_invite(db: AsyncSession, by: str, *, now: Optional[datetime] = None) -> tuple[str, datetime]:
    now = now or utcnow()
    stored = await config.get(db, "invites", fresh=True)
    codes = {c: v for c, v in (stored.get("codes") or {}).items()
             if _parse(v.get("exp")) and _parse(v.get("exp")) > now}                   # prune expired
    code, exp = new_code(), now + INVITE_TTL
    codes[code] = {"by": by, "exp": exp.isoformat(), "uses": 0}
    await config.set(db, "invites", {"codes": codes}, updated_by=by)
    return code, exp


def _parse(v: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(v))
    except ValueError:
        return None


async def code_valid(db: AsyncSession, code: str, *, now: Optional[datetime] = None) -> bool:
    entry = ((await config.get(db, "invites", fresh=True)).get("codes") or {}).get(code)
    exp = _parse((entry or {}).get("exp"))
    return bool(entry and exp and exp > (now or utcnow()) and int(entry.get("uses", 0)) < INVITE_MAX_USES)


async def _use_code(db: AsyncSession, code: Optional[str]) -> None:
    if not code:
        return
    entry = ((await config.get(db, "invites", fresh=True)).get("codes") or {}).get(code)
    if entry:
        await config.patch(db, "invites", {"codes": {code: {"uses": int(entry.get("uses", 0)) + 1}}}, commit=False)


async def _pending_link(db: AsyncSession, tg_user_id: int) -> Optional[OpsAction]:
    return next((a for a in await actions.pending_for(db, kind=KIND)
                 if int((a.params or {}).get("tg_user_id") or 0) == int(tg_user_id)), None)


# ---------------------------------------------------------------- executor (runs inside actions.decide)
async def _exec_staff_link(db: AsyncSession, action: OpsAction, decider: OpsStaff) -> dict[str, Any]:
    p = dict(action.params or {})
    s = await staff_mod.get_by_key(db, str(p.get("staff_key") or ""))
    tg = int(p.get("tg_user_id") or 0)
    if s is None or not s.active or not tg:
        raise actions.ActionRefused("That staff profile is not available", "not_found")
    if s.telegram_user_id and int(s.telegram_user_id) != tg:
        raise actions.ActionRefused(f"{s.display_name} is already linked", "taken")
    try:
        await staff_mod.link_telegram(db, s, tg, p.get("username"), commit=False)
    except ValueError:
        raise actions.ActionRefused("That Telegram account is already linked", "taken") from None
    await _use_code(db, p.get("code"))
    hub = await config.hub(db)
    await engine.enqueue_outbox(db, "sendMessage", tg, {"text": welcome_text(s.display_name, s.lang),
                                                        "parse_mode": "HTML",
                                                        "reply_markup": {"inline_keyboard": my_queue_button()}},
                                priority=2, dedupe_key=f"join:welcome:{s.key}:{tg}")
    if hub.chat_id is not None:
        await engine.enqueue_outbox(db, "setChatMemberTag", hub.chat_id, {"user_id": tg, "tag": member_tag(s)},
                                    priority=6, dedupe_key=f"join:tag:{s.key}:{tg}", meta={"best_effort": True})
        if hub.topic("team") is not None:
            await engine.enqueue_outbox(db, "sendMessage", hub.chat_id,
                                        {"text": f"👋 <b>{html.escape(s.display_name)}</b> joined the team!",
                                         "parse_mode": "HTML", "disable_notification": True},
                                        thread_id=hub.topic("team"), priority=7,
                                        dedupe_key=f"join:hello:{s.key}:{tg}", meta={"best_effort": True})
    return {"message": f"Linked ✓ {s.display_name}", "staff_key": s.key, "tg_user_id": tg}


# ---------------------------------------------------------------- /invite
async def invite_text(ctx: registry.UpdateContext) -> tuple[str, list[list[dict]]]:
    hub = await config.hub(ctx.db)
    code, exp = await create_invite(ctx.db, getattr(ctx.staff, "key", "founder"))
    deep = f"https://t.me/{hub.bot_username}?start=join_{code}"
    group_link: Optional[str] = None
    note = ""
    if hub.chat_id is not None:
        try:
            res = await ctx.bot.call("createChatInviteLink", chat_id=hub.chat_id, name=f"Team invite {code}",
                                     expire_date=int(exp.timestamp()), member_limit=INVITE_MAX_USES,
                                     creates_join_request=False)
            group_link = res.get("invite_link") if isinstance(res, dict) else None
        except TelegramError as e:
            logger.info("ops_invite_link_failed", error=str(e)[:200])
            note = "\n⚠️ No group link: give me the <b>Invite users</b> admin right."
    else:
        note = "\n⚠️ No group yet: run /setup in the ops group first."
    lines = ["🔗 <b>Invite the team</b> · valid 7 days, 10 people"]
    if group_link:
        lines.append(f"1️⃣ Join the group: {html.escape(group_link)}")
        lines.append(f"2️⃣ Say hi to me: {html.escape(deep)}")
    else:
        lines.append(f"👉 Say hi to me: {html.escape(deep)}")
    lines.append("Forward this to them 👆" + note)
    buttons = ([[{"text": "👥 Join the group", "url": group_link}]] if group_link else []) + \
              [[{"text": "🤖 Open Mira", "url": deep}]]
    return "\n".join(lines), buttons


async def _invite(ctx: registry.UpdateContext) -> None:
    text, buttons = await invite_text(ctx)
    await ctx.reply(text, buttons=buttons, ephemeral=True)


# ---------------------------------------------------------------- /start
async def _start(ctx: registry.UpdateContext) -> None:
    args = (ctx.args or "").strip()
    if args.startswith("join_"):
        await _start_join(ctx, args[5:])
        return
    if ctx.staff is None:
        from app.services.ops.telegram.dispatcher import greet_unknown
        await greet_unknown(ctx)
        return
    name = html.escape(ctx.staff.display_name)
    if staff_mod.can(ctx.staff, "config"):
        await ctx.reply(f"👋 Hi {name}! What do you need?", buttons=[
            [{"text": "🩺 Hub status", "callback_data": callbacks.encode_nav("fm", "status")},
             {"text": "🔗 Invite team", "callback_data": callbacks.encode_nav("fm", "invite")}],
            [{"text": "📋 Today", "callback_data": callbacks.encode_nav("fm", "today"), "style": "primary"}]])
        return
    await ctx.reply(f"👋 Hi {name}! Your work shows up in the ops group topics.\n"
                    "Tap below anytime to see what's waiting for you.", buttons=my_queue_button())


async def _start_join(ctx: registry.UpdateContext, code: str) -> None:
    if ctx.staff is not None:
        await ctx.reply(f"✅ You're already in as <b>{html.escape(ctx.staff.display_name)}</b>.",
                        buttons=my_queue_button())
        return
    if ctx.user is None:
        return
    if not code or not await code_valid(ctx.db, code):
        await ctx.reply("⌛ This invite link has expired — ask the founder for a new one.")
        return
    if await _pending_link(ctx.db, ctx.user.id) is not None:
        await ctx.reply("⏳ I've already asked the founder — hang tight!")
        return
    options = [s for s in await staff_mod.unlinked(ctx.db) if s.key != "founder"]
    if not options:
        await ctx.reply("🙌 Everyone is already linked — please message the founder.")
        return
    btns = [{"text": f"🙋 {s.display_name}", "callback_data": callbacks.encode_nav("join", f"{code}:{s.key}")}
            for s in options]
    await ctx.reply("👋 <b>Welcome to CarbonCraft Ops!</b>\nWhich one are you?",
                    buttons=[btns[i:i + 2] for i in range(0, len(btns), 2)])


async def _on_join(ctx: registry.UpdateContext, cb: callbacks.NavCb) -> None:
    from app.services.ops.telegram.dispatcher import send_api
    code, _, key = cb.arg.partition(":")
    if ctx.staff is not None:
        await ctx.toast("You're already in ✓")
        return
    if ctx.user is None:
        return
    if not await code_valid(ctx.db, code):
        await ctx.toast("Invite expired — ask again")
        return
    target = await staff_mod.get_by_key(ctx.db, key)
    if target is None or not target.active or target.telegram_user_id is not None or target.key == "founder":
        await ctx.toast("Already taken — pick another")
        return
    if await _pending_link(ctx.db, ctx.user.id) is not None:
        await ctx.toast("Already sent ⏳")
        return
    founder = await staff_mod.get_by_key(ctx.db, "founder")
    if founder is None or not founder.telegram_user_id:
        await ctx.toast("The founder isn't set up yet", alert=True)
        return
    u = ctx.user
    act = await actions.create(ctx.db, KIND, params={"staff_key": target.key, "tg_user_id": u.id,
                                                     "username": u.username, "first_name": u.first_name,
                                                     "code": code}, proposed_by="system",
                               allowed_roles=(stages.FOUNDER,), ttl=LINK_TTL)
    name = html.escape(target.display_name)
    await send_api(ctx.bot, "sendMessage", int(founder.telegram_user_id), {
        "text": f"🙋 <b>New teammate</b>\n{who(u.username, u.first_name, u.id)} says they're <b>{name}</b>.\nLink them?",
        "parse_mode": "HTML",
        "reply_markup": {"inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": callbacks.encode_nav("link", f"{act.id}:yes"), "style": "success"},
            {"text": "✖️ Reject", "callback_data": callbacks.encode_nav("link", f"{act.id}:no"), "style": "danger"}]]}},
        meta={"kind": "action", "action_id": act.id}, priority=1)
    if ctx.chat_id is not None and ctx.message_id is not None:
        await send_api(ctx.bot, "editMessageText", ctx.chat_id, {
            "message_id": ctx.message_id, "parse_mode": "HTML",
            "text": f"⏳ Asked the founder to confirm you as <b>{name}</b>.\nI'll message you here."})
    await ctx.toast("Sent to the founder ✓")


async def _on_link(ctx: registry.UpdateContext, cb: callbacks.NavCb) -> None:
    from app.services.ops.telegram.dispatcher import send_api
    aid, _, choice = cb.arg.partition(":")
    d = await actions.decide(ctx.db, aid, ctx.staff, "yes" if choice == "yes" else "no")
    p = dict((d.action.params if d.action is not None else None) or {})
    person = who(p.get("username"), p.get("first_name"), p.get("tg_user_id"))
    target = await staff_mod.get_by_key(ctx.db, str(p.get("staff_key") or "")) if p else None
    name = html.escape(target.display_name if target else str(p.get("staff_key") or "?"))
    if d.code == "executed":
        line = f"✅ Linked {person} as <b>{name}</b>"
    elif d.code == "rejected":
        line = f"✖️ Not linked: {person}"
        if p.get("tg_user_id"):
            await send_api(ctx.bot, "sendMessage", int(p["tg_user_id"]), {
                "text": "🙏 The founder couldn't confirm you yet — please message them directly."})
    elif d.code in ("failed", "expired", "not_pending"):
        line = f"⚠️ {html.escape(d.message)}" if d.code == "failed" else ("⌛ Expired" if d.code == "expired"
                                                                          else "✓ Already handled")
    else:
        await ctx.toast(d.message)
        return
    if ctx.chat_id is not None and ctx.message_id is not None:
        await send_api(ctx.bot, "editMessageText", ctx.chat_id, {"message_id": ctx.message_id, "text": line,
                                                                 "parse_mode": "HTML"},
                       meta={"superseded": True})
    await ctx.toast({"executed": "Linked ✓", "rejected": "Rejected"}.get(d.code, d.message))


# ---------------------------------------------------------------- my queue + founder menu
async def my_queue_text(db: AsyncSession, staff: OpsStaff, limit: int = 10) -> str:
    items = await queries.my_tasks(db, staff, limit=limit)
    if not items:
        return "🎉 Nothing waiting for you right now."
    lines = [f"📋 <b>Your queue</b> · {len(items)}{'+' if len(items) >= limit else ''} waiting"]
    for it in items:
        emoji, word = stages.STAGE_LABELS.get(it.stage, ("•", it.stage.upper()))
        cust = f" · {html.escape(it.customer_name)}" if it.customer_name else ""
        lines.append(f"{emoji} <b>{html.escape(it.order_number or '?')}</b> · {word}{cust}")
    return "\n".join(lines)


async def today_text(db: AsyncSession) -> str:
    counts = await queries.counts_by_stage(db)
    total = sum(counts.values())
    if not total:
        return "📋 <b>Today</b>\nNo live orders in the hub yet."
    parts = [f"{stages.STAGE_LABELS[s][0]} {stages.STAGE_LABELS[s][1]} <b>{counts[s]}</b>"
             for s in stages.ALL_STAGES if counts.get(s)]
    return f"📋 <b>Today</b> · {total} live\n" + "\n".join(parts)


async def _on_myq(ctx: registry.UpdateContext, cb: Any) -> None:
    await ctx.reply(await my_queue_text(ctx.db, ctx.staff), ephemeral=True)
    await ctx.toast("Your queue 👇")


async def _on_founder_menu(ctx: registry.UpdateContext, cb: callbacks.NavCb) -> None:
    if not staff_mod.can(ctx.staff, "config", await config.role_overrides(ctx.db)):
        await ctx.toast("Only the founder can do this")
        return
    if cb.arg == "status":
        from app.services.ops.telegram.setup import status_text
        await ctx.reply(await status_text(ctx.db, ctx.bot), ephemeral=True)
    elif cb.arg == "invite":
        text, buttons = await invite_text(ctx)
        await ctx.reply(text, buttons=buttons, ephemeral=True)
    elif cb.arg == "today":
        await ctx.reply(await today_text(ctx.db), ephemeral=True)
    await ctx.toast("👇")


def register() -> None:
    registry.on_command("start", scopes=("private",), description="Start · your menu")(_start)
    registry.on_command("invite", scopes=("group", "private"), ephemeral=True, permission="invite",
                        description="Invite a teammate")(_invite)
    registry.on_callback("n1:join")(_on_join)
    registry.on_callback("n1:link")(_on_link)
    registry.on_callback("n1:myq")(_on_myq)
    registry.on_callback("n1:fm")(_on_founder_menu)
    actions.register_executor(KIND, _exec_staff_link)
