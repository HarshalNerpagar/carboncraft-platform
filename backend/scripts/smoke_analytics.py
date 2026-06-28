"""Smoke test for the rebuilt analytics service (run inside backend container). Read-only."""
import asyncio
import json
from datetime import date

from app.core.database import async_session_maker
from app.services.analytics_service import analytics_service


async def main():
    async with async_session_maker() as db:
        start = date(2025, 12, 1)
        end = date(2026, 6, 29)

        ov = await analytics_service.get_overview(db, start_date=start, end_date=end)
        print("=== OVERVIEW (2025-12-01 .. 2026-06-29) ===")
        for k in ("conversations", "customers_engaged", "orders", "conversion_rate", "cash_collected", "booked_revenue"):
            print(f"  {k}: {ov[k]}")
        print(f"  waiting_backlog: {ov['waiting_backlog']}")

        cv = await analytics_service.get_conversations(db, start_date=start, end_date=end)
        print("\n=== CONVERSATIONS health (current state) ===")
        for ch, h in cv["channels"].items():
            print(f"  {ch:<10} total={h['total']:<6} attended={h['attended']:<6} unreplied={h['unreplied']:<6} "
                  f"firstResp={h['avg_first_response_formatted']:<8} waiting={h['waiting']}")
        print("  brand_channel:", cv["brand_channel"])
        print("  activity days:", len(cv["activity"]), "| last:", cv["activity"][-1] if cv["activity"] else None)
        busiest = sorted(cv["peak_hours"], key=lambda x: x["whatsapp"] + x["instagram"], reverse=True)[:3]
        print("  busiest hours (IST):", [(h["hour"], h["whatsapp"] + h["instagram"]) for h in busiest])

        sl = await analytics_service.get_sales(db, start_date=start, end_date=end, trend_months=6)
        print("\n=== SALES ===")
        print("  funnel:", sl["funnel"], "| aov:", sl["aov"], "| booked:", sl["booked_revenue"])
        print("  collected_by_type:", sl["collected_by_type"])
        print("  collected_by_method:", sl["collected_by_method"])
        print("  by_status:", sl["by_status"])
        print("  by_source:", sl["by_source"])
        print("  aov_by_brand:", sl["aov_by_brand"])
        print("  verification_queue:", sl["verification_queue"])
        print("  trend:", json.dumps(sl["trend"]))

        print("\n=== BRAND FILTER (MetalExpress) overview ===")
        me = await analytics_service.get_overview(db, start_date=start, end_date=end,
                                                  brand_id=__import__('uuid').UUID('22222222-2222-2222-2222-222222222222'))
        # brand id unknown here; just confirm channel filter works instead
        cv_ig = await analytics_service.get_conversations(db, start_date=date(2026,6,1), end_date=end, channel='instagram')
        print("  IG channel conv (June): instagram panel total =", cv_ig["channels"]["instagram"]["total"])


if __name__ == "__main__":
    asyncio.run(main())
