"""Team identity and permissions.

One row in ops_staff unifies the three identity systems: the Telegram user id, the owed-task owner string
(`key`, = customer_pilot_tasks.owner: sayali, hitesh, piyush, father, founder) and the dashboard agent (`agent_id`).

Permissions: `can(staff, permission)`; a permission is either a transition name from stages.TRANSITIONS or one of
the PERMISSIONS keys below. founder = everything. EVERYONE ("*") = any active staff with a non-viewer role.
ops_config.roles.permissions may replace the role set of any permission (founder stays allowed).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Optional, Protocol, Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.ops import OpsStaff
from app.services.ops import stages
from app.services.ops.stages import DISPATCH, EVERYONE, FOUNDER, PAYMENTS, PRODUCTION, ROLE_LABELS, SALES, VIEWER

# Non-transition permissions. Transition permissions come from stages.TRANSITIONS[*].allowed_roles.
PERMISSIONS: dict[str, frozenset[str]] = {
    # everyone active
    "note": frozenset({EVERYONE}),
    "photo": frozenset({EVERYONE}),
    "file": frozenset({EVERYONE}),
    "view": frozenset({EVERYONE, VIEWER}),
    # payments
    "payment_confirm": frozenset({PAYMENTS}),
    "payment_reject": frozenset({PAYMENTS}),
    "cod_approve": frozenset({PAYMENTS}),
    # dispatch
    "book_shipment": frozenset({DISPATCH}),
    "cod_amount": frozenset({DISPATCH}),
    "courier": frozenset({DISPATCH}),
    # sales
    "details_chase": frozenset({SALES}),
    # production
    "card_details": frozenset({PRODUCTION}),   # on-demand reveal of card details (founder ruling 23 Nov)
    # founder only (empty set = founder only)
    "refund": frozenset(),
    "discount": frozenset(),
    "playbook_approve": frozenset(),
    "staff_approve": frozenset(),
    "assign": frozenset(),
    "setup": frozenset(),
    "invite": frozenset(),
    "config": frozenset(),
    "undo_any": frozenset(),                 # undo someone else's tap
}

PERMISSION_VERBS = {"payment_confirm": "confirm payments", "payment_reject": "reject payments",
                    "cod_approve": "approve COD", "refund": "approve refunds", "discount": "approve discounts",
                    "playbook_approve": "approve playbook rules", "card_details": "see card details"}


class StaffLike(Protocol):
    roles: Sequence[str]
    active: bool


def default_roles(permission: str) -> Optional[frozenset[str]]:
    t = stages.get(permission)
    if t is not None:
        return t.allowed_roles
    return PERMISSIONS.get(permission)


def roles_for(permission: str, overrides: Optional[Mapping[str, Iterable[str]]] = None) -> Optional[frozenset[str]]:
    """Roles (besides founder) holding `permission`; None if the permission is unknown."""
    if overrides and permission in overrides:
        return frozenset(overrides[permission])
    return default_roles(permission)


def can(staff: Optional[StaffLike], permission: str, overrides: Optional[Mapping[str, Iterable[str]]] = None) -> bool:
    """True if this staff member may do `permission`. Unknown permissions and inactive staff are always False."""
    if staff is None or not getattr(staff, "active", False):
        return False
    held = set(staff.roles or ())
    allowed = roles_for(permission, overrides)
    if allowed is None or not held:
        return False
    if FOUNDER in held:
        return True
    if EVERYONE in allowed and held - {VIEWER}:
        return True
    return bool(held & allowed)


def denied_message(permission: str, overrides: Optional[Mapping[str, Iterable[str]]] = None) -> str:
    """Toast text, e.g. "Only Payments can confirm this"."""
    allowed = roles_for(permission, overrides) or frozenset()
    t = stages.get(permission)
    if t is not None and not (overrides and permission in overrides):
        return stages.denied_message(t)
    names = [ROLE_LABELS[r] for r in sorted(allowed) if r in ROLE_LABELS and r != EVERYONE] or ["Founder"]
    return "Only " + " or ".join(names) + " can " + PERMISSION_VERBS.get(permission, "do this")


def label(staff: Optional[OpsStaff]) -> str:
    return staff.display_name if staff is not None else "Mira"


# ---------------------------------------------------------------- lookups
async def get_by_telegram_id(db: AsyncSession, telegram_user_id: int, *, active_only: bool = True) -> Optional[OpsStaff]:
    q = select(OpsStaff).where(OpsStaff.telegram_user_id == telegram_user_id)
    if active_only:
        q = q.where(OpsStaff.active.is_(True))
    return await db.scalar(q)


async def get_by_key(db: AsyncSession, key: str) -> Optional[OpsStaff]:
    return await db.scalar(select(OpsStaff).where(OpsStaff.key == key.strip().lower()))


async def get_by_agent_id(db: AsyncSession, agent_id: UUID) -> Optional[OpsStaff]:
    return await db.scalar(select(OpsStaff).where(OpsStaff.agent_id == agent_id).order_by(OpsStaff.created_at).limit(1))


async def resolve(db: AsyncSession, *, telegram_user_id: Optional[int] = None, key: Optional[str] = None,
                  agent_id: Optional[UUID] = None) -> Optional[OpsStaff]:
    """First match by telegram id, then key, then agent id."""
    if telegram_user_id is not None:
        hit = await get_by_telegram_id(db, telegram_user_id)
        if hit:
            return hit
    if key:
        hit = await get_by_key(db, key)
        if hit:
            return hit
    if agent_id is not None:
        return await get_by_agent_id(db, agent_id)
    return None


async def list_active(db: AsyncSession) -> list[OpsStaff]:
    return list((await db.scalars(select(OpsStaff).where(OpsStaff.active.is_(True)).order_by(OpsStaff.key))).all())


async def unlinked(db: AsyncSession) -> list[OpsStaff]:
    """Active staff without a Telegram id (the "Which one are you?" onboarding list)."""
    return list((await db.scalars(select(OpsStaff).where(OpsStaff.active.is_(True), OpsStaff.telegram_user_id.is_(None))
                                  .order_by(OpsStaff.key))).all())


async def link_telegram(db: AsyncSession, staff: OpsStaff, telegram_user_id: int, username: Optional[str] = None, *,
                        commit: bool = True) -> OpsStaff:
    """Bind a Telegram account (after founder approval). Raises ValueError if that id belongs to someone else."""
    other = await db.scalar(select(OpsStaff).where(OpsStaff.telegram_user_id == telegram_user_id, OpsStaff.id != staff.id))
    if other is not None:
        raise ValueError(f"Telegram account already linked to {other.key}")
    staff.telegram_user_id = telegram_user_id
    staff.telegram_username = username
    staff.joined_at = staff.joined_at or datetime.now(timezone.utc)
    if commit:
        await db.commit()
        await db.refresh(staff)
    else:
        await db.flush()
    return staff


# ---------------------------------------------------------------- seed (idempotent, never auto-run)
@dataclass(frozen=True)
class SeedStaff:
    key: str
    display_name: str
    roles: tuple[str, ...]
    lang: str
    agent_name: Optional[str]  # dashboard agent to link by exact (case-insensitive) name, if one exists


SEED: tuple[SeedStaff, ...] = (
    SeedStaff("founder", "Founder", (FOUNDER,), "en", None),   # the shared "Admin" login is not linked on purpose
    SeedStaff("sayali", "Sayali", (SALES, DISPATCH), "mr", "Sayali"),
    SeedStaff("hitesh", "Hitesh", (SALES,), "hi", "Hitesh"),
    SeedStaff("piyush", "Piyush", (PRODUCTION,), "mr", None),
    SeedStaff("father", "Kaka", (PAYMENTS,), "mr", "Father"),  # founder to confirm: Kaka = Jitendra?
)


async def seed_staff(db: AsyncSession, *, commit: bool = True) -> list[OpsStaff]:
    """Insert the five seed staff if missing; link agent_id where a matching agent exists and none is set.

    Never overwrites roles, names, language or Telegram links of existing rows. Safe to run any number of times.
    """
    out = []
    for s in SEED:
        row = await get_by_key(db, s.key)
        if row is None:
            row = OpsStaff(key=s.key, display_name=s.display_name, roles=list(s.roles), lang=s.lang, active=True)
            db.add(row)
        if row.agent_id is None and s.agent_name:
            agent_id = await db.scalar(select(Agent.id).where(func.lower(Agent.name) == s.agent_name.lower()).limit(1))
            if agent_id and await get_by_agent_id(db, agent_id) is None:
                row.agent_id = agent_id
        out.append(row)
        await db.flush()
    if commit:
        await db.commit()
    return out


def describe(staff: OpsStaff) -> dict[str, Any]:
    """Plain dict for APIs/boards (no phone)."""
    return {"id": str(staff.id), "key": staff.key, "display_name": staff.display_name, "roles": list(staff.roles or []),
            "lang": staff.lang, "active": staff.active, "telegram_linked": staff.telegram_user_id is not None}
