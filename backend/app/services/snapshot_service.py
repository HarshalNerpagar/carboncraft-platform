# Legacy monetary aggregates are INR-only; operational order counts include all currencies.
"""
Agent Performance Snapshot Rollup

Writes one durable daily row per (agent, date, brand) into
`agent_performance_snapshots` (channel stored as the sentinel 'all' — orders
carry no channel, so daily history is rolled up at the brand level; channel-level
slicing remains available on-read in performance_service).

Purpose: cheap long-range history / trends at scale without rescanning the full
message table. Live/current-period KPIs are still computed on-read; this is the
historical backbone. Runs nightly from the scheduler (replicas=1, no double-run).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Dict, Tuple
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import text

from app.core.database import async_session_maker
from app.models.agent_performance import AgentPerformanceSnapshot

logger = structlog.get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")
SENTINEL_CHANNEL = "all"


def _ist_day_bounds(day: date) -> Tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=IST).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=IST).astimezone(timezone.utc)
    return start, end


class SnapshotService:
    async def rollup_date(self, day: date) -> int:
        """(Re)compute snapshots for a single IST day. Idempotent. Returns rows written."""
        start, end = _ist_day_bounds(day)
        params = {"s": start, "e": end}

        async with async_session_maker() as db:
            chat = (await db.execute(text(
                """
                SELECT m.agent_id::text AS agent_id, c.brand_id::text AS brand_id,
                       COUNT(*) AS messages_sent,
                       COUNT(DISTINCT m.conversation_id) AS conversations_handled
                FROM messages m JOIN conversations c ON c.id = m.conversation_id
                WHERE m.agent_id IS NOT NULL AND m.created_at >= :s AND m.created_at < :e
                GROUP BY m.agent_id, c.brand_id
                """
            ), params)).mappings().all()

            fr = (await db.execute(text(
                """
                WITH fam AS (
                    SELECT DISTINCT ON (m.conversation_id)
                           m.agent_id::text AS agent_id, c.brand_id::text AS brand_id,
                           m.created_at AS first_resp, c.started_at AS started_at
                    FROM messages m JOIN conversations c ON c.id = m.conversation_id
                    WHERE m.agent_id IS NOT NULL
                    ORDER BY m.conversation_id, m.created_at ASC
                )
                SELECT agent_id, brand_id, COUNT(*) AS new_chats,
                       AVG(EXTRACT(EPOCH FROM (first_resp - started_at)))
                           FILTER (WHERE first_resp > started_at) AS avg_fr
                FROM fam WHERE first_resp >= :s AND first_resp < :e
                GROUP BY agent_id, brand_id
                """
            ), params)).mappings().all()

            orders = (await db.execute(text(
                """
                SELECT created_by_agent_id::text AS agent_id, brand_id::text AS brand_id,
                       COUNT(*) AS orders_created,
                       COUNT(*) FILTER (WHERE payment_status IN ('advance_paid','fully_paid')) AS paid_orders
                FROM orders
                WHERE created_by_agent_id IS NOT NULL AND created_at >= :s AND created_at < :e
                GROUP BY created_by_agent_id, brand_id
                """
            ), params)).mappings().all()

            money = (await db.execute(text(
                """
                SELECT o.created_by_agent_id::text AS agent_id, o.brand_id::text AS brand_id,
                       COALESCE(SUM(p.amount) FILTER (WHERE p.currency='INR' AND p.payment_type='advance'),0) AS advance,
                       COALESCE(SUM(p.amount) FILTER (WHERE p.currency='INR'),0) AS revenue
                FROM payments p JOIN orders o ON o.id = p.order_id
                WHERE p.status='success' AND o.created_by_agent_id IS NOT NULL
                  AND COALESCE(p.verified_at, p.created_at) >= :s
                  AND COALESCE(p.verified_at, p.created_at) < :e
                GROUP BY o.created_by_agent_id, o.brand_id
                """
            ), params)).mappings().all()

            # Merge by (agent_id, brand_id).
            rows: Dict[Tuple[str, str], Dict] = {}

            def slot(agent_id, brand_id):
                key = (agent_id, brand_id)
                if key not in rows:
                    rows[key] = {
                        "messages_sent": 0, "conversations_handled": 0, "new_chats_engaged": 0,
                        "avg_first_response_time": None, "orders_created": 0, "paid_orders": 0,
                        "advance_collected": Decimal("0"), "revenue_generated": Decimal("0"),
                    }
                return rows[key]

            for r in chat:
                s = slot(r["agent_id"], r["brand_id"])
                s["messages_sent"] = r["messages_sent"]
                s["conversations_handled"] = r["conversations_handled"]
            for r in fr:
                s = slot(r["agent_id"], r["brand_id"])
                s["new_chats_engaged"] = r["new_chats"]
                s["avg_first_response_time"] = int(r["avg_fr"]) if r["avg_fr"] is not None else None
            for r in orders:
                s = slot(r["agent_id"], r["brand_id"])
                s["orders_created"] = r["orders_created"]
                s["paid_orders"] = r["paid_orders"]
            for r in money:
                s = slot(r["agent_id"], r["brand_id"])
                s["advance_collected"] = Decimal(str(r["advance"]))
                s["revenue_generated"] = Decimal(str(r["revenue"]))

            # Replace existing rows for this day (idempotent re-run).
            await db.execute(text(
                "DELETE FROM agent_performance_snapshots WHERE date = :d AND channel = :ch"
            ), {"d": day, "ch": SENTINEL_CHANNEL})

            for (agent_id, brand_id), m in rows.items():
                db.add(AgentPerformanceSnapshot(
                    agent_id=agent_id,
                    date=day,
                    brand_id=brand_id,
                    channel=SENTINEL_CHANNEL,
                    conversations_handled=m["conversations_handled"],
                    messages_sent=m["messages_sent"],
                    new_chats_engaged=m["new_chats_engaged"],
                    avg_first_response_time=m["avg_first_response_time"],
                    orders_created=m["orders_created"],
                    paid_orders=m["paid_orders"],
                    advance_collected=m["advance_collected"],
                    revenue_generated=m["revenue_generated"],
                ))
            await db.commit()
            return len(rows)

    async def rollup_yesterday(self) -> int:
        yesterday = (datetime.now(IST).date() - timedelta(days=1))
        n = await self.rollup_date(yesterday)
        logger.info("Performance snapshot rollup complete", day=yesterday.isoformat(), rows=n)
        return n


snapshot_service = SnapshotService()
