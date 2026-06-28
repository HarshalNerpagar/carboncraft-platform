"""
Agent Presence Service

Persists real WebSocket presence so availability KPIs (online now, online-time,
active hours) reflect reality rather than the stale login/logout `is_online` flag.

Two durable signals:
  * agents.last_seen_at        -> "online now" = heartbeat within a few minutes
  * agent_presence_sessions    -> spans of connectivity for online-time / occupancy

A session is OPENED/EXTENDED on connect + heartbeat and CLOSED by the stale-session
reaper (scheduler) once heartbeats stop for `STALE_AFTER_MINUTES`. Brief WS reconnects
(every 60–90s) keep the same session alive instead of fragmenting it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

import structlog
from sqlalchemy import select, update

from app.core.database import async_session_maker
from app.models import Agent
from app.models.agent_performance import AgentPresenceSession

logger = structlog.get_logger(__name__)

# Reuse-an-open-session window: a new heartbeat within this of the last one
# extends the current session instead of starting a new one.
SESSION_REUSE_MINUTES = 5
# The reaper closes open sessions whose last heartbeat is older than this.
STALE_AFTER_MINUTES = 5


class PresenceService:
    async def touch(self, agent_id: UUID) -> None:
        """Mark an agent seen now: bump last_seen_at and open/extend their session."""
        try:
            now = datetime.now(timezone.utc)
            async with async_session_maker() as db:
                await db.execute(update(Agent).where(Agent.id == agent_id).values(last_seen_at=now))
                sess = (
                    await db.execute(
                        select(AgentPresenceSession)
                        .where(
                            AgentPresenceSession.agent_id == agent_id,
                            AgentPresenceSession.ended_at.is_(None),
                        )
                        .order_by(AgentPresenceSession.last_heartbeat_at.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()

                if sess is not None:
                    last = sess.last_heartbeat_at
                    if last is not None and last.tzinfo is None:
                        last = last.replace(tzinfo=timezone.utc)
                    if last is not None and (now - last) <= timedelta(minutes=SESSION_REUSE_MINUTES):
                        sess.last_heartbeat_at = now
                    else:
                        # Old open session left dangling — close it and start fresh.
                        sess.ended_at = sess.last_heartbeat_at
                        db.add(AgentPresenceSession(agent_id=agent_id, started_at=now, last_heartbeat_at=now))
                else:
                    db.add(AgentPresenceSession(agent_id=agent_id, started_at=now, last_heartbeat_at=now))

                await db.commit()
        except Exception as e:  # presence is best-effort; never break the socket
            logger.warning("presence touch failed", agent_id=str(agent_id), error=str(e))

    async def close_stale_sessions(self) -> int:
        """Close sessions whose heartbeat went silent (crash / closed tab). Returns count."""
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(minutes=STALE_AFTER_MINUTES)
        async with async_session_maker() as db:
            result = await db.execute(
                update(AgentPresenceSession)
                .where(
                    AgentPresenceSession.ended_at.is_(None),
                    AgentPresenceSession.last_heartbeat_at < cutoff,
                )
                .values(ended_at=AgentPresenceSession.last_heartbeat_at)
            )
            await db.commit()
            return result.rowcount or 0


presence_service = PresenceService()
