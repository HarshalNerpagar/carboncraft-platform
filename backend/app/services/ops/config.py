"""ops_config: hub / roles / brain settings with code defaults, cached 30 s per process.

Everything new ships dark: hub.enabled and brain.enabled default to False and every hub.flags entry defaults to False.
A missing row means "all defaults". Values are merged one level deep over the defaults (nested dicts merged too),
so adding a key in code never needs a data migration.
"""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsConfig

CACHE_TTL_S = 30.0
TOPIC_KEYS = ("today", "payments", "design", "production", "dispatch", "pickups", "refunds", "escalations", "team")

DEFAULTS: dict[str, dict[str, Any]] = {
    "hub": {
        "enabled": False,               # master switch: worker ticks, webhook handling, outbox drain are no-ops when off
        "chat_id": None,                # the ops supergroup (forum) id, set by /setup
        "topics": {k: None for k in TOPIC_KEYS},  # message_thread_id per topic, set by /setup
        "quiet_hours": {"start": "21:30", "end": "09:30"},  # IST; group sends silent, except escalations
        "digest_times": {"morning": "09:45", "evening": "21:00"},  # IST
        "timezone": "Asia/Kolkata",
        "cutover_date": None,           # ISO date; orders paid on/after it are adopted automatically
        "undo_window_s": 60,
        "bot_username": "mira_carboncraft_bot",
        "flags": {                      # behaviour switches, all dark
            "intake": False,            # auto-adopt new paid orders into the hub
            "dashboard_sync": True,     # dashboard PATCH /status moves hub-live orders' stage (audit is always on)
            "customer_tracking_message": False,
            "balance_receipt": False,
            "balance_chase": False,
            "auto_book_shipment": False,
            "sales_mira_context": False,
            "reactions": False,
            "ephemeral": True,
        },
    },
    "roles": {
        "permissions": {},              # {permission: [roles...]} replaces the default role set for that permission
    },
    "brain": {
        "enabled": False,
        "parser_enabled": True,
        "intent_model": "claude-haiku-5-5",
        "answer_model": "claude-sonnet-5-5",
        "daily_cost_cap_usd": 5.0,
    },
}

_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _merge(base: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(base))
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, Mapping) and isinstance(out.get(k), Mapping) else copy.deepcopy(v)
    return out


def invalidate(key: Optional[str] = None) -> None:
    """Drop the cache (all keys, or one). Tests call this in fixtures."""
    if key is None:
        _cache.clear()
    else:
        _cache.pop(key, None)


async def get(db: AsyncSession, key: str, *, fresh: bool = False) -> dict[str, Any]:
    """Merged value for `key` (defaults ⊕ stored). Cached for CACHE_TTL_S unless fresh=True."""
    hit = _cache.get(key)
    if hit and not fresh and time.monotonic() - hit[0] < CACHE_TTL_S:
        return copy.deepcopy(hit[1])
    stored = await db.scalar(select(OpsConfig.value).where(OpsConfig.key == key))
    value = _merge(DEFAULTS.get(key, {}), stored or {})
    _cache[key] = (time.monotonic(), value)
    return copy.deepcopy(value)


async def set(db: AsyncSession, key: str, value: Mapping[str, Any], *, updated_by: Optional[str] = None,
              commit: bool = True) -> dict[str, Any]:
    """Replace the stored overrides for `key` (not merged with what was stored). Returns the merged value."""
    stmt = pg_insert(OpsConfig).values(key=key, value=dict(value), updated_by=updated_by,
                                       updated_at=datetime.now(timezone.utc))
    stmt = stmt.on_conflict_do_update(index_elements=[OpsConfig.key], set_={
        "value": stmt.excluded.value, "updated_by": stmt.excluded.updated_by, "updated_at": stmt.excluded.updated_at})
    await db.execute(stmt)
    if commit:
        await db.commit()
    invalidate(key)
    return _merge(DEFAULTS.get(key, {}), value)


async def patch(db: AsyncSession, key: str, partial: Mapping[str, Any], *, updated_by: Optional[str] = None,
                commit: bool = True) -> dict[str, Any]:
    """Deep-merge `partial` into the stored overrides for `key` (e.g. patch(db, 'hub', {'topics': {'today': 12}}))."""
    stored = await db.scalar(select(OpsConfig.value).where(OpsConfig.key == key).with_for_update()) or {}
    return await set(db, key, _merge(stored, partial), updated_by=updated_by, commit=commit)


# ---------------------------------------------------------------- typed accessors
@dataclass(frozen=True)
class HubConfig:
    enabled: bool
    chat_id: Optional[int]
    topics: dict[str, Optional[int]]
    quiet_hours: dict[str, str]
    digest_times: dict[str, str]
    timezone: str
    cutover_date: Optional[str]
    undo_window_s: int
    bot_username: str
    flags: dict[str, bool] = field(default_factory=dict)

    def topic(self, key: str) -> Optional[int]:
        return self.topics.get(key)

    def flag(self, name: str) -> bool:
        return bool(self.flags.get(name, False))


@dataclass(frozen=True)
class BrainConfig:
    enabled: bool
    parser_enabled: bool
    intent_model: str
    answer_model: str
    daily_cost_cap_usd: float


async def hub(db: AsyncSession) -> HubConfig:
    v = await get(db, "hub")
    return HubConfig(enabled=bool(v["enabled"]), chat_id=v.get("chat_id"), topics=dict(v.get("topics") or {}),
                     quiet_hours=dict(v["quiet_hours"]), digest_times=dict(v["digest_times"]), timezone=v["timezone"],
                     cutover_date=v.get("cutover_date"), undo_window_s=int(v["undo_window_s"]),
                     bot_username=v["bot_username"], flags={k: bool(x) for k, x in (v.get("flags") or {}).items()})


async def brain(db: AsyncSession) -> BrainConfig:
    v = await get(db, "brain")
    return BrainConfig(enabled=bool(v["enabled"]), parser_enabled=bool(v["parser_enabled"]),
                       intent_model=str(v["intent_model"]), answer_model=str(v["answer_model"]),
                       daily_cost_cap_usd=float(v["daily_cost_cap_usd"]))


async def role_overrides(db: AsyncSession) -> dict[str, frozenset[str]]:
    """{permission: roles} overrides for staff.can(..., overrides=...)."""
    v = await get(db, "roles")
    return {k: frozenset(r) for k, r in (v.get("permissions") or {}).items()}


async def is_enabled(db: AsyncSession) -> bool:
    """The master switch. Every worker tick / webhook handler checks this first."""
    return (await hub(db)).enabled


async def flag(db: AsyncSession, name: str) -> bool:
    """hub.flags[name] AND hub.enabled."""
    h = await hub(db)
    return h.enabled and h.flag(name)
