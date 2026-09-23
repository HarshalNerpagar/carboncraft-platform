# Legacy monetary aggregates are INR-only; operational order counts include all currencies.
"""
Agent Performance Service (rebuilt)

Computes truthful, attributable KPIs for the multi-brand customer-support team.

Design principle: attribution rides on DURABLE EVENT SIGNALS, not mutable
conversation state.
  * Chat work        -> messages.agent_id (the human author; NULL = customer/AI/automation)
  * Conversions/cash -> orders.created_by_agent_id + the payments ledger

KPIs (conversion & advance-led for this sales-support team):
  Activity      : conversations handled, human messages, new chats engaged
  Responsiveness: avg first-response, avg reply latency, waiting backlog
  Outcomes      : orders, conversion rate, advance ₹ collected, revenue ₹
  Availability  : online now (presence heartbeat)
  Coaching      : target achievement + a transparent composite score/tier

Everything is sliceable by date range, brand, and channel (chat metrics; orders
carry brand but no channel, so they are brand-sliced only). Computed on-read with
grouped SQL (no N+1); the data volume is small (a handful of agents) so this is fast.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent
from app.models.agent_performance import AgentTarget

logger = structlog.get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")

# How recently an agent must have sent a heartbeat to count as "online now".
ONLINE_WINDOW_MINUTES = 5
# A customer is "waiting" if their last message is unanswered for longer than this...
BACKLOG_THRESHOLD_MINUTES = 15
# ...but only count it as actionable backlog if it arrived within this recent
# window (older unanswered chats are effectively abandoned, not live backlog).
BACKLOG_RECENT_HOURS = 48

# Composite score weights (transparent, target-relative; sum = 1.0).
SCORE_WEIGHTS = {
    "conversion": 0.40,      # paid orders vs daily conversion target
    "volume": 0.25,          # conversations handled vs daily target
    "responsiveness": 0.20,  # target first-response vs actual
    "advance": 0.15,         # advance ₹ vs (expected conversions * default advance)
}
DEFAULT_ADVANCE_VALUE = 1000.0  # ₹ advance per order, for the advance-target proxy

TIER_TOP = "top_performer"
TIER_OK = "on_track"
TIER_LOW = "needs_coaching"


def _fmt_seconds(seconds: Optional[float]) -> str:
    """Human-friendly duration: '45s', '2m 10s', '1h 5m', or '-' when unknown."""
    if seconds is None or seconds <= 0:
        return "-"
    s = int(round(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60}s"
    return f"{s // 3600}h {(s % 3600) // 60}m"


class PerformanceService:
    """Singleton service for agent/team performance KPIs."""

    # ------------------------------------------------------------------ #
    # Window + filter helpers
    # ------------------------------------------------------------------ #
    def _resolve_dates(
        self, start_date: Optional[date], end_date: Optional[date]
    ) -> Tuple[date, date]:
        """Default to the last 7 days (inclusive) when no range is given."""
        if end_date is None:
            end_date = datetime.now(IST).date()
        if start_date is None:
            start_date = end_date - timedelta(days=6)
        return start_date, end_date

    def _window(self, start_date: date, end_date: date) -> Tuple[datetime, datetime]:
        """IST day boundaries -> UTC datetimes for querying timestamptz columns."""
        start_dt = datetime.combine(start_date, time.min, tzinfo=IST).astimezone(timezone.utc)
        end_dt = datetime.combine(end_date, time.max, tzinfo=IST).astimezone(timezone.utc)
        return start_dt, end_dt

    def _conv_filter_sql(self, brand_id: Optional[UUID], channel: Optional[str]) -> str:
        """Extra predicates on the conversations alias `c` (brand/channel)."""
        frag = ""
        if brand_id is not None:
            frag += " AND c.brand_id = :brand_id"
        if channel:
            frag += " AND c.channel = :channel"
        return frag

    def _base_params(
        self,
        start_dt: datetime,
        end_dt: datetime,
        brand_id: Optional[UUID],
        channel: Optional[str],
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {"start": start_dt, "end": end_dt}
        if brand_id is not None:
            params["brand_id"] = str(brand_id)
        if channel:
            params["channel"] = channel
        return params

    # ------------------------------------------------------------------ #
    # Per-agent metric maps (each returns {agent_id_str: value})
    # ------------------------------------------------------------------ #
    async def _volume_map(self, db, params, conv_filter) -> Dict[str, Dict[str, int]]:
        """messages_sent + distinct conversations_handled per agent."""
        sql = text(
            f"""
            SELECT m.agent_id::text AS agent_id,
                   COUNT(*) AS messages_sent,
                   COUNT(DISTINCT m.conversation_id) AS conversations_handled
            FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            WHERE m.agent_id IS NOT NULL
              AND m.created_at BETWEEN :start AND :end
              {conv_filter}
            GROUP BY m.agent_id
            """
        )
        rows = (await db.execute(sql, params)).mappings().all()
        return {
            r["agent_id"]: {
                "messages_sent": r["messages_sent"],
                "conversations_handled": r["conversations_handled"],
            }
            for r in rows
        }

    async def _first_response_map(self, db, params, conv_filter) -> Dict[str, Dict[str, Any]]:
        """
        Per agent: count of conversations they were FIRST to engage in-window
        (new_chats_engaged) and their avg first-response time (first agent reply
        minus conversation start), attributed to that first-engaging agent.
        """
        sql = text(
            f"""
            WITH first_agent_msg AS (
                SELECT DISTINCT ON (m.conversation_id)
                       m.agent_id::text AS agent_id,
                       m.created_at AS first_resp_at,
                       c.started_at AS started_at
                FROM messages m
                JOIN conversations c ON c.id = m.conversation_id
                WHERE m.agent_id IS NOT NULL
                  {conv_filter}
                ORDER BY m.conversation_id, m.created_at ASC
            )
            SELECT agent_id,
                   COUNT(*) AS new_chats_engaged,
                   AVG(EXTRACT(EPOCH FROM (first_resp_at - started_at)))
                       FILTER (WHERE first_resp_at > started_at) AS avg_first_response
            FROM first_agent_msg
            WHERE first_resp_at BETWEEN :start AND :end
            GROUP BY agent_id
            """
        )
        rows = (await db.execute(sql, params)).mappings().all()
        return {
            r["agent_id"]: {
                "new_chats_engaged": r["new_chats_engaged"],
                "avg_first_response": float(r["avg_first_response"]) if r["avg_first_response"] is not None else None,
            }
            for r in rows
        }

    async def _reply_latency_map(self, db, params, conv_filter) -> Dict[str, float]:
        """
        Avg per-turn reply latency per agent = mean(agent_msg_time - the customer
        message immediately preceding it), within the window. Uses a window
        function over each conversation's message stream.
        """
        sql = text(
            f"""
            WITH ordered AS (
                SELECT m.agent_id::text AS agent_id,
                       m.created_at,
                       LAG(m.created_at) OVER (PARTITION BY m.conversation_id ORDER BY m.created_at) AS prev_at,
                       LAG(m.sender_type) OVER (PARTITION BY m.conversation_id ORDER BY m.created_at) AS prev_sender
                FROM messages m
                JOIN conversations c ON c.id = m.conversation_id
                WHERE m.created_at BETWEEN :start AND :end
                  {conv_filter}
            )
            SELECT agent_id,
                   AVG(EXTRACT(EPOCH FROM (created_at - prev_at))) AS avg_response
            FROM ordered
            WHERE agent_id IS NOT NULL
              AND prev_sender = 'customer'
              AND created_at > prev_at
            GROUP BY agent_id
            """
        )
        rows = (await db.execute(sql, params)).mappings().all()
        return {r["agent_id"]: float(r["avg_response"]) for r in rows if r["avg_response"] is not None}

    async def _orders_map(self, db, params, brand_only_filter) -> Dict[str, Dict[str, float]]:
        """orders_created, paid_orders, total order value per creating agent."""
        sql = text(
            f"""
            SELECT created_by_agent_id::text AS agent_id,
                   COUNT(*) AS orders_created,
                   COUNT(*) FILTER (WHERE payment_status IN ('advance_paid','fully_paid')) AS paid_orders,
                   COALESCE(SUM(amount) FILTER (WHERE coalesce(to_jsonb(orders)->>'currency','INR')='INR'), 0) AS total_order_value
            FROM orders
            WHERE created_by_agent_id IS NOT NULL
              AND created_at BETWEEN :start AND :end
              {brand_only_filter}
            GROUP BY created_by_agent_id
            """
        )
        rows = (await db.execute(sql, params)).mappings().all()
        return {
            r["agent_id"]: {
                "orders_created": r["orders_created"],
                "paid_orders": r["paid_orders"],
                "total_order_value": float(r["total_order_value"]),
            }
            for r in rows
        }

    async def _money_map(self, db, params, brand_only_filter_o) -> Dict[str, Dict[str, float]]:
        """advance ₹ + total paid ₹ received in-window, per creating agent."""
        sql = text(
            f"""
            SELECT o.created_by_agent_id::text AS agent_id,
                   COALESCE(SUM(p.amount) FILTER (WHERE p.currency='INR' AND p.payment_type = 'advance'), 0) AS advance_collected,
                   COALESCE(SUM(p.amount) FILTER (WHERE p.currency='INR'), 0) AS revenue_collected
            FROM payments p
            JOIN orders o ON o.id = p.order_id
            WHERE p.status = 'success'
              AND o.created_by_agent_id IS NOT NULL
              AND COALESCE(p.verified_at, p.created_at) BETWEEN :start AND :end
              {brand_only_filter_o}
            GROUP BY o.created_by_agent_id
            """
        )
        rows = (await db.execute(sql, params)).mappings().all()
        return {
            r["agent_id"]: {
                "advance_collected": float(r["advance_collected"]),
                "revenue_collected": float(r["revenue_collected"]),
            }
            for r in rows
        }

    # ------------------------------------------------------------------ #
    # Presence
    # ------------------------------------------------------------------ #
    def _is_online(self, agent: Agent) -> bool:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=ONLINE_WINDOW_MINUTES)
        if agent.last_seen_at is not None:
            ls = agent.last_seen_at
            if ls.tzinfo is None:
                ls = ls.replace(tzinfo=timezone.utc)
            return ls >= cutoff
        return bool(agent.is_online)  # fallback until heartbeat data exists

    # ------------------------------------------------------------------ #
    # Score
    # ------------------------------------------------------------------ #
    def _score(self, row: Dict[str, Any], targets: Dict[str, Any], num_days: int) -> Tuple[float, str]:
        conv_target = max(1, targets["daily_conversions_target"] * num_days)
        vol_target = max(1, targets["daily_conversations_target"] * num_days)
        resp_target = max(1, targets["target_first_response_seconds"])
        adv_target = max(1.0, targets["daily_conversions_target"] * num_days * DEFAULT_ADVANCE_VALUE)

        def cap(x: float) -> float:
            return max(0.0, min(100.0, x))

        conv = cap(row["paid_orders"] / conv_target * 100)
        vol = cap(row["conversations_handled"] / vol_target * 100)
        if row["avg_first_response_seconds"]:
            resp = cap(resp_target / row["avg_first_response_seconds"] * 100)
        else:
            resp = 60.0  # neutral when no response data yet
        adv = cap(row["advance_collected"] / adv_target * 100)

        score = (
            SCORE_WEIGHTS["conversion"] * conv
            + SCORE_WEIGHTS["volume"] * vol
            + SCORE_WEIGHTS["responsiveness"] * resp
            + SCORE_WEIGHTS["advance"] * adv
        )
        score = round(score, 1)
        tier = TIER_TOP if score >= 80 else (TIER_OK if score >= 50 else TIER_LOW)
        return score, tier

    # ------------------------------------------------------------------ #
    # Public: per-agent list
    # ------------------------------------------------------------------ #
    async def get_all_agents_performance(
        self,
        db: AsyncSession,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        sort_by: str = "advance_collected",
        order: str = "desc",
        brand_id: Optional[UUID] = None,
        channel: Optional[str] = None,
        agent_ids: Optional[List[UUID]] = None,
    ) -> List[Dict[str, Any]]:
        start_date, end_date = self._resolve_dates(start_date, end_date)
        start_dt, end_dt = self._window(start_date, end_date)
        num_days = (end_date - start_date).days + 1

        conv_filter = self._conv_filter_sql(brand_id, channel)
        params = self._base_params(start_dt, end_dt, brand_id, channel)
        # Orders/payments have brand but no channel -> brand-only filter.
        brand_only = " AND brand_id = :brand_id" if brand_id is not None else ""
        brand_only_o = " AND o.brand_id = :brand_id" if brand_id is not None else ""

        # Agents
        agent_q = select(Agent).where(Agent.is_active.is_(True))
        if agent_ids:
            agent_q = agent_q.where(Agent.id.in_(agent_ids))
        agents = (await db.execute(agent_q)).scalars().all()

        # Metric maps (grouped queries — no N+1)
        volume = await self._volume_map(db, params, conv_filter)
        first_resp = await self._first_response_map(db, params, conv_filter)
        latency = await self._reply_latency_map(db, params, conv_filter)
        orders = await self._orders_map(db, params, brand_only)
        money = await self._money_map(db, params, brand_only_o)
        targets = await self.get_agent_targets(db, agent_id=None)

        rows: List[Dict[str, Any]] = []
        for a in agents:
            aid = str(a.id)
            v = volume.get(aid, {})
            fr = first_resp.get(aid, {})
            o = orders.get(aid, {})
            mo = money.get(aid, {})
            orders_created = o.get("orders_created", 0)
            paid_orders = o.get("paid_orders", 0)
            row = {
                "agent": {
                    "id": aid,
                    "name": a.name,
                    "email": a.email,
                    "role": a.role.value,
                    "avatar_url": a.avatar_url,
                    "is_online": self._is_online(a),
                    "last_seen_at": a.last_seen_at.isoformat() if a.last_seen_at else None,
                },
                "conversations_handled": v.get("conversations_handled", 0),
                "messages_sent": v.get("messages_sent", 0),
                "new_chats_engaged": fr.get("new_chats_engaged", 0),
                "avg_first_response_seconds": fr.get("avg_first_response"),
                "avg_first_response_formatted": _fmt_seconds(fr.get("avg_first_response")),
                "avg_response_seconds": latency.get(aid),
                "avg_response_formatted": _fmt_seconds(latency.get(aid)),
                "orders_created": orders_created,
                "paid_orders": paid_orders,
                "conversion_rate": round(paid_orders / orders_created * 100, 1) if orders_created else 0.0,
                "advance_collected": mo.get("advance_collected", 0.0),
                "revenue_collected": mo.get("revenue_collected", 0.0),
                "total_order_value": o.get("total_order_value", 0.0),
                "avg_order_value": round(o.get("total_order_value", 0.0) / orders_created, 0) if orders_created else 0.0,
            }
            row["score"], row["tier"] = self._score(row, targets, num_days)
            row["target_achievement"] = {
                "conversations": round(row["conversations_handled"] / max(1, targets["daily_conversations_target"] * num_days) * 100, 0),
                "conversions": round(paid_orders / max(1, targets["daily_conversions_target"] * num_days) * 100, 0),
                "first_response": round(targets["target_first_response_seconds"] / row["avg_first_response_seconds"] * 100, 0) if row["avg_first_response_seconds"] else None,
            }
            rows.append(row)

        # Sort + rank
        sort_keys = {
            "advance_collected": lambda r: r["advance_collected"],
            "revenue": lambda r: r["revenue_collected"],
            "conversions": lambda r: r["paid_orders"],
            "conversion_rate": lambda r: r["conversion_rate"],
            "conversations": lambda r: r["conversations_handled"],
            "messages": lambda r: r["messages_sent"],
            "score": lambda r: r["score"],
            "response_time": lambda r: (r["avg_first_response_seconds"] if r["avg_first_response_seconds"] is not None else 10**9),
        }
        key = sort_keys.get(sort_by, sort_keys["advance_collected"])
        reverse = order == "desc"
        rows.sort(key=key, reverse=reverse)
        for i, r in enumerate(rows, start=1):
            r["rank"] = i
        return rows

    # ------------------------------------------------------------------ #
    # Public: team overview
    # ------------------------------------------------------------------ #
    async def get_team_overview(
        self,
        db: AsyncSession,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        brand_id: Optional[UUID] = None,
        channel: Optional[str] = None,
    ) -> Dict[str, Any]:
        start_date, end_date = self._resolve_dates(start_date, end_date)
        start_dt, end_dt = self._window(start_date, end_date)

        conv_filter = self._conv_filter_sql(brand_id, channel)
        params = self._base_params(start_dt, end_dt, brand_id, channel)
        brand_only_o = " AND o.brand_id = :brand_id" if brand_id is not None else ""
        brand_only = " AND brand_id = :brand_id" if brand_id is not None else ""

        # Team-level distinct conversation + message totals (not a sum of per-agent).
        team_chat = (await db.execute(text(
            f"""
            SELECT COUNT(*) AS messages_sent,
                   COUNT(DISTINCT m.conversation_id) AS conversations_handled
            FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            WHERE m.agent_id IS NOT NULL
              AND m.created_at BETWEEN :start AND :end
              {conv_filter}
            """
        ), params)).mappings().one()

        # Team avg first-response (over all first-engagements in window).
        team_fr = (await db.execute(text(
            f"""
            WITH first_agent_msg AS (
                SELECT DISTINCT ON (m.conversation_id)
                       m.created_at AS first_resp_at, c.started_at
                FROM messages m
                JOIN conversations c ON c.id = m.conversation_id
                WHERE m.agent_id IS NOT NULL {conv_filter}
                ORDER BY m.conversation_id, m.created_at ASC
            )
            SELECT COUNT(*) AS new_chats_engaged,
                   AVG(EXTRACT(EPOCH FROM (first_resp_at - started_at)))
                       FILTER (WHERE first_resp_at > started_at) AS avg_first_response
            FROM first_agent_msg
            WHERE first_resp_at BETWEEN :start AND :end
            """
        ), params)).mappings().one()

        # Team conversion + cash.
        team_orders = (await db.execute(text(
            f"""
            SELECT COUNT(*) AS orders_created,
                   COUNT(*) FILTER (WHERE payment_status IN ('advance_paid','fully_paid')) AS paid_orders
            FROM orders
            WHERE created_by_agent_id IS NOT NULL
              AND created_at BETWEEN :start AND :end
              {brand_only}
            """
        ), params)).mappings().one()
        team_money = (await db.execute(text(
            f"""
            SELECT COALESCE(SUM(p.amount) FILTER (WHERE p.currency='INR' AND p.payment_type='advance'),0) AS advance_collected,
                   COALESCE(SUM(p.amount) FILTER (WHERE p.currency='INR'),0) AS revenue_collected
            FROM payments p JOIN orders o ON o.id = p.order_id
            WHERE p.status='success' AND o.created_by_agent_id IS NOT NULL
              AND COALESCE(p.verified_at, p.created_at) BETWEEN :start AND :end
              {brand_only_o}
            """
        ), params)).mappings().one()

        orders_created = team_orders["orders_created"]
        paid_orders = team_orders["paid_orders"]

        # Agents / presence.
        agents = (await db.execute(select(Agent).where(Agent.is_active.is_(True)))).scalars().all()
        online = sum(1 for a in agents if self._is_online(a))

        backlog = await self.get_waiting_backlog(db, brand_id=brand_id, channel=channel)

        # Top performer (by advance collected) within the same window/filters.
        leaders = await self.get_all_agents_performance(
            db, start_date=start_date, end_date=end_date, sort_by="advance_collected",
            order="desc", brand_id=brand_id, channel=channel,
        )
        top = leaders[0] if leaders else None

        avg_fr = float(team_fr["avg_first_response"]) if team_fr["avg_first_response"] is not None else None
        return {
            "period": {"start_date": start_date.isoformat(), "end_date": end_date.isoformat()},
            "filters": {"brand_id": str(brand_id) if brand_id else None, "channel": channel},
            "active_agents": len(agents),
            "online_agents": online,
            "conversations_handled": team_chat["conversations_handled"],
            "messages_sent": team_chat["messages_sent"],
            "new_chats_engaged": team_fr["new_chats_engaged"],
            "avg_first_response_seconds": avg_fr,
            "avg_first_response_formatted": _fmt_seconds(avg_fr),
            "orders_created": orders_created,
            "paid_orders": paid_orders,
            "conversion_rate": round(paid_orders / orders_created * 100, 1) if orders_created else 0.0,
            "advance_collected": float(team_money["advance_collected"]),
            "revenue_collected": float(team_money["revenue_collected"]),
            "waiting_backlog": backlog,
            "top_performer": {
                "id": top["agent"]["id"],
                "name": top["agent"]["name"],
                "advance_collected": top["advance_collected"],
                "conversion_rate": top["conversion_rate"],
                "score": top["score"],
            } if top else None,
        }

    # ------------------------------------------------------------------ #
    # Public: single agent detail
    # ------------------------------------------------------------------ #
    async def get_agent_performance(
        self,
        db: AsyncSession,
        agent_id: UUID,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        brand_id: Optional[UUID] = None,
        channel: Optional[str] = None,
    ) -> Dict[str, Any]:
        rows = await self.get_all_agents_performance(
            db, start_date=start_date, end_date=end_date, brand_id=brand_id, channel=channel,
        )
        me = next((r for r in rows if r["agent"]["id"] == str(agent_id)), None)
        start_d, end_d = self._resolve_dates(start_date, end_date)
        funnel = await self._agent_funnel(db, agent_id, start_d, end_d, brand_id)
        brand_mix = await self._agent_brand_channel_mix(db, agent_id, start_d, end_d)
        targets = await self.get_agent_targets(db, agent_id=agent_id)

        result = dict(me) if me else {"agent": {"id": str(agent_id)}}
        result["rank"] = me["rank"] if me else None
        result["total_agents"] = len(rows)
        result["funnel"] = funnel
        result["brand_channel_mix"] = brand_mix
        result["targets"] = targets
        result["period"] = {"start_date": start_d.isoformat(), "end_date": end_d.isoformat()}
        return result

    async def _agent_funnel(self, db, agent_id, start_d, end_d, brand_id) -> Dict[str, int]:
        start_dt, end_dt = self._window(start_d, end_d)
        params = {"start": start_dt, "end": end_dt, "agent_id": str(agent_id)}
        brand_only = ""
        if brand_id is not None:
            brand_only = " AND brand_id = :brand_id"
            params["brand_id"] = str(brand_id)
        row = (await db.execute(text(
            f"""
            SELECT COUNT(*) AS orders_created,
                   COUNT(*) FILTER (WHERE advance_paid > 0 OR payment_status IN ('advance_paid','fully_paid')) AS advance_paid,
                   COUNT(*) FILTER (WHERE payment_status = 'fully_paid') AS fully_paid
            FROM orders
            WHERE created_by_agent_id = :agent_id
              AND created_at BETWEEN :start AND :end
              {brand_only}
            """
        ), params)).mappings().one()
        chat = (await db.execute(text(
            """
            SELECT COUNT(DISTINCT conversation_id) AS handled
            FROM messages
            WHERE agent_id = :agent_id AND created_at BETWEEN :start AND :end
            """
        ), {"start": start_dt, "end": end_dt, "agent_id": str(agent_id)})).mappings().one()
        return {
            "conversations_handled": chat["handled"],
            "orders_created": row["orders_created"],
            "advance_paid": row["advance_paid"],
            "fully_paid": row["fully_paid"],
        }

    async def _agent_brand_channel_mix(self, db, agent_id, start_d, end_d) -> List[Dict[str, Any]]:
        start_dt, end_dt = self._window(start_d, end_d)
        rows = (await db.execute(text(
            """
            SELECT COALESCE(b.slug, 'unknown') AS brand, c.channel AS channel,
                   COUNT(DISTINCT m.conversation_id) AS conversations
            FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            LEFT JOIN brands b ON b.id = c.brand_id
            WHERE m.agent_id = :agent_id AND m.created_at BETWEEN :start AND :end
            GROUP BY b.slug, c.channel
            """
        ), {"start": start_dt, "end": end_dt, "agent_id": str(agent_id)})).mappings().all()
        return [{"brand": r["brand"], "channel": r["channel"], "conversations": r["conversations"]} for r in rows]

    # ------------------------------------------------------------------ #
    # Public: trend (on-read, IST day buckets)
    # ------------------------------------------------------------------ #
    async def get_agent_trend(
        self,
        db: AsyncSession,
        agent_id: UUID,
        days: int = 30,
        brand_id: Optional[UUID] = None,
        channel: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        end_date = datetime.now(IST).date()
        start_date = end_date - timedelta(days=days - 1)
        start_dt, _ = self._window(start_date, end_date)
        params: Dict[str, Any] = {"start": start_dt, "agent_id": str(agent_id)}

        conv_filter = ""
        if brand_id is not None:
            conv_filter += " AND c.brand_id = :brand_id"
            params["brand_id"] = str(brand_id)
        if channel:
            conv_filter += " AND c.channel = :channel"
            params["channel"] = channel

        chat = (await db.execute(text(
            f"""
            SELECT (m.created_at AT TIME ZONE 'Asia/Kolkata')::date AS d,
                   COUNT(*) AS messages_sent,
                   COUNT(DISTINCT m.conversation_id) AS conversations_handled
            FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            WHERE m.agent_id = :agent_id AND m.created_at >= :start {conv_filter}
            GROUP BY d
            """
        ), params)).mappings().all()

        oparams = {k: v for k, v in params.items() if k in ("start", "agent_id", "brand_id")}
        brand_only = " AND brand_id = :brand_id" if brand_id is not None else ""
        orders = (await db.execute(text(
            f"""
            SELECT (created_at AT TIME ZONE 'Asia/Kolkata')::date AS d,
                   COUNT(*) AS orders_created,
                   COUNT(*) FILTER (WHERE payment_status IN ('advance_paid','fully_paid')) AS paid_orders
            FROM orders
            WHERE created_by_agent_id = :agent_id AND created_at >= :start {brand_only}
            GROUP BY d
            """
        ), oparams)).mappings().all()

        brand_only_o = " AND o.brand_id = :brand_id" if brand_id is not None else ""
        money = (await db.execute(text(
            f"""
            SELECT (COALESCE(p.verified_at, p.created_at) AT TIME ZONE 'Asia/Kolkata')::date AS d,
                   COALESCE(SUM(p.amount) FILTER (WHERE p.currency='INR' AND p.payment_type='advance'),0) AS advance_collected
            FROM payments p JOIN orders o ON o.id = p.order_id
            WHERE o.created_by_agent_id = :agent_id AND p.status='success'
              AND COALESCE(p.verified_at, p.created_at) >= :start {brand_only_o}
            GROUP BY d
            """
        ), oparams)).mappings().all()

        by_day: Dict[str, Dict[str, Any]] = {}
        for i in range(days):
            d = (start_date + timedelta(days=i)).isoformat()
            by_day[d] = {"date": d, "messages_sent": 0, "conversations_handled": 0,
                         "orders_created": 0, "paid_orders": 0, "advance_collected": 0.0}
        for r in chat:
            d = r["d"].isoformat()
            if d in by_day:
                by_day[d]["messages_sent"] = r["messages_sent"]
                by_day[d]["conversations_handled"] = r["conversations_handled"]
        for r in orders:
            d = r["d"].isoformat()
            if d in by_day:
                by_day[d]["orders_created"] = r["orders_created"]
                by_day[d]["paid_orders"] = r["paid_orders"]
        for r in money:
            d = r["d"].isoformat()
            if d in by_day:
                by_day[d]["advance_collected"] = float(r["advance_collected"])
        return [by_day[k] for k in sorted(by_day.keys())]

    # ------------------------------------------------------------------ #
    # Public: leaderboard, backlog
    # ------------------------------------------------------------------ #
    async def get_leaderboard(
        self,
        db: AsyncSession,
        metric: str = "advance_collected",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: int = 10,
        brand_id: Optional[UUID] = None,
        channel: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        rows = await self.get_all_agents_performance(
            db, start_date=start_date, end_date=end_date, sort_by=metric,
            order="asc" if metric == "response_time" else "desc",
            brand_id=brand_id, channel=channel,
        )
        return rows[:limit]

    async def get_waiting_backlog(
        self, db: AsyncSession, brand_id: Optional[UUID] = None, channel: Optional[str] = None
    ) -> Dict[str, Any]:
        conv_filter = self._conv_filter_sql(brand_id, channel)
        params: Dict[str, Any] = {
            "threshold_min": BACKLOG_THRESHOLD_MINUTES,
            "recent_hours": BACKLOG_RECENT_HOURS,
        }
        if brand_id is not None:
            params["brand_id"] = str(brand_id)
        if channel:
            params["channel"] = channel
        row = (await db.execute(text(
            f"""
            SELECT COUNT(*) AS waiting,
                   COALESCE(MAX(EXTRACT(EPOCH FROM (now() - c.last_customer_message_at))), 0) AS oldest_seconds
            FROM conversations c
            WHERE c.status <> 'closed'
              AND c.last_customer_message_at IS NOT NULL
              AND (c.last_agent_reply_at IS NULL OR c.last_agent_reply_at < c.last_customer_message_at)
              AND c.last_customer_message_at < now() - make_interval(mins => :threshold_min)
              AND c.last_customer_message_at >= now() - make_interval(hours => :recent_hours)
              {conv_filter}
            """
        ), params)).mappings().one()
        return {
            "count": row["waiting"],
            "oldest_minutes": int((row["oldest_seconds"] or 0) // 60),
        }

    # ------------------------------------------------------------------ #
    # Targets
    # ------------------------------------------------------------------ #
    async def get_agent_targets(self, db: AsyncSession, agent_id: Optional[UUID] = None) -> Dict[str, Any]:
        """Agent-specific targets, falling back to the team default (agent_id NULL)."""
        target = None
        if agent_id is not None:
            target = (await db.execute(
                select(AgentTarget).where(AgentTarget.agent_id == agent_id)
                .order_by(AgentTarget.effective_from.desc()).limit(1)
            )).scalar_one_or_none()
        if target is None:
            target = (await db.execute(
                select(AgentTarget).where(AgentTarget.agent_id.is_(None))
                .order_by(AgentTarget.effective_from.desc()).limit(1)
            )).scalar_one_or_none()

        if target is None:
            # Hardcoded fallback (until team defaults are seeded).
            return {
                "id": None,
                "agent_id": str(agent_id) if agent_id else None,
                "daily_conversations_target": 30,
                "daily_messages_target": 150,
                "daily_resolutions_target": 0,
                "target_first_response_seconds": 300,
                "target_avg_response_seconds": 600,
                "target_resolution_rate": 0.0,
                "target_satisfaction": 0.0,
                "daily_conversions_target": 3,
                "effective_from": date.today().isoformat(),
                "effective_until": None,
            }
        return {
            "id": str(target.id),
            "agent_id": str(target.agent_id) if target.agent_id else None,
            "daily_conversations_target": target.daily_conversations_target,
            "daily_messages_target": target.daily_messages_target,
            "daily_resolutions_target": target.daily_resolutions_target,
            "target_first_response_seconds": target.target_first_response_seconds,
            "target_avg_response_seconds": target.target_avg_response_seconds,
            "target_resolution_rate": target.target_resolution_rate,
            "target_satisfaction": target.target_satisfaction,
            "daily_conversions_target": target.daily_conversions_target,
            "effective_from": target.effective_from.isoformat() if target.effective_from else None,
            "effective_until": target.effective_until.isoformat() if target.effective_until else None,
        }

    async def set_targets(self, db: AsyncSession, targets: Dict[str, Any], agent_id: Optional[UUID] = None) -> AgentTarget:
        """Upsert the current target row for an agent (or team default when agent_id is None)."""
        if agent_id is not None:
            existing = (await db.execute(
                select(AgentTarget).where(AgentTarget.agent_id == agent_id)
                .order_by(AgentTarget.effective_from.desc()).limit(1)
            )).scalar_one_or_none()
        else:
            existing = (await db.execute(
                select(AgentTarget).where(AgentTarget.agent_id.is_(None))
                .order_by(AgentTarget.effective_from.desc()).limit(1)
            )).scalar_one_or_none()

        if existing is None:
            existing = AgentTarget(agent_id=agent_id, effective_from=date.today())
            db.add(existing)
        for k, v in targets.items():
            if hasattr(existing, k):
                setattr(existing, k, v)
        await db.commit()
        await db.refresh(existing)
        return existing


performance_service = PerformanceService()
