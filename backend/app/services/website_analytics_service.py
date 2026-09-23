# Legacy monetary aggregates are INR-only; operational order counts include all currencies.
"""
Website Analytics service — aggregations over website_events (+ orders for the
money truth), powering the admin-only Website Analytics dashboard.

Design (mirrors analytics_service.py conventions):
  - Raw SQL via text() with named binds; single GROUP BY per surface, no N+1.
  - All day bucketing via `AT TIME ZONE 'Asia/Kolkata'` (IST calendar days).
  - Series are dense-filled (every day present) so charts have no gaps.
  - Sessions/bounce/duration derived Plausible-style at query time:
    bounce = session with <=1 page_view; duration = last_ts - first_ts over
    sessions with >1 event.
  - The funnel's payment step comes from ORDERS (server truth), not beacons.
"""

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, Optional
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings

logger = structlog.get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")


def _resolve_dates(start_date: Optional[date], end_date: Optional[date]) -> tuple[date, date]:
    """Default to the last 7 IST days inclusive."""
    today = datetime.now(IST).date()
    end = end_date or today
    start = start_date or (end - timedelta(days=6))
    if start > end:
        start, end = end, start
    return start, end


def _window(start: date, end: date) -> tuple[datetime, datetime]:
    """IST calendar-day boundaries as UTC datetimes for timestamptz filters."""
    ts = datetime.combine(start, time.min, tzinfo=IST).astimezone(timezone.utc)
    te = datetime.combine(end + timedelta(days=1), time.min, tzinfo=IST).astimezone(timezone.utc)
    return ts, te


def _brand_clause(brand_id: Optional[UUID], column: str = "brand_id") -> tuple[str, Dict[str, Any]]:
    if brand_id:
        return f" AND {column} = :brand_id", {"brand_id": str(brand_id)}
    return "", {}


def _delta(cur: float, prev: float) -> Optional[float]:
    """Percent change vs the previous period (None when previous is zero)."""
    if prev <= 0:
        return None
    return round((cur - prev) / prev * 100, 1)


class WebsiteAnalyticsService:
    # ------------------------------------------------------------------ core
    async def _period_stats(
        self, db: AsyncSession, ts: datetime, te: datetime, brand_id: Optional[UUID]
    ) -> Dict[str, Any]:
        """One session-level rollup for a window: visitors/sessions/pageviews/
        bounce/duration + reserve sessions, plus the orders money truth."""
        bc, bp = _brand_clause(brand_id)
        row = (
            await db.execute(
                text(f"""
                    WITH s AS (
                        SELECT session_id,
                               MAX(visitor_id)                                   AS visitor_id,
                               MIN(created_at)                                   AS first_ts,
                               MAX(created_at)                                   AS last_ts,
                               COUNT(*)                                          AS events,
                               COUNT(*) FILTER (WHERE event = 'page_view')       AS pageviews,
                               COUNT(*) FILTER (WHERE event = 'reserve_click')   AS reserves,
                               COUNT(*) FILTER (WHERE event = 'whatsapp_click')  AS wa_clicks
                        FROM website_events
                        WHERE created_at >= :ts AND created_at < :te {bc}
                        GROUP BY session_id
                    )
                    SELECT COUNT(*)                                              AS sessions,
                           COUNT(DISTINCT visitor_id)                            AS visitors,
                           COALESCE(SUM(pageviews), 0)                           AS pageviews,
                           COUNT(*) FILTER (WHERE pageviews <= 1)                AS bounces,
                           COALESCE(AVG(EXTRACT(EPOCH FROM (last_ts - first_ts)))
                                    FILTER (WHERE events > 1), 0)                AS avg_duration,
                           COUNT(*) FILTER (WHERE reserves > 0)                  AS reserve_sessions,
                           COUNT(*) FILTER (WHERE wa_clicks > 0)                 AS whatsapp_sessions
                    FROM s
                """),
                {"ts": ts, "te": te, **bp},
            )
        ).mappings().one()

        oc, op = _brand_clause(brand_id)
        orders = (
            await db.execute(
                text(f"""
                    SELECT COUNT(*) FILTER (WHERE advance_paid > 0 OR razorpay_payment_id IS NOT NULL) AS paid_orders,
                           COALESCE(SUM(advance_paid) FILTER (WHERE coalesce(to_jsonb(orders)->>'currency','INR')='INR'), 0)                                              AS advance_collected,
                           COALESCE(SUM(advance_paid + COALESCE(balance_paid, 0)) FILTER (WHERE coalesce(to_jsonb(orders)->>'currency','INR')='INR'), 0)                  AS collected
                    FROM orders
                    WHERE created_at >= :ts AND created_at < :te
                      AND source = 'website' {oc}
                """),
                {"ts": ts, "te": te, **op},
            )
        ).mappings().one()

        sessions = int(row["sessions"])
        return {
            "visitors": int(row["visitors"]),
            "sessions": sessions,
            "pageviews": int(row["pageviews"]),
            "bounce_rate": round(int(row["bounces"]) / sessions * 100, 1) if sessions else 0.0,
            "avg_session_seconds": int(row["avg_duration"]),
            "reserve_sessions": int(row["reserve_sessions"]),
            "whatsapp_sessions": int(row["whatsapp_sessions"]),
            "paid_orders": int(orders["paid_orders"]),
            "advance_collected": float(orders["advance_collected"]),
            "collected": float(orders["collected"]),
            "conversion_rate": round(int(orders["paid_orders"]) / sessions * 100, 2) if sessions else 0.0,
        }

    # -------------------------------------------------------------- overview
    async def overview(
        self,
        db: AsyncSession,
        start_date: Optional[date],
        end_date: Optional[date],
        brand_id: Optional[UUID],
    ) -> Dict[str, Any]:
        start, end = _resolve_dates(start_date, end_date)
        ts, te = _window(start, end)
        days = (end - start).days + 1
        pts, pte = _window(start - timedelta(days=days), start - timedelta(days=1))

        cur = await self._period_stats(db, ts, te, brand_id)
        prev = await self._period_stats(db, pts, pte, brand_id)

        def card(key: str) -> Dict[str, Any]:
            return {"value": cur[key], "delta": _delta(cur[key], prev[key])}

        return {
            "period": {"start_date": start.isoformat(), "end_date": end.isoformat()},
            "cards": {
                "visitors": card("visitors"),
                "sessions": card("sessions"),
                "pageviews": card("pageviews"),
                "bounce_rate": card("bounce_rate"),
                "avg_session_seconds": card("avg_session_seconds"),
                "conversion_rate": card("conversion_rate"),
                "paid_orders": card("paid_orders"),
                "collected": card("collected"),
            },
            "extras": {
                "reserve_sessions": cur["reserve_sessions"],
                "whatsapp_sessions": cur["whatsapp_sessions"],
                "advance_collected": cur["advance_collected"],
            },
        }

    # ------------------------------------------------------------ timeseries
    async def timeseries(
        self,
        db: AsyncSession,
        start_date: Optional[date],
        end_date: Optional[date],
        brand_id: Optional[UUID],
    ) -> Dict[str, Any]:
        start, end = _resolve_dates(start_date, end_date)
        ts, te = _window(start, end)
        bc, bp = _brand_clause(brand_id)

        rows = (
            await db.execute(
                text(f"""
                    SELECT (created_at AT TIME ZONE 'Asia/Kolkata')::date AS d,
                           COUNT(DISTINCT visitor_id)                     AS visitors,
                           COUNT(DISTINCT session_id)                     AS sessions,
                           COUNT(*) FILTER (WHERE event = 'page_view')    AS pageviews
                    FROM website_events
                    WHERE created_at >= :ts AND created_at < :te {bc}
                    GROUP BY d
                """),
                {"ts": ts, "te": te, **bp},
            )
        ).mappings().all()
        by_day = {r["d"].isoformat(): r for r in rows}

        series = []
        day = start
        while day <= end:
            key = day.isoformat()
            r = by_day.get(key)
            series.append(
                {
                    "date": key,
                    "visitors": int(r["visitors"]) if r else 0,
                    "sessions": int(r["sessions"]) if r else 0,
                    "pageviews": int(r["pageviews"]) if r else 0,
                }
            )
            day += timedelta(days=1)

        return {
            "period": {"start_date": start.isoformat(), "end_date": end.isoformat()},
            "series": series,
        }

    # ---------------------------------------------------------------- funnel
    async def funnel(
        self,
        db: AsyncSession,
        start_date: Optional[date],
        end_date: Optional[date],
        brand_id: Optional[UUID],
    ) -> Dict[str, Any]:
        start, end = _resolve_dates(start_date, end_date)
        ts, te = _window(start, end)
        bc, bp = _brand_clause(brand_id)

        row = (
            await db.execute(
                text(f"""
                    SELECT COUNT(DISTINCT session_id)                                                  AS sessions,
                           COUNT(DISTINCT session_id) FILTER (WHERE event = 'view_design')             AS design_sessions,
                           COUNT(DISTINCT session_id) FILTER (WHERE event = 'reserve_click')           AS reserve_sessions,
                           COUNT(DISTINCT session_id) FILTER (WHERE event = 'payment_success')         AS paid_sessions_beacon,
                           COUNT(DISTINCT session_id) FILTER (WHERE event = 'custom_book_click')       AS custom_click_sessions,
                           COUNT(DISTINCT session_id) FILTER (WHERE event = 'custom_booked')           AS custom_booked_sessions
                    FROM website_events
                    WHERE created_at >= :ts AND created_at < :te {bc}
                """),
                {"ts": ts, "te": te, **bp},
            )
        ).mappings().one()

        oc, op = _brand_clause(brand_id)
        orders = (
            await db.execute(
                text(f"""
                    SELECT COUNT(*) FILTER (WHERE advance_paid > 0 OR razorpay_payment_id IS NOT NULL)     AS paid_orders,
                           COUNT(*) FILTER (WHERE (advance_paid > 0 OR razorpay_payment_id IS NOT NULL)
                                            AND customization_notes ILIKE 'CUSTOM DESIGN%')               AS custom_orders
                    FROM orders
                    WHERE created_at >= :ts AND created_at < :te AND source = 'website' {oc}
                """),
                {"ts": ts, "te": te, **op},
            )
        ).mappings().one()

        sessions = int(row["sessions"])
        steps = [
            {"key": "sessions", "label": "Sessions", "count": sessions},
            {"key": "view_design", "label": "Viewed a design", "count": int(row["design_sessions"])},
            {"key": "reserve_click", "label": "Opened checkout", "count": int(row["reserve_sessions"])},
            {"key": "paid", "label": "Paid (orders)", "count": int(orders["paid_orders"])},
        ]
        top = steps[0]["count"] or 0
        prev_count = None
        for s in steps:
            s["pct_of_total"] = round(s["count"] / top * 100, 1) if top else 0.0
            s["pct_of_prev"] = (
                round(s["count"] / prev_count * 100, 1) if prev_count else (100.0 if s["count"] else 0.0)
            )
            prev_count = s["count"] if s["count"] else prev_count

        return {
            "period": {"start_date": start.isoformat(), "end_date": end.isoformat()},
            "steps": steps,
            "custom_branch": {
                "book_click_sessions": int(row["custom_click_sessions"]),
                "booked_sessions": int(row["custom_booked_sessions"]),
                "paid_custom_orders": int(orders["custom_orders"]),
            },
            "paid_sessions_beacon": int(row["paid_sessions_beacon"]),
        }

    # ------------------------------------------------------------ breakdowns
    async def breakdowns(
        self,
        db: AsyncSession,
        start_date: Optional[date],
        end_date: Optional[date],
        brand_id: Optional[UUID],
    ) -> Dict[str, Any]:
        start, end = _resolve_dates(start_date, end_date)
        ts, te = _window(start, end)
        bc, bp = _brand_clause(brand_id)
        params = {"ts": ts, "te": te, **bp}

        top_pages = (
            await db.execute(
                text(f"""
                    SELECT path,
                           COUNT(*)                   AS views,
                           COUNT(DISTINCT session_id) AS sessions
                    FROM website_events
                    WHERE event = 'page_view' AND created_at >= :ts AND created_at < :te {bc}
                    GROUP BY path ORDER BY views DESC LIMIT 12
                """),
                params,
            )
        ).mappings().all()

        entry_exit = (
            await db.execute(
                text(f"""
                    WITH pv AS (
                        SELECT session_id, path,
                               ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY created_at)      AS rn_a,
                               ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY created_at DESC) AS rn_d
                        FROM website_events
                        WHERE event = 'page_view' AND created_at >= :ts AND created_at < :te {bc}
                    )
                    SELECT 'entry' AS kind, path, COUNT(*) AS sessions FROM pv WHERE rn_a = 1 GROUP BY path
                    UNION ALL
                    SELECT 'exit'  AS kind, path, COUNT(*) AS sessions FROM pv WHERE rn_d = 1 GROUP BY path
                """),
                params,
            )
        ).mappings().all()
        entry_pages = sorted(
            [dict(r) for r in entry_exit if r["kind"] == "entry"], key=lambda r: -r["sessions"]
        )[:10]
        exit_pages = sorted(
            [dict(r) for r in entry_exit if r["kind"] == "exit"], key=lambda r: -r["sessions"]
        )[:10]

        sources = (
            await db.execute(
                text(f"""
                    WITH first_touch AS (
                        SELECT DISTINCT ON (session_id)
                               session_id,
                               COALESCE(
                                   NULLIF(utm_source, ''),
                                   NULLIF(substring(referrer FROM '^https?://(?\\:www\\.)?([^/]+)'), ''),
                                   'direct'
                               ) AS source
                        FROM website_events
                        WHERE created_at >= :ts AND created_at < :te {bc}
                        ORDER BY session_id, created_at
                    )
                    SELECT lower(source) AS source, COUNT(*) AS sessions
                    FROM first_touch GROUP BY 1 ORDER BY sessions DESC LIMIT 12
                """),
                params,
            )
        ).mappings().all()

        campaigns = (
            await db.execute(
                text(f"""
                    SELECT lower(utm_campaign)        AS campaign,
                           COUNT(DISTINCT session_id) AS sessions,
                           COUNT(DISTINCT session_id) FILTER (WHERE event = 'reserve_click') AS reserve_sessions
                    FROM website_events
                    WHERE utm_campaign IS NOT NULL AND created_at >= :ts AND created_at < :te {bc}
                    GROUP BY 1 ORDER BY sessions DESC LIMIT 10
                """),
                params,
            )
        ).mappings().all()

        countries = (
            await db.execute(
                text(f"""
                    SELECT COALESCE(country, '??')    AS country,
                           COUNT(DISTINCT visitor_id) AS visitors,
                           COUNT(DISTINCT session_id) AS sessions
                    FROM website_events
                    WHERE created_at >= :ts AND created_at < :te {bc}
                    GROUP BY 1 ORDER BY sessions DESC LIMIT 10
                """),
                params,
            )
        ).mappings().all()

        oc, op = _brand_clause(brand_id)
        buyer_states = (
            await db.execute(
                text(f"""
                    SELECT initcap(trim(shipping_state))                            AS state,
                           COUNT(*)                                                 AS orders,
                           COALESCE(SUM(advance_paid + COALESCE(balance_paid,0)) FILTER (WHERE coalesce(to_jsonb(orders)->>'currency','INR')='INR'),0) AS collected
                    FROM orders
                    WHERE created_at >= :ts AND created_at < :te AND source = 'website'
                      AND (advance_paid > 0 OR razorpay_payment_id IS NOT NULL)
                      AND shipping_state IS NOT NULL
                      AND trim(shipping_state) NOT IN ('', 'To be collected') {oc}
                    GROUP BY 1 ORDER BY orders DESC LIMIT 12
                """),
                {"ts": ts, "te": te, **op},
            )
        ).mappings().all()

        devices = (
            await db.execute(
                text(f"""
                    SELECT COALESCE(device, 'other')  AS device,
                           COUNT(DISTINCT session_id) AS sessions
                    FROM website_events
                    WHERE created_at >= :ts AND created_at < :te {bc}
                    GROUP BY 1 ORDER BY sessions DESC
                """),
                params,
            )
        ).mappings().all()

        browsers = (
            await db.execute(
                text(f"""
                    SELECT COALESCE(browser, 'other') AS browser,
                           COUNT(DISTINCT session_id) AS sessions
                    FROM website_events
                    WHERE created_at >= :ts AND created_at < :te {bc}
                    GROUP BY 1 ORDER BY sessions DESC LIMIT 8
                """),
                params,
            )
        ).mappings().all()

        design_conversion = (
            await db.execute(
                text(f"""
                    SELECT meta->>'slug' AS slug,
                           COUNT(DISTINCT session_id) FILTER (WHERE event = 'view_design')   AS viewers,
                           COUNT(DISTINCT session_id) FILTER (WHERE event = 'reserve_click') AS reservers
                    FROM website_events
                    WHERE event IN ('view_design', 'reserve_click')
                      AND meta->>'slug' IS NOT NULL
                      AND created_at >= :ts AND created_at < :te {bc}
                    GROUP BY 1
                    HAVING COUNT(DISTINCT session_id) FILTER (WHERE event = 'view_design') > 0
                    ORDER BY viewers DESC LIMIT 10
                """),
                params,
            )
        ).mappings().all()

        return {
            "period": {"start_date": start.isoformat(), "end_date": end.isoformat()},
            "top_pages": [dict(r) for r in top_pages],
            "entry_pages": entry_pages,
            "exit_pages": exit_pages,
            "sources": [dict(r) for r in sources],
            "campaigns": [dict(r) for r in campaigns],
            "countries": [dict(r) for r in countries],
            "buyer_states": [
                {**dict(r), "collected": float(r["collected"])} for r in buyer_states
            ],
            "devices": [dict(r) for r in devices],
            "browsers": [dict(r) for r in browsers],
            "design_conversion": [dict(r) for r in design_conversion],
        }

    # ------------------------------------------------------------------ live
    async def live(self, brand_slug: str = "carboncraft") -> Dict[str, Any]:
        """Sessions active in the last 5 minutes (Redis ZSET, best-effort)."""
        import time as _time

        import redis.asyncio as aioredis

        try:
            r = aioredis.from_url(settings.redis_url)
            try:
                key = f"cc:wa:live:{brand_slug}"
                now = _time.time()
                await r.zremrangebyscore(key, 0, now - 300)
                count = await r.zcard(key)
            finally:
                await r.aclose()
            return {"active_sessions": int(count)}
        except Exception as e:
            logger.warning("live visitor count failed", error=str(e))
            return {"active_sessions": 0}


website_analytics_service = WebsiteAnalyticsService()
