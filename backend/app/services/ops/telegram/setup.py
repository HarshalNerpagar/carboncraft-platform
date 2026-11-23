"""/setup and /status (founder only).

/setup, typed by the founder in the ops supergroup (forum on). Safe to run any number of times:
- binds hub.chat_id (refuses a second, different group);
- checks Mira's admin rights and lists the missing ones;
- creates the 9 topics of ARCHITECTURE.md §5, reusing ids already in ops_config.hub.topics (a deleted topic is
  re-created; ids are saved one by one, so a crash half-way never duplicates a topic);
- queues one short welcome per topic through the outbox (rate-limited, pinned after sending). A re-run edits the
  pinned welcome only if its text changed (render_hash); it never posts a second one;
- publishes the command menus (group, group admins, private chats, the founder's DM).

/status: hub switch, webhook health, pending updates, outbox backlog, last errors, topics and linked staff.
"""
from __future__ import annotations

import hashlib
import html
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional
from urllib.parse import urlparse

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsOutbox, OpsStaff, OpsTgMessage, OpsTgUpdate
from app.services.ops import config, engine
from app.services.ops import staff as staff_mod
from app.services.ops.telegram import outbox, registry
from app.services.ops.telegram.client import BadRequest, TelegramClient, TelegramError

logger = structlog.get_logger(__name__)

BLUE, YELLOW, VIOLET, GREEN, ROSE, RED = 0x6FB9F0, 0xFFD67E, 0xCB86DB, 0x8EEE98, 0xFF93B2, 0xFB6F5F
REQUIRED_RIGHTS = {"can_manage_topics": "Manage topics", "can_pin_messages": "Pin messages",
                   "can_delete_messages": "Delete messages", "can_invite_users": "Invite users",
                   "can_manage_tags": "Manage tags"}


@dataclass(frozen=True)
class TopicSpec:
    key: str
    name: str
    color: int
    what: str        # what lands here
    who: str         # who acts
    mr: str          # one Marathi line


TOPICS: tuple[TopicSpec, ...] = (
    TopicSpec("today", "📋 Today", BLUE, "Your day at a glance: the {morning} plan and the {evening} wrap-up.",
              "👀 Everyone reads · nothing to tap here", "रोजचा प्लॅन आणि दिवसाचा आढावा इथे येतो."),
    TopicSpec("payments", "💰 Payments", GREEN, "New payments to verify, balances due and COD approvals.",
              "✅ Payments confirms · Sales chases balances", "पेमेंट तपासणी आणि बाकी रक्कम इथे."),
    TopicSpec("design", "🎨 Design", VIOLET, "Orders waiting for card details or a design approval.",
              "✍️ Sales collects details · Production checks the design", "कार्ड डिटेल्स आणि डिझाइन मंजुरी इथे."),
    TopicSpec("production", "🏭 Production", YELLOW, "Cards to make and cards being made. Tap ✨ Made when one is done.",
              "🛠 Production acts", "तयार करायच्या ऑर्डर्स इथे — झालं की ✨ Made दाबा."),
    TopicSpec("dispatch", "📦 Dispatch", BLUE, "Ready to ship: book the label, pack, hand over to the courier.",
              "🚚 Dispatch acts", "पॅकिंग आणि कुरिअर इथे."),
    TopicSpec("pickups", "🔁 Pickups & returns", ROSE, "Cards to collect from customers, and returns on the way back.",
              "📮 Production + Dispatch act", "कार्ड पिकअप आणि रिटर्न्स इथे."),
    TopicSpec("refunds", "💸 Refunds & disputes", ROSE, "Refund requests and cancellations. Money moves only after the founder taps.",
              "🔐 Founder decides · Sales and Payments raise", "रिफंड आणि वाद इथे — निर्णय फाउंडरचा."),
    TopicSpec("escalations", "🚨 Escalations", RED, "Late orders, stuck payments, anything on hold. This topic rings even at night.",
              "🧯 Whoever owns the order acts · Founder watches", "उशीर झालेल्या किंवा अडकलेल्या ऑर्डर्स इथे — लगेच बघा."),
    TopicSpec("team", "💬 Team chat", VIOLET, "Talk freely. Mention a phone or order code and I'll link it to the order.",
              "💬 Everyone", "मोकळ्या गप्पा — फोन किंवा ऑर्डर कोड लिहा, मी ऑर्डरला जोडते."),
)
BY_KEY = {t.key: t for t in TOPICS}


def welcome_text(spec: TopicSpec, hub: Optional[config.HubConfig] = None) -> str:
    times = (hub.digest_times if hub else None) or {"morning": "09:45", "evening": "21:00"}
    what = spec.what.format(morning=_ampm(times.get("morning", "09:45")), evening=_ampm(times.get("evening", "21:00")))
    return f"<b>{html.escape(spec.name)}</b>\n{html.escape(what)}\n{html.escape(spec.who)}\n<i>{html.escape(spec.mr)}</i>"


def _ampm(hhmm: str) -> str:
    try:
        h, m = (int(x) for x in hhmm.split(":"))
    except ValueError:
        return hhmm
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}" if m else f"{h12} {suffix}"


def render_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass
class SetupReport:
    ok: bool = True
    error: Optional[str] = None
    created: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    welcomes_queued: int = 0
    welcomes_edited: int = 0
    missing_rights: list[str] = field(default_factory=list)
    commands: dict[str, int] = field(default_factory=dict)


# ---------------------------------------------------------------- rights, topics, welcomes, commands
_me_cache: dict[int, dict] = {}


async def bot_identity(bot: TelegramClient) -> dict[str, Any]:
    key = id(bot)
    if key not in _me_cache:
        me = await bot.get_me()
        _me_cache[key] = me if isinstance(me, dict) else {}
    return _me_cache[key]


async def missing_rights(bot: TelegramClient, chat_id: int) -> list[str]:
    """Human names of the admin rights Mira lacks in `chat_id` (all of them if she is not an admin)."""
    try:
        me = await bot_identity(bot)
        member = await bot.call("getChatMember", chat_id=chat_id, user_id=me.get("id"))
    except TelegramError as e:
        logger.info("ops_setup_rights_check_failed", error=str(e)[:200])
        return ["(could not check admin rights)"]
    if not isinstance(member, dict):
        return []
    if member.get("status") == "creator":
        return []
    if member.get("status") != "administrator":
        return list(REQUIRED_RIGHTS.values())
    return [label for right, label in REQUIRED_RIGHTS.items() if not member.get(right)]


async def _topic_alive(bot: TelegramClient, chat_id: int, thread_id: int, name: str) -> Optional[bool]:
    """True: the topic exists (renamed back to `name` if needed). False: it is gone. None: cannot tell."""
    try:
        await bot.edit_forum_topic(chat_id, thread_id, name=name)
        return True
    except BadRequest as e:
        d = (e.description or "").lower()
        if "not_modified" in d or "not modified" in d:
            return True
        if any(s in d for s in ("thread not found", "topic_id_invalid", "topic not found", "topic_deleted",
                                "message thread not found")):
            return False
        return None
    except TelegramError:
        return None


async def ensure_topics(db: AsyncSession, bot: TelegramClient, chat_id: int, report: SetupReport,
                        actor: Optional[str] = None) -> dict[str, int]:
    hub = await config.hub(db)
    topics: dict[str, int] = {k: int(v) for k, v in (hub.topics or {}).items() if v is not None}
    for spec in TOPICS:
        tid = topics.get(spec.key)
        if tid is not None:
            alive = await _topic_alive(bot, chat_id, tid, spec.name)
            if alive is not False:
                report.reused.append(spec.key)
                continue
        try:
            t = await bot.create_forum_topic(chat_id, spec.name, icon_color=spec.color)
        except TelegramError as e:
            report.failed[spec.key] = (e.description or type(e).__name__)[:120]
            continue
        topics[spec.key] = int(t["message_thread_id"])
        await config.patch(db, "hub", {"topics": {spec.key: topics[spec.key]}}, updated_by=actor)  # save each id
        report.created.append(spec.key)
    return topics


async def queue_welcome(db: AsyncSession, chat_id: int, spec: TopicSpec, thread_id: int, text: str) -> str:
    """'queued' (new pinned post), 'edited' (text changed) or 'same'. Never commits."""
    h = render_hash(text)
    existing = await db.scalar(select(OpsTgMessage).where(
        OpsTgMessage.chat_id == chat_id, OpsTgMessage.thread_id == thread_id, OpsTgMessage.kind == "welcome",
        OpsTgMessage.superseded.is_(False)).order_by(OpsTgMessage.id.desc()).limit(1))
    payload = {"text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if existing is not None:
        if existing.render_hash == h:
            return "same"
        rid = await engine.enqueue_outbox(db, "editMessageText", chat_id, dict(payload, message_id=existing.message_id),
                                          dedupe_key=f"welcome:{chat_id}:{spec.key}:{existing.message_id}:{h}",
                                          priority=4, meta={"kind": "welcome", "render_hash": h, "topic": spec.key})
        return "edited" if rid else "same"
    rid = await engine.enqueue_outbox(db, "sendMessage", chat_id, dict(payload, disable_notification=True),
                                      thread_id=thread_id, dedupe_key=f"welcome:{chat_id}:{spec.key}:{thread_id}:{h}",
                                      priority=4, meta={"kind": "welcome", "render_hash": h, "pin": True,
                                                        "topic": spec.key})
    return "queued" if rid else "same"


async def _repost_welcome(db: AsyncSession, row: OpsOutbox) -> None:
    """outbox hook: a pinned welcome was deleted by hand → post (and pin) it again."""
    meta = row.meta or {}
    if meta.get("kind") != "welcome" or meta.get("topic") not in BY_KEY or row.chat_id is None:
        return
    hub = await config.hub(db)
    tid = hub.topic(meta["topic"])
    if tid is None:
        return
    text = welcome_text(BY_KEY[meta["topic"]], hub)
    await engine.enqueue_outbox(db, "sendMessage", row.chat_id, {"text": text, "parse_mode": "HTML",
                                                                 "disable_notification": True,
                                                                 "link_preview_options": {"is_disabled": True}},
                                thread_id=tid, priority=4, dedupe_key=f"welcome:repost:{row.id}",
                                meta={"kind": "welcome", "render_hash": render_hash(text), "pin": True,
                                      "topic": meta["topic"]})


def _founder_only(spec: registry.CommandSpec, overrides: Optional[Mapping[str, Any]]) -> bool:
    return bool(spec.permission) and staff_mod.roles_for(spec.permission, overrides) == frozenset()


def _bot_commands(specs: list[registry.CommandSpec]) -> list[dict[str, Any]]:
    out = []
    for s in sorted(specs, key=lambda x: (x.name != "start", x.name)):
        d: dict[str, Any] = {"command": s.name[:32], "description": (s.description or s.name.title())[:256]}
        if s.ephemeral:
            d["is_ephemeral"] = True
        out.append(d)
    return out


async def _set_commands(bot: TelegramClient, specs: list[registry.CommandSpec], scope: dict[str, Any]) -> int:
    cmds = _bot_commands(specs)
    try:
        await bot.set_my_commands(cmds, scope=scope)
    except BadRequest:                                   # older server: no BotCommand.is_ephemeral
        await bot.set_my_commands([{k: v for k, v in c.items() if k != "is_ephemeral"} for c in cmds], scope=scope)
    return len(cmds)


async def publish_commands(db: AsyncSession, bot: TelegramClient, chat_id: Optional[int]) -> dict[str, int]:
    """Command menus per scope. Server-side checks stay authoritative (updates carry no scope)."""
    overrides = await config.role_overrides(db)
    menu = [s for s in registry.COMMANDS.values() if s.in_menu]
    group = [s for s in menu if "group" in s.scopes and not _founder_only(s, overrides)]
    group_admin = [s for s in menu if "group" in s.scopes]
    private = [s for s in menu if "private" in s.scopes and not _founder_only(s, overrides)]
    founder_dm = [s for s in menu if "private" in s.scopes]
    out: dict[str, int] = {}
    try:
        out["private"] = await _set_commands(bot, private, {"type": "all_private_chats"})
        if chat_id is not None:
            out["group"] = await _set_commands(bot, group, {"type": "chat", "chat_id": chat_id})
            out["group_admins"] = await _set_commands(bot, group_admin, {"type": "chat_administrators",
                                                                         "chat_id": chat_id})
        founder = await staff_mod.get_by_key(db, "founder")
        if founder is not None and founder.telegram_user_id:
            out["founder_dm"] = await _set_commands(bot, founder_dm, {"type": "chat",
                                                                      "chat_id": int(founder.telegram_user_id)})
    except TelegramError as e:
        logger.warning("ops_set_commands_failed", error=str(e)[:200])
        out["error"] = 1
    return out


async def run_setup(db: AsyncSession, bot: TelegramClient, chat_id: int, *, actor: Optional[str] = None,
                    is_forum: bool = True) -> SetupReport:
    report = SetupReport()
    if not is_forum:
        return SetupReport(ok=False, error="not_forum")
    hub = await config.hub(db)
    if hub.chat_id is not None and int(hub.chat_id) != int(chat_id):
        return SetupReport(ok=False, error="other_group")
    if hub.chat_id is None:
        await config.patch(db, "hub", {"chat_id": int(chat_id)}, updated_by=actor)
    report.missing_rights = await missing_rights(bot, chat_id)
    topics = await ensure_topics(db, bot, chat_id, report, actor)
    hub = await config.hub(db)
    for spec in TOPICS:
        tid = topics.get(spec.key)
        if tid is None:
            continue
        res = await queue_welcome(db, chat_id, spec, tid, welcome_text(spec, hub))
        report.welcomes_queued += res == "queued"
        report.welcomes_edited += res == "edited"
    await db.commit()
    report.commands = await publish_commands(db, bot, chat_id)
    report.ok = not report.failed
    return report


def report_text(r: SetupReport) -> str:
    if r.error == "not_forum":
        return "🧵 Turn on <b>Topics</b> in the group settings first, then send /setup again."
    if r.error == "other_group":
        return "⚠️ The hub is already set up in another group. Move it with the ops CLI (<code>set-chat</code>)."
    n = len(r.created) + len(r.reused)
    lines = ["✅ <b>Hub is set up</b>" if r.ok else "⚠️ <b>Hub is partly set up</b>",
             f"🧵 Topics: {n}/{len(TOPICS)} ready" + (f" ({len(r.created)} new)" if r.created else "")]
    if r.failed:
        lines.append("❌ Could not create: " + ", ".join(BY_KEY[k].name for k in r.failed))
    if r.welcomes_queued or r.welcomes_edited:
        parts = [f"{r.welcomes_queued} new" if r.welcomes_queued else "", f"{r.welcomes_edited} updated"
                 if r.welcomes_edited else ""]
        lines.append("📌 Welcome notes: " + " · ".join(p for p in parts if p) + " — posting over the next minute")
    else:
        lines.append("📌 Welcome notes: already pinned")
    lines.append("⌨️ Commands: " + ("⚠️ not updated" if r.commands.get("error") else "updated"))
    if r.missing_rights:
        lines.append("🛡 Missing rights: " + ", ".join(r.missing_rights) + "\n→ Group settings · Admins · Mira")
    else:
        lines.append("🛡 Admin rights: all good")
    return "\n".join(lines)


# ---------------------------------------------------------------- /status
def _ago(ts: Optional[datetime], now: Optional[datetime] = None) -> str:
    if ts is None:
        return "never"
    if isinstance(ts, (int, float)):
        ts = datetime.fromtimestamp(ts, tz=timezone.utc)
    s = int(((now or datetime.now(timezone.utc)) - ts).total_seconds())
    if s < 60:
        return f"{max(s, 0)}s ago"
    if s < 3600:
        return f"{s // 60}m ago"
    if s < 86400:
        return f"{s // 3600}h ago"
    return f"{s // 86400}d ago"


async def status_text(db: AsyncSession, bot: TelegramClient) -> str:
    hub = await config.hub(db)
    try:
        info = await bot.get_webhook_info()
        info = info if isinstance(info, dict) else {}
        werr: Optional[str] = None
    except TelegramError as e:
        info, werr = {}, (e.description or type(e).__name__)
    host = urlparse(info.get("url") or "").hostname
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    last_upd = await db.scalar(select(func.max(OpsTgUpdate.received_at)))
    upd_errors = await db.scalar(select(func.count()).where(OpsTgUpdate.received_at > since,
                                                            OpsTgUpdate.error.is_not(None),
                                                            OpsTgUpdate.error != "hub_disabled"))
    last_upd_err = await db.scalar(select(OpsTgUpdate.error).where(OpsTgUpdate.error.is_not(None),
                                                                   OpsTgUpdate.error != "hub_disabled")
                                   .order_by(OpsTgUpdate.received_at.desc()).limit(1))
    b = await outbox.backlog(db)
    active = await db.scalar(select(func.count()).select_from(OpsStaff).where(OpsStaff.active.is_(True))) or 0
    linked = await db.scalar(select(func.count()).select_from(OpsStaff).where(
        OpsStaff.active.is_(True), OpsStaff.telegram_user_id.is_not(None))) or 0
    topics_set = sum(1 for v in (hub.topics or {}).values() if v is not None)
    lines = ["🩺 <b>Hub status</b>",
             "🔌 Hub: " + ("ON ✅" if hub.enabled else "OFF ⏸"),
             "🌐 Webhook: " + (f"{html.escape(host)} · {int(info.get('pending_update_count') or 0)} pending"
                              if host else "⚠️ not set")]
    if werr:
        lines.append("⚠️ Webhook check failed: " + html.escape(werr[:120]))
    if info.get("last_error_message"):
        lines.append(f"⚠️ Telegram saw: {html.escape(str(info['last_error_message'])[:120])} "
                     f"({_ago(info.get('last_error_date'))})")
    lines.append(f"📤 Outbox: {b['queued']} queued · oldest {b['oldest_queued_s']}s · {b['dead_24h']} dead (24h)")
    if b.get("last_error"):
        lines.append("   last error: " + html.escape(str(b["last_error"])[:120]))
    lines.append(f"📥 Last update: {_ago(last_upd)} · {int(upd_errors or 0)} errors (24h)")
    if last_upd_err:
        lines.append("   last error: " + html.escape(str(last_upd_err)[:120]))
    lines.append(f"🧵 Topics: {topics_set}/{len(TOPICS)} · 👥 Linked: {linked}/{active}")
    return "\n".join(lines)


# ---------------------------------------------------------------- handlers
async def _setup(ctx: registry.UpdateContext) -> None:
    chat = (ctx.update.get("message") or {}).get("chat") or {}
    if ctx.chat_id is None:
        return
    report = await run_setup(ctx.db, ctx.bot, int(ctx.chat_id), actor=getattr(ctx.staff, "key", None),
                             is_forum=bool(chat.get("is_forum", True)))
    await ctx.reply(report_text(report), ephemeral=True)


async def _status(ctx: registry.UpdateContext) -> None:
    await ctx.reply(await status_text(ctx.db, ctx.bot), ephemeral=True)


def register() -> None:
    registry.on_command("setup", scopes=("group",), ephemeral=True, permission="setup",
                        description="Create topics, pins and menus")(_setup)
    registry.on_command("status", scopes=("group", "private"), ephemeral=True, permission="config",
                        description="Hub health")(_status)
    outbox.on_edit_target_missing(_repost_welcome)
