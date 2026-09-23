# Legacy monetary aggregates are INR-only; operational order counts include all currencies.
"""
CarbonCraft - Analytics Service (rebuilt)

Founder's-eye business analytics across the whole operation:
  * Conversations  — WhatsApp + Instagram volume, attended vs unreplied, response health, peak hours
  * Sales/Revenue  — booked vs collected, advance vs balance, funnel, AOV, payment mix
  * (Logistics is served by shipment_service.shipment_stats / wallet — reused directly by the page)

All metrics are brand/channel/date sliceable, on-read, single GROUP BY (no N+1), IST day windows.
Reuses the window/filter helpers from performance_service to stay consistent with Team Performance.

Data realities baked in (see investigation):
  * Instagram conversations.started_at is bulk-backfilled -> time-series & "active" use messages.created_at
  * Instagram "attended" must come from a messages join (sender_type='agent'), not last_agent_reply_at
  * Revenue has two truths: BOOKED = orders.amount (excl pending/cancelled/refunded);
    COLLECTED = payments where status='success' by payment_type
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.performance_service import performance_service as _pf, _fmt_seconds, IST

logger = structlog.get_logger(__name__)

# Fixed enum literals — inlined into SQL (no injection risk; avoids text() IN-param expansion).
REVENUE_EXCLUDED_SQL = "('pending','cancelled','refunded')"
CHANNELS = ("whatsapp", "instagram")


def _pct_delta(cur: float, prev: float) -> Optional[float]:
    if prev in (0, None):
        return None
    return round((cur - prev) / prev * 100, 1)


class AnalyticsService:
    # ------------------------------------------------------------------ #
    # OVERVIEW — headline KPIs with period-over-period deltas
    # ------------------------------------------------------------------ #
    async def _overview_metrics(self, db, start_dt, end_dt, brand_id, channel) -> Dict[str, float]:
        conv_filter = _pf._conv_filter_sql(brand_id, channel)
        params: Dict[str, Any] = {"start": start_dt, "end": end_dt}
        if brand_id is not None:
            params["brand_id"] = str(brand_id)
        if channel:
            params["channel"] = channel
        brand_o = " AND brand_id = :brand_id" if brand_id is not None else ""

        chat = (await db.execute(text(
            f"""
            SELECT COUNT(DISTINCT m.conversation_id) AS conversations,
                   COUNT(DISTINCT c.customer_id) AS customers
            FROM messages m JOIN conversations c ON c.id = m.conversation_id
            WHERE m.created_at BETWEEN :start AND :end {conv_filter}
            """
        ), params)).mappings().one()

        orders = (await db.execute(text(
            f"""
            SELECT COUNT(*) AS orders,
                   COUNT(*) FILTER (WHERE payment_status IN ('advance_paid','fully_paid')) AS paid,
                   COALESCE(SUM(amount) FILTER (WHERE coalesce(to_jsonb(orders)->>'currency','INR')='INR' AND status NOT IN {REVENUE_EXCLUDED_SQL}), 0) AS booked
            FROM orders
            WHERE created_at BETWEEN :start AND :end {brand_o}
            """
        ), params)).mappings().one()

        cash = (await db.execute(text(
            f"""
            SELECT COALESCE(SUM(amount) FILTER (WHERE currency='INR'), 0) AS collected
            FROM payments
            WHERE status = 'success'
              AND COALESCE(verified_at, created_at) BETWEEN :start AND :end {brand_o}
            """
        ), params)).mappings().one()

        orders_n = orders["orders"] or 0
        paid_n = orders["paid"] or 0
        return {
            "conversations": chat["conversations"] or 0,
            "customers": chat["customers"] or 0,
            "orders": orders_n,
            "paid_orders": paid_n,
            "conversion_rate": round(paid_n / orders_n * 100, 1) if orders_n else 0.0,
            "booked_revenue": float(orders["booked"] or 0),
            "cash_collected": float(cash["collected"] or 0),
        }

    async def get_overview(
        self,
        db: AsyncSession,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        brand_id: Optional[UUID] = None,
        channel: Optional[str] = None,
    ) -> Dict[str, Any]:
        start_date, end_date = _pf._resolve_dates(start_date, end_date)
        start_dt, end_dt = _pf._window(start_date, end_date)
        # Previous equal-length window immediately before, for deltas.
        span_days = (end_date - start_date).days + 1
        prev_start, prev_end = _pf._window(start_date - timedelta(days=span_days), start_date - timedelta(days=1))

        cur = await self._overview_metrics(db, start_dt, end_dt, brand_id, channel)
        prev = await self._overview_metrics(db, prev_start, prev_end, brand_id, channel)
        backlog = await _pf.get_waiting_backlog(db, brand_id=brand_id, channel=channel)

        def card(key: str) -> Dict[str, Any]:
            return {"value": cur[key], "delta": _pct_delta(cur[key], prev[key])}

        return {
            "period": {"start_date": start_date.isoformat(), "end_date": end_date.isoformat()},
            "filters": {"brand_id": str(brand_id) if brand_id else None, "channel": channel},
            "conversations": card("conversations"),
            "customers_engaged": card("customers"),
            "orders": card("orders"),
            "conversion_rate": card("conversion_rate"),
            "cash_collected": card("cash_collected"),
            "booked_revenue": card("booked_revenue"),
            "waiting_backlog": backlog,
        }

    # ------------------------------------------------------------------ #
    # CONVERSATIONS — channel health, activity trend, peak hours
    # ------------------------------------------------------------------ #
    async def get_conversations(
        self,
        db: AsyncSession,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        brand_id: Optional[UUID] = None,
        channel: Optional[str] = None,  # accepted for symmetry; channel breakdown is always shown
    ) -> Dict[str, Any]:
        start_date, end_date = _pf._resolve_dates(start_date, end_date)
        start_dt, end_dt = _pf._window(start_date, end_date)
        days = (end_date - start_date).days + 1

        brand_c = " AND c.brand_id = :brand_id" if brand_id is not None else ""
        bparams: Dict[str, Any] = {}
        if brand_id is not None:
            bparams["brand_id"] = str(brand_id)

        # Per-channel current-state health: total, attended (>=1 agent message), unreplied.
        health_rows = (await db.execute(text(
            f"""
            WITH conv_agent AS (
                SELECT DISTINCT conversation_id FROM messages WHERE sender_type = 'agent'
            )
            SELECT c.channel AS channel,
                   COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE ca.conversation_id IS NOT NULL) AS attended
            FROM conversations c
            LEFT JOIN conv_agent ca ON ca.conversation_id = c.id
            WHERE 1=1 {brand_c}
            GROUP BY c.channel
            """
        ), bparams)).mappings().all()
        health = {}
        for ch in CHANNELS:
            health[ch] = {"total": 0, "attended": 0, "unreplied": 0, "avg_first_response_seconds": None,
                          "avg_first_response_formatted": "-", "waiting": 0}
        for r in health_rows:
            ch = r["channel"]
            if ch in health:
                health[ch]["total"] = r["total"]
                health[ch]["attended"] = r["attended"]
                health[ch]["unreplied"] = (r["total"] or 0) - (r["attended"] or 0)

        # Avg first-response per channel (first agent message vs conversation start), in window.
        fr_rows = (await db.execute(text(
            f"""
            WITH fam AS (
                SELECT DISTINCT ON (m.conversation_id)
                       c.channel AS channel, m.created_at AS first_resp, c.started_at AS started_at
                FROM messages m JOIN conversations c ON c.id = m.conversation_id
                WHERE m.agent_id IS NOT NULL {brand_c}
                ORDER BY m.conversation_id, m.created_at ASC
            )
            SELECT channel,
                   AVG(EXTRACT(EPOCH FROM (first_resp - started_at)))
                       FILTER (WHERE first_resp > started_at) AS avg_fr
            FROM fam
            WHERE first_resp BETWEEN :start AND :end
            GROUP BY channel
            """
        ), {**bparams, "start": start_dt, "end": end_dt})).mappings().all()
        for r in fr_rows:
            ch = r["channel"]
            if ch in health and r["avg_fr"] is not None:
                health[ch]["avg_first_response_seconds"] = int(r["avg_fr"])
                health[ch]["avg_first_response_formatted"] = _fmt_seconds(float(r["avg_fr"]))

        # Per-channel waiting backlog (customer waiting now).
        for ch in CHANNELS:
            bl = await _pf.get_waiting_backlog(db, brand_id=brand_id, channel=ch)
            health[ch]["waiting"] = bl["count"]

        # Brand x channel sub-split (current state).
        bc_rows = (await db.execute(text(
            f"""
            SELECT COALESCE(b.slug,'unknown') AS brand, c.channel AS channel, COUNT(*) AS total
            FROM conversations c LEFT JOIN brands b ON b.id = c.brand_id
            WHERE 1=1 {brand_c}
            GROUP BY b.slug, c.channel
            ORDER BY total DESC
            """
        ), bparams)).mappings().all()
        brand_channel = [{"brand": r["brand"], "channel": r["channel"], "total": r["total"]} for r in bc_rows]

        # Daily activity by channel (from messages.created_at — reliable for both channels).
        act_rows = (await db.execute(text(
            f"""
            SELECT (m.created_at AT TIME ZONE 'Asia/Kolkata')::date AS d, c.channel AS channel,
                   COUNT(DISTINCT m.conversation_id) AS conversations,
                   COUNT(*) AS messages
            FROM messages m JOIN conversations c ON c.id = m.conversation_id
            WHERE m.created_at >= :start {brand_c}
            GROUP BY d, c.channel
            """
        ), {**bparams, "start": start_dt})).mappings().all()
        by_day: Dict[str, Dict[str, Any]] = {}
        for i in range(days):
            d = (start_date + timedelta(days=i)).isoformat()
            by_day[d] = {"date": d, "whatsapp": 0, "instagram": 0}
        for r in act_rows:
            d = r["d"].isoformat()
            if d in by_day and r["channel"] in CHANNELS:
                by_day[d][r["channel"]] = r["conversations"]
        activity = [by_day[k] for k in sorted(by_day)]

        # Peak hours (IST hour-of-day) by channel, messages in window.
        peak_rows = (await db.execute(text(
            f"""
            SELECT EXTRACT(HOUR FROM (m.created_at AT TIME ZONE 'Asia/Kolkata'))::int AS hour,
                   c.channel AS channel, COUNT(*) AS messages
            FROM messages m JOIN conversations c ON c.id = m.conversation_id
            WHERE m.created_at BETWEEN :start AND :end {brand_c}
            GROUP BY hour, c.channel
            """
        ), {**bparams, "start": start_dt, "end": end_dt})).mappings().all()
        peak = [{"hour": h, "whatsapp": 0, "instagram": 0} for h in range(24)]
        for r in peak_rows:
            if r["channel"] in CHANNELS and r["hour"] is not None:
                peak[r["hour"]][r["channel"]] = r["messages"]

        return {
            "period": {"start_date": start_date.isoformat(), "end_date": end_date.isoformat()},
            "channels": health,
            "brand_channel": brand_channel,
            "activity": activity,
            "peak_hours": peak,
        }

    # ------------------------------------------------------------------ #
    # SALES — revenue (booked vs collected), funnel, mix, AOV
    # ------------------------------------------------------------------ #
    async def get_sales(
        self,
        db: AsyncSession,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        brand_id: Optional[UUID] = None,
        channel: Optional[str] = None,  # unused: orders carry no channel
        trend_months: int = 6,
    ) -> Dict[str, Any]:
        start_date, end_date = _pf._resolve_dates(start_date, end_date)
        start_dt, end_dt = _pf._window(start_date, end_date)
        brand_o = " AND brand_id = :brand_id" if brand_id is not None else ""
        params: Dict[str, Any] = {"start": start_dt, "end": end_dt}
        if brand_id is not None:
            params["brand_id"] = str(brand_id)

        # Funnel + AOV + status + source (orders created in window).
        funnel = (await db.execute(text(
            f"""
            SELECT COUNT(*) AS created,
                   COUNT(*) FILTER (WHERE payment_status IN ('advance_paid','fully_paid')) AS advance_paid,
                   COUNT(*) FILTER (WHERE payment_status = 'fully_paid') AS fully_paid,
                   COALESCE(AVG(amount) FILTER (WHERE coalesce(to_jsonb(orders)->>'currency','INR')='INR' AND status NOT IN {REVENUE_EXCLUDED_SQL}), 0) AS aov,
                   COALESCE(SUM(amount) FILTER (WHERE coalesce(to_jsonb(orders)->>'currency','INR')='INR' AND status NOT IN {REVENUE_EXCLUDED_SQL}), 0) AS booked
            FROM orders WHERE created_at BETWEEN :start AND :end {brand_o}
            """
        ), params)).mappings().one()

        status_rows = (await db.execute(text(
            f"SELECT status, COUNT(*) AS n FROM orders WHERE created_at BETWEEN :start AND :end {brand_o} GROUP BY status"
        ), params)).mappings().all()
        source_rows = (await db.execute(text(
            f"SELECT source, COUNT(*) AS n FROM orders WHERE created_at BETWEEN :start AND :end {brand_o} GROUP BY source"
        ), params)).mappings().all()

        # Collected cash by payment_type + by method (success payments in window).
        type_rows = (await db.execute(text(
            f"""
            SELECT payment_type, COALESCE(SUM(amount) FILTER (WHERE currency='INR'),0) AS amount, COUNT(*) AS n
            FROM payments WHERE status='success' AND COALESCE(verified_at,created_at) BETWEEN :start AND :end {brand_o}
            GROUP BY payment_type
            """
        ), params)).mappings().all()
        method_rows = (await db.execute(text(
            f"""
            SELECT method, COALESCE(SUM(amount) FILTER (WHERE currency='INR'),0) AS amount, COUNT(*) AS n
            FROM payments WHERE status='success' AND COALESCE(verified_at,created_at) BETWEEN :start AND :end {brand_o}
            GROUP BY method
            """
        ), params)).mappings().all()

        # AOV by brand (window).
        aov_brand = (await db.execute(text(
            f"""
            SELECT COALESCE(b.slug,'unknown') AS brand,
                   COALESCE(AVG(o.amount) FILTER (WHERE coalesce(to_jsonb(o)->>'currency','INR')='INR' AND o.status NOT IN {REVENUE_EXCLUDED_SQL}),0) AS aov,
                   COUNT(*) FILTER (WHERE o.status NOT IN {REVENUE_EXCLUDED_SQL}) AS n
            FROM orders o LEFT JOIN brands b ON b.id = o.brand_id
            WHERE o.created_at BETWEEN :start AND :end {('AND o.brand_id = :brand_id' if brand_id is not None else '')}
            GROUP BY b.slug
            """
        ), params)).mappings().all()

        # Verification queue (current state).
        verify = (await db.execute(text(
            f"SELECT COUNT(*) AS n FROM orders WHERE awaiting_payment_verification = true {brand_o}"
        ), {k: v for k, v in params.items() if k == "brand_id"})).mappings().one()

        # Monthly trend: booked (orders) + collected (payments), last `trend_months` IST months.
        trend_start = datetime.now(timezone.utc) - timedelta(days=trend_months * 31)
        tparams: Dict[str, Any] = {"tstart": trend_start}
        if brand_id is not None:
            tparams["brand_id"] = str(brand_id)
        booked_m = (await db.execute(text(
            f"""
            SELECT to_char(date_trunc('month', created_at AT TIME ZONE 'Asia/Kolkata'), 'YYYY-MM') AS m,
                   COALESCE(SUM(amount) FILTER (WHERE coalesce(to_jsonb(orders)->>'currency','INR')='INR' AND status NOT IN {REVENUE_EXCLUDED_SQL}),0) AS booked
            FROM orders WHERE created_at >= :tstart {brand_o}
            GROUP BY m
            """
        ), tparams)).mappings().all()
        collected_m = (await db.execute(text(
            f"""
            SELECT to_char(date_trunc('month', COALESCE(verified_at,created_at) AT TIME ZONE 'Asia/Kolkata'), 'YYYY-MM') AS m,
                   COALESCE(SUM(amount) FILTER (WHERE currency='INR'),0) AS collected
            FROM payments WHERE status='success' AND COALESCE(verified_at,created_at) >= :tstart {brand_o}
            GROUP BY m
            """
        ), tparams)).mappings().all()
        months: Dict[str, Dict[str, Any]] = {}
        now_ist = datetime.now(IST)
        for i in range(trend_months - 1, -1, -1):
            y = now_ist.year
            mo = now_ist.month - i
            while mo <= 0:
                mo += 12
                y -= 1
            key = f"{y:04d}-{mo:02d}"
            months[key] = {"month": key, "booked": 0.0, "collected": 0.0}
        for r in booked_m:
            if r["m"] in months:
                months[r["m"]]["booked"] = float(r["booked"])
        for r in collected_m:
            if r["m"] in months:
                months[r["m"]]["collected"] = float(r["collected"])

        return {
            "period": {"start_date": start_date.isoformat(), "end_date": end_date.isoformat()},
            "funnel": {
                "created": funnel["created"] or 0,
                "advance_paid": funnel["advance_paid"] or 0,
                "fully_paid": funnel["fully_paid"] or 0,
            },
            "aov": round(float(funnel["aov"] or 0)),
            "booked_revenue": float(funnel["booked"] or 0),
            "collected_by_type": [{"type": r["payment_type"], "amount": float(r["amount"]), "count": r["n"]} for r in type_rows],
            "collected_by_method": [{"method": r["method"], "amount": float(r["amount"]), "count": r["n"]} for r in method_rows],
            "by_status": [{"status": r["status"], "count": r["n"]} for r in status_rows],
            "by_source": [{"source": r["source"], "count": r["n"]} for r in source_rows],
            "aov_by_brand": [{"brand": r["brand"], "aov": round(float(r["aov"] or 0)), "orders": r["n"]} for r in aov_brand],
            "verification_queue": verify["n"] or 0,
            "trend": [months[k] for k in sorted(months)],
        }


analytics_service = AnalyticsService()
