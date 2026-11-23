"""Ops Board (Telegram Mini App + plain web): auth helpers, read models and the /board command.

Plugin module (engine.PLUGIN_MODULES): ``register()`` adds the ``/board`` command to the Telegram registry.
The HTTP surface lives in ``app/api/ops.py``; everything it needs beyond core is here, so the router stays thin.

Auth, three ways in (ARCHITECTURE §6):
1. Telegram ``initData`` (HMAC-SHA256, key = HMAC("WebAppData", bot_token)) → ops JWT.
2. A one-time login link (``create_login_link``; 10 minutes, single use; stored hashed as an ``ops_actions`` row of
   kind ``board_login`` with status ``confirmed`` → ``executed`` on use, so it never shows up as a pending proposal).
3. The existing dashboard JWT (cookie/Bearer), mapped to ops_staff by agent id; admins without a mapping are viewers.

Ops JWTs are signed with a key *derived* from the app secret and carry ``aud="ops-board"``: they never verify on the
admin routes (different key) and admin tokens never verify as ops tokens.

Writes never happen here except: the login-link row, an ops_files row + the stored image, and the triage
dismiss list in ops_config["board"]. Stage changes go through engine.apply / undo / adopt (in api/ops.py).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence
from urllib.parse import parse_qsl, quote
from uuid import UUID

import structlog
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.ops import OpsAction, OpsFile, OpsOrderEvent, OpsOrderState, OpsStaff
from app.models.order import Order, OrderStatus
from app.services.ops import config as ops_config
from app.services.ops import queries, stages
from app.services.ops import staff as staff_mod
from app.services.ops.actions import new_action_id
from app.services.ops.stages import FOUNDER, VIEWER, OrderFacts, StageState, Transition

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------- constants
BOARD_URL_ENV = "OPS_BOARD_URL"
DEFAULT_BOARD_URL = "https://dashboard.carboncraft.in/ops"
TOKEN_TTL = timedelta(hours=12)
LOGIN_LINK_TTL = timedelta(minutes=10)
INIT_DATA_MAX_AGE_S = 24 * 3600
JWT_AUDIENCE = "ops-board"
JWT_ALG = "HS256"
LOGIN_KIND = "board_login"
CONFIG_KEY = "board"          # ops_config row owned by the board: {app_short_name, triage_dismissed: {order: iso}}
MAX_PHOTO_BYTES = 12 * 1024 * 1024
PHOTO_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/heic": ".heic",
               "image/heif": ".heif"}
PHOTO_KINDS = ("proof_photo", "card_photo", "design", "other")
THUMB_PX = 480
FILE_URL_TTL_S = 3600


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _v(x: Any) -> Any:
    return getattr(x, "value", x)


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d is not None else None


def _num(d: Optional[Decimal]) -> float:
    return float(d or 0)


# ---------------------------------------------------------------- links
def board_base_url() -> str:
    return (os.environ.get(BOARD_URL_ENV) or DEFAULT_BOARD_URL).rstrip("/")


def board_url(order_number: Optional[str] = None) -> str:
    """Plain web URL of the board (or of one order on it). Works as a ``web_app`` button URL in private chats."""
    base = board_base_url()
    return f"{base}/o/{quote(order_number.strip().upper())}" if order_number else base


def start_param(order_number: Optional[str] = None) -> str:
    """Mini App ``startapp`` payload ([A-Za-z0-9_-], ≤ 64): ``o_CC-2611-0042`` opens that order."""
    if not order_number:
        return "home"
    return "o_" + re.sub(r"[^A-Za-z0-9_-]", "", order_number.strip().upper())[:60]


async def open_link(db: AsyncSession, order_number: Optional[str] = None) -> str:
    """Best link for a group message: the Telegram direct Mini App link (t.me/<bot>/<app>?startapp=…, works in
    groups) once the founder has created the app in BotFather (ops_config.board.app_short_name), else the web URL."""
    cfg = await ops_config.get(db, CONFIG_KEY)
    short = (cfg.get("app_short_name") or "").strip()
    if short:
        hub = await ops_config.hub(db)
        return f"https://t.me/{hub.bot_username}/{short}?startapp={start_param(order_number)}"
    return board_url(order_number)


# ---------------------------------------------------------------- Telegram initData
class InitDataError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class WebAppInit:
    user: dict[str, Any]
    auth_date: int
    start_param: Optional[str] = None
    chat_type: Optional[str] = None
    fields: dict[str, str] = field(default_factory=dict)

    @property
    def user_id(self) -> int:
        return int(self.user["id"])


def init_data_hash(fields: Mapping[str, str], bot_token: str) -> str:
    """hex(HMAC_SHA256(key=HMAC_SHA256("WebAppData", bot_token), data_check_string)) — Telegram WebApps spec."""
    dcs = "\n".join(f"{k}={fields[k]}" for k in sorted(fields) if k != "hash")
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    return hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()


def validate_init_data(init_data: str, bot_token: str, *, max_age_s: int = INIT_DATA_MAX_AGE_S,
                       now: Optional[float] = None) -> WebAppInit:
    """Validate ``Telegram.WebApp.initData``. Raises InitDataError(code) on any problem (never trusts unsafe data).

    Codes: not_configured, malformed, bad_hash, expired, no_user.
    """
    if not bot_token:
        raise InitDataError("not_configured", "Telegram sign-in is not set up on the server")
    if not init_data or len(init_data) > 8192:
        raise InitDataError("malformed", "Sign-in data missing")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise InitDataError("malformed", "Sign-in data unreadable") from None
    fields: dict[str, str] = {}
    for k, v in pairs:
        if k in fields:
            raise InitDataError("malformed", "Sign-in data unreadable")
        fields[k] = v
    given = fields.get("hash", "")
    if not re.fullmatch(r"[0-9a-f]{64}", given):
        raise InitDataError("bad_hash", "Sign-in could not be verified")
    if not hmac.compare_digest(init_data_hash(fields, bot_token), given):
        raise InitDataError("bad_hash", "Sign-in could not be verified")
    try:
        auth_date = int(fields.get("auth_date", ""))
    except ValueError:
        raise InitDataError("malformed", "Sign-in data unreadable") from None
    t = time.time() if now is None else now
    if t - auth_date > max_age_s or auth_date - t > 300:
        raise InitDataError("expired", "Sign-in expired. Close the board and open it again")
    try:
        user = json.loads(fields.get("user") or "null")
    except ValueError:
        raise InitDataError("malformed", "Sign-in data unreadable") from None
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        raise InitDataError("no_user", "Open the board from your own Telegram account")
    return WebAppInit(user=user, auth_date=auth_date, start_param=fields.get("start_param") or None,
                      chat_type=fields.get("chat_type") or None, fields=fields)


def bot_token_from_env() -> str:
    from app.services.ops.telegram.client import TOKEN_ENV
    return os.environ.get(TOKEN_ENV, "")


# ---------------------------------------------------------------- ops JWT
def _jwt_key() -> str:
    from app.core.config import settings
    return hmac.new(settings.secret_key.encode(), b"carboncraft-ops-board-jwt-v1", hashlib.sha256).hexdigest()


def issue_token(staff: OpsStaff, via: str, *, now: Optional[datetime] = None) -> tuple[str, datetime]:
    """Short-lived ops JWT (12 h). Roles are informational; every request re-reads the staff row."""
    from jose import jwt
    now = now or utcnow()
    exp = now + TOKEN_TTL
    claims = {"sub": str(staff.id), "aud": JWT_AUDIENCE, "scope": "ops", "via": via, "roles": list(staff.roles or []),
              "iat": int(now.timestamp()), "exp": int(exp.timestamp())}
    return jwt.encode(claims, _jwt_key(), algorithm=JWT_ALG), exp


def decode_token(token: str) -> Optional[dict[str, Any]]:
    """Claims of a valid ops token, or None (wrong key, audience, scope or expired)."""
    from jose import JWTError, jwt
    try:
        claims = jwt.decode(token, _jwt_key(), algorithms=[JWT_ALG], audience=JWT_AUDIENCE)
    except JWTError:
        return None
    if claims.get("scope") != "ops" or not claims.get("sub"):
        return None
    return claims


# ---------------------------------------------------------------- one-time login link
def _hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


async def create_login_link(db: AsyncSession, staff: OpsStaff, *, commit: bool = True,
                            now: Optional[datetime] = None) -> str:
    """A one-time browser login URL for this staff member (10 minutes, single use). The token rides in the URL
    fragment so it never reaches server logs or referrers. Only its SHA-256 is stored."""
    now = now or utcnow()
    secret = secrets.token_urlsafe(24)
    aid = new_action_id()
    db.add(OpsAction(id=aid, kind=LOGIN_KIND, order_id=None, params={"hash": _hash_secret(secret)},
                     proposed_by=staff.key[:24], allowed_roles=[], status="confirmed", decided_by_staff_id=staff.id,
                     decided_at=now, expires_at=now + LOGIN_LINK_TTL, created_at=now))
    if commit:
        await db.commit()
    else:
        await db.flush()
    return f"{board_base_url()}/login#t={aid}.{secret}"


async def consume_login_link(db: AsyncSession, token: str, *, now: Optional[datetime] = None) -> Optional[OpsStaff]:
    """Exchange a link token for its (active) staff member, exactly once. None if unknown, used, expired."""
    now = now or utcnow()
    aid, _, secret = (token or "").strip().partition(".")
    if not re.fullmatch(r"[a-z2-7]{8}", aid) or not secret or len(secret) > 128:
        return None
    row = await db.scalar(select(OpsAction).where(OpsAction.id == aid, OpsAction.kind == LOGIN_KIND)
                          .with_for_update())
    ok = (row is not None and row.status == "confirmed" and row.expires_at is not None and row.expires_at > now
          and hmac.compare_digest(_hash_secret(secret), str((row.params or {}).get("hash", ""))))
    if not ok:
        await db.commit()
        return None
    assert row is not None
    row.status = "executed"
    row.result = {"used_at": now.isoformat()}
    staff_id = row.decided_by_staff_id
    await db.commit()
    staff = await db.get(OpsStaff, staff_id) if staff_id else None
    return staff if staff is not None and staff.active else None


# ---------------------------------------------------------------- principal (who is looking)
@dataclass
class ViewerStaff:
    """An admin with no ops_staff mapping: read-only (staff.can → only 'view')."""
    display_name: str
    roles: list[str] = field(default_factory=lambda: [VIEWER])
    active: bool = True
    id: Optional[UUID] = None
    key: str = "viewer"
    lang: str = "en"
    telegram_user_id: Optional[int] = None


@dataclass
class Principal:
    staff: Any                    # OpsStaff, or ViewerStaff for unmapped admins
    via: str                      # telegram | link | admin
    agent_id: Optional[UUID] = None

    @property
    def is_staff(self) -> bool:
        return isinstance(self.staff, OpsStaff)

    def can(self, permission: str, overrides: Optional[Mapping[str, Iterable[str]]] = None) -> bool:
        return staff_mod.can(self.staff, permission, overrides)


PERMISSION_KEYS = ("view", "note", "photo", "card_details", "setup", "undo_any")


def describe_principal(p: Principal, overrides: Optional[Mapping[str, Iterable[str]]] = None) -> dict[str, Any]:
    s = p.staff
    return {"id": str(s.id) if s.id else None, "key": s.key, "display_name": s.display_name,
            "roles": list(s.roles or []), "lang": getattr(s, "lang", "en"), "via": p.via,
            "can": {k: p.can(k, overrides) for k in PERMISSION_KEYS}}


# ---------------------------------------------------------------- stage metadata
PHASES: dict[str, str] = {
    "awaiting_payment": "money", "awaiting_details": "prep", "awaiting_card": "prep", "design": "prep",
    "ready_for_production": "make", "in_production": "make", "made": "make", "awaiting_balance": "money",
    "ready_to_ship": "ship", "label_ready": "ship", "packed": "ship", "shipped": "ship", "delivered": "done",
    "on_hold": "hold", "returned": "issue", "refund_requested": "issue", "cancelled": "closed",
}
STAGE_TITLES: dict[str, str] = {
    "awaiting_payment": "Payment", "awaiting_details": "Details", "awaiting_card": "Card pickup", "design": "Design",
    "ready_for_production": "Queued", "in_production": "Making", "made": "Made", "awaiting_balance": "Balance due",
    "ready_to_ship": "Ready to ship", "label_ready": "Label ready", "packed": "Packed", "shipped": "Shipped",
    "delivered": "Delivered", "on_hold": "On hold", "returned": "Returned", "refund_requested": "Refund asked",
    "cancelled": "Cancelled",
}


def stage_meta() -> list[dict[str, Any]]:
    return [{"key": s, "emoji": stages.STAGE_LABELS[s][0], "word": stages.STAGE_LABELS[s][1],
             "title": STAGE_TITLES[s], "phase": PHASES[s], "side": s in stages.SIDE_STAGES,
             "owners": list(stages.STAGE_OWNER_ROLES.get(s, ()))} for s in stages.ALL_STAGES]


# ---------------------------------------------------------------- transitions → buttons + fields
HOLD_REASONS = ("Waiting for customer", "Design not final", "Chip / card issue", "Payment question")


def _split_label(label: str) -> tuple[str, str]:
    head, _, rest = label.partition(" ")
    if rest and not any(ch.isalnum() for ch in head):
        return head, rest
    return "", label


def transition_fields(t: Transition, state: StageState, facts: OrderFacts) -> list[dict[str, Any]]:
    """Inputs the board asks for before a transition (empty = one tap)."""
    awb_known = bool(state.flags.get("awb") or facts.tracking_number)
    if t.name in ("hold", "problem"):
        return [{"name": "reason", "label": "What is the problem?", "kind": "text", "required": True,
                 "choices": list(HOLD_REASONS), "target": "params"}]
    if t.name == "book":
        return [{"name": "awb", "label": "Tracking number (AWB)", "kind": "awb", "required": True, "target": "params"},
                {"name": "courier", "label": "Courier", "kind": "text", "required": False, "target": "params",
                 "choices": ["Delhivery", "DTDC", "Shiprocket", "India Post"]}]
    if t.name == "shipped" and not awb_known:
        return [{"name": "awb", "label": "Tracking number (AWB)", "kind": "awb", "required": True, "target": "params"},
                {"name": "courier", "label": "Courier", "kind": "text", "required": False, "target": "params",
                 "choices": ["Delhivery", "DTDC", "Shiprocket", "India Post"]}]
    if t.name == "cod_ok":
        return [{"name": "cod_amount", "label": "Amount to collect on delivery", "kind": "money", "required": False,
                 "default": _num(facts.balance) if facts.balance > 0 else None, "target": "params"}]
    if t.name in ("refund_req", "cancel"):
        return [{"name": "note", "label": "Reason", "kind": "text", "required": t.name == "cancel", "target": "note"}]
    return []


def transition_view(t: Transition, state: StageState, facts: OrderFacts) -> dict[str, Any]:
    emoji, text = _split_label(t.label)
    return {"name": t.name, "label": t.label, "emoji": emoji, "text": text, "style": t.style, "primary": t.primary,
            "danger": t.style == "danger", "to_stage": stages.resolve_target(t, state, facts, None),
            "fields": transition_fields(t, state, facts), "undo_window_s": t.undo_window_s}


def transitions_for(principal: Principal, state: StageState, facts: OrderFacts,
                    overrides: Optional[Mapping[str, Iterable[str]]] = None) -> list[dict[str, Any]]:
    ts = stages.available_transitions(state, facts, allowed=lambda t: principal.can(t.name, overrides))
    return [transition_view(t, state, facts) for t in ts]


# ---------------------------------------------------------------- list items
def _what(order: Order) -> str:
    design = (order.card_design or "").strip()
    if design:
        return design
    ct = _v(order.card_type) or "card"
    return str(ct).replace("_", " ").capitalize()


def list_item(order: Order, customer: Optional[Customer], state: Optional[OpsOrderState]) -> dict[str, Any]:
    facts = queries.order_facts(order, customer)
    flags = stages.effective_flags(dict(state.flags or {}) if state is not None else {}, facts)
    return {
        "order_number": order.order_number, "stage": state.stage if state is not None else None,
        "live": bool(state is not None and state.live),
        "stage_since": _iso(state.stage_since) if state is not None else None,
        "version": state.version if state is not None else None,
        "due_at": _iso(state.due_at) if state is not None else None,
        "hold_reason": state.hold_reason if state is not None else None,
        "assignee_id": str(state.assignee_staff_id) if state is not None and state.assignee_staff_id else None,
        "customer_name": facts.customer_name, "phone": facts.phone,
        "what": _what(order), "quantity": order.card_quantity,
        "service": "full_service" if flags.get("full_service") else "diy",
        "currency": facts.currency, "amount": _num(facts.amount), "paid": _num(facts.total_paid),
        "balance": _num(facts.balance), "is_cod": facts.is_cod, "intl": bool(flags.get("intl")),
        "flags": {k: flags.get(k) for k in ("card_received", "design_approved", "cod_approved", "needs_design_approval")
                  if flags.get(k)},
        "awb": flags.get("awb") or order.tracking_number,
        "status": _v(order.status), "created_at": _iso(order.created_at),
    }


def _rich_select() -> Any:
    return (select(Order, Customer, OpsOrderState)
            .join(Customer, Customer.id == Order.customer_id, isouter=True)
            .join(OpsOrderState, OpsOrderState.order_id == Order.id, isouter=True))


async def items_for_ids(db: AsyncSession, order_ids: Sequence[UUID]) -> list[dict[str, Any]]:
    """Rich list items for these orders, in the given order."""
    if not order_ids:
        return []
    rows = (await db.execute(_rich_select().where(Order.id.in_(list(order_ids))))).all()
    by_id = {o.id: list_item(o, c, s) for o, c, s in rows}
    return [by_id[i] for i in order_ids if i in by_id]


async def live_items(db: AsyncSession, *, stage: Optional[str] = None, limit: int = 500) -> list[dict[str, Any]]:
    """Every hub-live order (optionally one stage), oldest in stage first."""
    q = _rich_select().where(OpsOrderState.live.is_(True))
    if stage:
        q = q.where(OpsOrderState.stage == stage)
    rows = (await db.execute(q.order_by(OpsOrderState.stage_since).limit(limit))).all()
    return [list_item(o, c, s) for o, c, s in rows]


async def my_items(db: AsyncSession, principal: Principal, *, limit: int = 50) -> list[dict[str, Any]]:
    if not principal.is_staff:
        return []
    tasks = await queries.my_tasks(db, principal.staff, limit=limit)
    return await items_for_ids(db, [t.order_id for t in tasks])


async def search_items(db: AsyncSession, q: str, *, live_only: bool = False, limit: int = 20) -> list[dict[str, Any]]:
    hits = await queries.find_orders(db, q, live_only=live_only, limit=limit)
    return await items_for_ids(db, [h.order_id for h in hits])


async def summary(db: AsyncSession, principal: Principal, *, now: Optional[datetime] = None,
                  overrides: Optional[Mapping[str, Iterable[str]]] = None) -> dict[str, Any]:
    now = now or utcnow()
    counts = await queries.counts_by_stage(db)
    stuck = await db.scalar(select(func.count()).select_from(OpsOrderState).where(
        OpsOrderState.live.is_(True), OpsOrderState.stage.notin_(list(stages.TERMINAL)),
        OpsOrderState.stage_since < now - timedelta(days=3))) or 0
    out: dict[str, Any] = {"counts": counts, "total_live": sum(counts.values()), "stuck": int(stuck),
                           "my_tasks": await my_items(db, principal), "triage_count": None}
    if principal.can("setup", overrides):
        out["triage_count"] = await triage_count(db, now=now)
    return out


# ---------------------------------------------------------------- order detail
def _event_title(e: queries.TimelineEntry) -> str:
    st = STAGE_TITLES
    if e.kind == "transition":
        if e.transition == "adopt":
            return f"Added to the board at {st.get(e.to_stage or '', e.to_stage or '?')}"
        t = stages.get(e.transition or "")
        verb = (t.toast or t.label) if t else (e.transition or "Moved")
        if e.from_stage != e.to_stage and e.to_stage:
            return f"{verb} · now {st.get(e.to_stage, e.to_stage)}"
        return verb
    if e.kind == "undo":
        t = stages.get(e.transition or "")
        return f"Undid {(t.toast or t.label).lower() if t else 'last step'}"
    if e.kind == "status_change":
        chg = (e.payload or {}).get("order_status") or {}
        return f"Dashboard status {chg.get('from', '?')} to {chg.get('to', '?')}".replace("_", " ")
    if e.kind == "denied":
        t = stages.get(e.transition or "")
        return f"Tried {(t.label if t else e.transition) or 'an action'} (not allowed)"
    return {"note": "Note", "photo": "Photo added", "file": "File added", "payment": "Payment",
            "shipment": "Shipment update", "message_link": "Linked a message", "assignment": "Assigned",
            "hold": "Put on hold", "card_details_viewed": "Viewed card details"}.get(e.kind, e.kind.replace("_", " "))


def _timeline_view(entries: Sequence[tuple[queries.TimelineEntry, Optional[int], Optional[UUID]]], principal: Principal,
                   state: Optional[OpsOrderState], now: datetime,
                   overrides: Optional[Mapping[str, Iterable[str]]]) -> tuple[list[dict[str, Any]], Optional[dict[str, Any]]]:
    """Timeline rows for the sheet, plus the newest event this viewer may still undo (the Undo snackbar)."""
    undone = {int((e.payload or {}).get("undoes")) for e, _, _ in entries
              if e.kind == "undo" and str((e.payload or {}).get("undoes", "")).isdigit()}
    undo_any = principal.can("undo_any", overrides)
    my_id = principal.staff.id
    out: list[dict[str, Any]] = []
    undo: Optional[dict[str, Any]] = None
    for e, version, actor_id in entries:
        until_s = (e.payload or {}).get("undo_until") if e.kind == "transition" else None
        until = datetime.fromisoformat(until_s) if until_s else None
        can_undo = bool(until and now < until and e.id not in undone and state is not None
                        and version == state.version
                        and principal.is_staff and (undo_any or (my_id is not None and actor_id == my_id)))
        actor = e.actor_name or {"mira": "Mira", "system": "System", "webhook": "Automatic",
                                 "agent": "Dashboard"}.get(e.actor_kind, e.actor_kind)
        item = {"id": e.id, "kind": e.kind, "transition": e.transition, "from_stage": e.from_stage,
                "to_stage": e.to_stage, "actor": actor, "actor_kind": e.actor_kind, "source": e.source,
                "note": e.note, "title": _event_title(e), "created_at": _iso(e.created_at),
                "undo_until": until_s if can_undo else None,
                "file_id": (e.payload or {}).get("file_id") if e.kind in ("photo", "file") else None}
        out.append(item)
        if can_undo:
            undo = {"event_id": e.id, "until": until_s, "title": item["title"]}
    return out, undo


async def _timeline(db: AsyncSession, order_id: UUID,
                    limit: int = 100) -> list[tuple[queries.TimelineEntry, Optional[int], Optional[UUID]]]:
    """queries.timeline plus each event's state version and actor id (undo: same person, version still current)."""
    entries = await queries.timeline(db, order_id, limit=limit)
    if not entries:
        return []
    extra = {i: (v, a) for i, v, a in (await db.execute(
        select(OpsOrderEvent.id, OpsOrderEvent.version, OpsOrderEvent.actor_staff_id)
        .where(OpsOrderEvent.id.in_([e.id for e in entries])))).all()}
    return [(e, *extra.get(e.id, (None, None))) for e in entries]


def file_view(f: OpsFile, *, now: Optional[float] = None) -> dict[str, Any]:
    return {"id": str(f.id), "kind": f.kind, "mime": f.mime, "bytes": f.bytes, "created_at": _iso(f.created_at),
            "url": signed_file_url(f.id, now=now), "thumb_url": signed_file_url(f.id, thumb=True, now=now),
            "stored": bool(f.storage_path)}


async def order_detail(db: AsyncSession, order: Order, principal: Principal, *,
                       overrides: Optional[Mapping[str, Iterable[str]]] = None,
                       now: Optional[datetime] = None) -> dict[str, Any]:
    """Everything the order sheet shows, for this viewer (buttons are filtered by their roles)."""
    now = now or utcnow()
    customer = await db.get(Customer, order.customer_id) if order.customer_id else None
    state = await queries.get_state(db, order.id)
    facts = queries.order_facts(order, customer)
    item = list_item(order, customer, state)
    flags = stages.effective_flags(dict(state.flags or {}) if state is not None else {}, facts)
    live = bool(state is not None and state.live)
    snap = StageState.of(state) if state is not None else None
    transitions = transitions_for(principal, snap, facts, overrides) if (live and snap is not None) else []
    entries = await _timeline(db, order.id)
    timeline, undo = _timeline_view(entries, principal, state, now, overrides)
    files = (await db.scalars(select(OpsFile).where(OpsFile.order_id == order.id)
                              .order_by(OpsFile.created_at.desc()).limit(60))).all()
    phone = facts.phone
    digits = re.sub(r"\D", "", phone or "")
    item.update({
        "order_id": str(order.id),
        "inferred_stage": None if live else stages.infer_stage(facts, flags),
        "held_from_stage": state.held_from_stage if state is not None else None,
        "promised_date": _iso(state.promised_date) if state is not None else None,
        "flags_all": {k: v for k, v in flags.items() if v not in (None, False, "")},
        "make": {"what": _what(order), "card_type": _v(order.card_type), "design": order.card_design,
                 "description": order.design_description, "notes": order.customization_notes,
                 "name_on_card": order.name_on_card, "quantity": order.card_quantity,
                 "service": item["service"], "details_in": facts.card_details_submitted,
                 "card_received": bool(flags.get("card_received")), "design_approved": bool(flags.get("design_approved"))},
        "money": {"currency": facts.currency, "amount": _num(facts.amount), "advance_paid": _num(facts.advance_paid),
                  "balance_paid": _num(facts.balance_paid), "paid": _num(facts.total_paid),
                  "balance": _num(facts.balance), "is_cod": facts.is_cod, "payment_status": facts.payment_status,
                  "cod_amount": flags.get("cod_amount")},
        "customer": {"name": facts.customer_name, "phone": phone,
                     "tel": f"tel:+{digits}" if digits else None,
                     "whatsapp": f"https://wa.me/{digits}" if len(digits) >= 10 else None,
                     "address": order.shipping_address, "city": order.shipping_city, "state": order.shipping_state,
                     "pincode": order.shipping_pincode, "country": order.shipping_country},
        "shipping": {"awb": flags.get("awb") or order.tracking_number,
                     "courier": flags.get("awb_courier") or order.courier if (flags.get("awb") or order.tracking_number) else None,
                     "tracking_number": order.tracking_number},
        "transitions": transitions,
        "timeline": timeline, "undo": undo,
        "files": [file_view(f) for f in files],
        "can": {"note": principal.can("note", overrides), "photo": principal.can("photo", overrides) and live,
                "card_details": principal.can("card_details", overrides) and facts.card_details_submitted,
                "adopt": principal.can("setup", overrides) and not live},
    })
    return item


def card_details_payload(order: Order) -> dict[str, Any]:
    """Decrypted card-engraving details; same fields and crypto as GET /admin/orders/{id}/card-details."""
    from app.core.crypto import decrypt_field
    return {"name_on_card": order.name_on_card, "card_number": decrypt_field(order.card_number_enc),
            "expiry": decrypt_field(order.card_expiry_enc), "cvv": decrypt_field(order.card_cvv_enc),
            "front_code": decrypt_field(order.card_front_code_enc), "member_since": order.card_member_since,
            "note": order.card_engraving_note, "submitted_at": _iso(order.card_details_submitted_at)}


# ---------------------------------------------------------------- triage (cutover)
TRIAGE_LOOKBACK = timedelta(days=60)
_CLOSED = [OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.DELIVERED]


async def _triage_since(db: AsyncSession, now: datetime) -> datetime:
    hub = await ops_config.hub(db)
    if hub.cutover_date:
        try:
            d = datetime.fromisoformat(str(hub.cutover_date))
            d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            return min(d, now) - TRIAGE_LOOKBACK
        except ValueError:
            pass
    return now - TRIAGE_LOOKBACK


async def _dismissed(db: AsyncSession) -> set[str]:
    cfg = await ops_config.get(db, CONFIG_KEY, fresh=True)
    return {k.upper() for k in (cfg.get("triage_dismissed") or {})}


def _triage_query(since: datetime, now: datetime) -> Any:
    return (_rich_select().where(
        or_(OpsOrderState.order_id.is_(None), OpsOrderState.live.is_(False)),
        Order.status.notin_(_CLOSED),
        Order.created_at >= since,
        or_(Order.status != OrderStatus.PENDING, Order.advance_paid > 0, Order.awaiting_payment_verification.is_(True)),
        or_(Order.status != OrderStatus.SHIPPED, Order.shipped_at >= now - timedelta(days=21)),
    ))


def _triage_reason(facts: OrderFacts) -> str:
    bits = [f"status {facts.status.replace('_', ' ')}"]
    if facts.total_paid > 0:
        bits.append("paid in full" if facts.balance <= 0 else "advance in")
    elif facts.is_cod:
        bits.append("COD")
    else:
        bits.append("no payment yet")
    bits.append("details in" if facts.card_details_submitted else "details missing")
    if facts.tracking_number:
        bits.append("has tracking")
    return ", ".join(bits)


async def triage_candidates(db: AsyncSession, *, now: Optional[datetime] = None,
                            limit: int = 200) -> list[dict[str, Any]]:
    """Orders that look live but are not on the hub yet, newest first, each with the inferred stage."""
    now = now or utcnow()
    since = await _triage_since(db, now)
    skip = await _dismissed(db)
    rows = (await db.execute(_triage_query(since, now).order_by(Order.created_at.desc()).limit(limit + len(skip)))).all()
    out = []
    for o, c, s in rows:
        if (o.order_number or "").upper() in skip:
            continue
        facts = queries.order_facts(o, c)
        item = list_item(o, c, s)
        item["inferred_stage"] = stages.infer_stage(facts, dict(s.flags or {}) if s is not None else None)
        item["reason"] = _triage_reason(facts)
        out.append(item)
        if len(out) >= limit:
            break
    return out


async def triage_count(db: AsyncSession, *, now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    since = await _triage_since(db, now)
    skip = await _dismissed(db)
    rows = (await db.execute(_triage_query(since, now).with_only_columns(Order.order_number))).scalars().all()
    return sum(1 for n in rows if (n or "").upper() not in skip)


async def dismiss_triage(db: AsyncSession, order_numbers: Sequence[str], *, by: str,
                         now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    clean = [n.strip().upper() for n in order_numbers if n and n.strip()][:500]
    if clean:
        await ops_config.patch(db, CONFIG_KEY, {"triage_dismissed": {n: now.isoformat() for n in clean}},
                               updated_by=by[:64])
    return len(clean)


# ---------------------------------------------------------------- scan / resolve
_CODE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2,3})[-\s]?(\d{4})[-\s]?(\d{1,4})(?![0-9])")


def extract_order_code(text: str) -> Optional[str]:
    """Order code from a scanned job-slip QR, a board/t.me link (startapp=o_CC-…) or typed text."""
    t = (text or "").strip()
    m = re.search(r"startapp=o_([A-Za-z0-9-]+)", t) or re.search(r"/o/([A-Za-z0-9-]+)", t)
    if m:
        t = m.group(1)
    m = _CODE_RE.search(t)
    if not m:
        return None
    return f"{m.group(1).upper()}-{m.group(2)}-{m.group(3).zfill(4)}"


async def resolve_scan(db: AsyncSession, text: str) -> dict[str, Any]:
    """{order_number} when the scan points at exactly one order, else {matches: [...]} (maybe empty)."""
    raw = (text or "").strip()[:300]
    code = extract_order_code(raw)
    if code:
        order = await queries.order_by_number(db, code)
        if order is not None:
            return {"order_number": order.order_number, "via": "code"}
    awb = re.sub(r"\s", "", raw)
    if re.fullmatch(r"[A-Za-z0-9]{8,24}", awb):
        ids = (await db.execute(select(Order.id).join(OpsOrderState, OpsOrderState.order_id == Order.id, isouter=True)
                                .where(or_(func.upper(Order.tracking_number) == awb.upper(),
                                           func.upper(OpsOrderState.flags["awb"].astext) == awb.upper()))
                                .limit(5))).scalars().all()
        if len(ids) == 1:
            number = await db.scalar(select(Order.order_number).where(Order.id == ids[0]))
            return {"order_number": number, "via": "awb"}
        if ids:
            return {"matches": await items_for_ids(db, list(ids))}
    items = await search_items(db, raw, limit=8)
    if len(items) == 1:
        return {"order_number": items[0]["order_number"], "via": "search"}
    return {"matches": items}


# ---------------------------------------------------------------- photos and files
def sniff_image(data: bytes) -> Optional[str]:
    """MIME from magic bytes (jpeg, png, webp, heic/heif) or None."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heif"):
        return "image/heic" if data[8:12] in (b"heic", b"heix", b"hevc", b"hevx") else "image/heif"
    return None


class PhotoRejected(ValueError):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def check_photo(data: bytes, declared_mime: Optional[str]) -> str:
    """Validate size and type (by magic bytes, not the client's claim). Returns the real MIME."""
    if not data:
        raise PhotoRejected("empty", "The photo is empty. Take it again")
    if len(data) > MAX_PHOTO_BYTES:
        raise PhotoRejected("too_large", f"Photo is larger than {MAX_PHOTO_BYTES // (1024 * 1024)} MB", 413)
    mime = sniff_image(data)
    if mime is None or mime not in PHOTO_TYPES:
        raise PhotoRejected("bad_type", "Only JPEG, PNG, WebP or HEIC photos", 415)
    return mime


def thumb_path(storage_path: str) -> Path:
    p = Path(storage_path)
    return p.with_name(p.stem + ".thumb.jpg")


def _write_thumbnail(storage_path: str, data: bytes) -> None:
    """Small JPEG next to the original (also drops EXIF, incl. GPS). Best effort: HEIC etc. fall back to the
    original."""
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((THUMB_PX, THUMB_PX))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=78, optimize=True)
        thumb_path(storage_path).write_bytes(buf.getvalue())
    except Exception as e:  # noqa: BLE001 - a thumbnail must never fail an upload
        logger.info("ops board thumbnail skipped", error=type(e).__name__)


async def store_photo(db: AsyncSession, order: Order, staff: OpsStaff, data: bytes, *, mime: str,
                      kind: str = "proof_photo") -> tuple[OpsFile, bool]:
    """Store via the existing attachment helper (FileService → uploads/order_attachments, an order_attachments row,
    so admins see it on the order too) and add an ops_files row (flushed, not committed).

    Dedupe on (sha256, order_id): the same photo twice returns the existing row and created=False.
    NOTE: FileService.upload_file commits its own attachment row.
    """
    sha = hashlib.sha256(data).hexdigest()
    existing = await db.scalar(select(OpsFile).where(OpsFile.sha256 == sha, OpsFile.order_id == order.id))
    if existing is not None:
        return existing, False
    from starlette.datastructures import Headers, UploadFile
    from app.services.file_service import FileService
    order_id, staff_id = order.id, staff.id
    name = f"ops-{kind}-{(order.order_number or 'order').lower()}{PHOTO_TYPES[mime]}"
    upload = UploadFile(file=io.BytesIO(data), filename=name, headers=Headers({"content-type": mime}))
    att = await FileService(db).upload_file(upload, order_id=order_id,
                                            description=f"Ops board {kind.replace('_', ' ')}")
    _write_thumbnail(att.file_path, data)
    row = OpsFile(order_id=order_id, kind=kind, storage_path=att.file_path, sha256=sha, mime=mime, bytes=len(data),
                  uploaded_by_staff_id=staff_id, created_at=utcnow())
    db.add(row)
    await db.flush()
    return row, True


def _file_key() -> bytes:
    from app.core.config import settings
    return hmac.new(settings.secret_key.encode(), b"carboncraft-ops-board-files-v1", hashlib.sha256).digest()


def file_signature(file_id: UUID | str, exp: int, thumb: bool) -> str:
    msg = f"{file_id}:{exp}:{'t' if thumb else 'o'}".encode()
    return base64.urlsafe_b64encode(hmac.new(_file_key(), msg, hashlib.sha256).digest()[:18]).decode().rstrip("=")


def signed_file_url(file_id: UUID | str, *, thumb: bool = False, now: Optional[float] = None) -> str:
    """Relative URL under /api/v1/ops valid for 1–2 h. The expiry is rounded to the hour so the URL stays stable
    across refetches (browser cache, no image flicker)."""
    t = int(time.time() if now is None else now)
    exp = (t // FILE_URL_TTL_S + 2) * FILE_URL_TTL_S
    q = f"exp={exp}&sig={file_signature(file_id, exp, thumb)}" + ("&size=thumb" if thumb else "")
    return f"/files/{file_id}?{q}"


def verify_file_signature(file_id: UUID | str, exp: int, sig: str, thumb: bool, *, now: Optional[float] = None) -> bool:
    t = time.time() if now is None else now
    if exp < t or exp > t + 3 * FILE_URL_TTL_S:
        return False
    return hmac.compare_digest(file_signature(file_id, exp, thumb), sig or "")


def file_roots() -> list[Path]:
    roots = [Path("uploads").resolve()]
    try:
        from app.services.message_media import CACHE_ROOT
        roots.append(Path(CACHE_ROOT).resolve())
    except Exception:  # noqa: BLE001
        pass
    return roots


def local_file(f: OpsFile, *, thumb: bool = False) -> Optional[Path]:
    """The stored file on disk (inside an allowed root), or None."""
    if not f.storage_path:
        return None
    p = Path(f.storage_path)
    if thumb:
        t = thumb_path(f.storage_path)
        p = t if t.is_file() else p
    try:
        rp = p.resolve()
    except OSError:
        return None
    if not any(rp == r or r in rp.parents for r in file_roots()):
        return None
    return rp if rp.is_file() else None


# ---------------------------------------------------------------- /board command (Telegram)
async def _board_command(ctx: Any) -> None:
    staff = ctx.staff
    if staff is None or not getattr(staff, "active", False):
        await ctx.reply("I don't know you yet. Ask the founder to add you to the team, then try /board again.",
                        ephemeral=True)
        return
    if ctx.is_private:
        await ctx.reply("📋 <b>Order board</b>\nEvery live order by stage. Tap to open.",
                        buttons=[[{"text": "📋 Open board", "web_app": {"url": board_url()}}]], ephemeral=True)
        return
    link = await create_login_link(ctx.db, staff)
    rows: list[list[dict[str, Any]]] = [[{"text": "🌐 Open in browser", "url": link}]]
    direct = await open_link(ctx.db)
    if direct.startswith("https://t.me/"):
        rows.insert(0, [{"text": "📋 Open board", "url": direct}])
    await ctx.reply("📋 <b>Order board</b>\nThe browser link is yours alone: it works once, for 10 minutes.",
                    buttons=rows, ephemeral=True)


def register() -> None:
    """Plugin hook (idempotent): the /board command."""
    from app.services.ops.telegram import registry
    registry.on_command("board", scopes=("private", "group"), ephemeral=True,
                        description="Open the order board")(_board_command)


__all__ = (
    "board_url", "open_link", "start_param", "create_login_link", "consume_login_link", "validate_init_data",
    "init_data_hash", "InitDataError", "WebAppInit", "issue_token", "decode_token", "Principal", "ViewerStaff",
    "describe_principal", "stage_meta", "transitions_for", "list_item", "live_items", "my_items", "search_items",
    "summary", "order_detail", "card_details_payload", "triage_candidates", "triage_count", "dismiss_triage",
    "resolve_scan", "extract_order_code", "check_photo", "store_photo", "signed_file_url", "verify_file_signature",
    "local_file", "register",
)
