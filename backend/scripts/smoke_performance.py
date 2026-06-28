"""Smoke test for the rebuilt performance service (run inside the backend container).

Exercises the team overview + per-agent KPIs over a wide window and prints the
results so we can sanity-check numbers against psql. Read-only.
"""
import asyncio
from datetime import date

from app.core.database import async_session_maker
from app.services.performance_service import performance_service


async def main():
    async with async_session_maker() as db:
        start = date(2025, 12, 1)
        end = date(2026, 6, 29)

        overview = await performance_service.get_team_overview(db, start_date=start, end_date=end)
        print("=== TEAM OVERVIEW (2025-12-01 .. 2026-06-29) ===")
        for k in ("active_agents", "online_agents", "conversations_handled", "messages_sent",
                  "new_chats_engaged", "avg_first_response_formatted", "orders_created",
                  "paid_orders", "conversion_rate", "advance_collected", "revenue_collected"):
            print(f"  {k}: {overview.get(k)}")
        print(f"  waiting_backlog: {overview.get('waiting_backlog')}")
        print(f"  top_performer: {overview.get('top_performer')}")

        print("\n=== PER-AGENT (sorted by advance) ===")
        rows = await performance_service.get_all_agents_performance(db, start_date=start, end_date=end)
        for r in rows:
            print(f"  #{r['rank']} {r['agent']['name']:<10} "
                  f"handled={r['conversations_handled']:<5} msgs={r['messages_sent']:<6} "
                  f"firstResp={r['avg_first_response_formatted']:<8} reply={r['avg_response_formatted']:<8} "
                  f"orders={r['orders_created']:<4} paid={r['paid_orders']:<4} "
                  f"conv%={r['conversion_rate']:<5} adv=Rs{r['advance_collected']:<9.0f} "
                  f"rev=Rs{r['revenue_collected']:<10.0f} score={r['score']:<5} tier={r['tier']}")

        print("\n=== AGENT DETAIL (top agent) ===")
        if rows:
            detail = await performance_service.get_agent_performance(db, agent_id=rows[0]["agent"]["id"] and __import__("uuid").UUID(rows[0]["agent"]["id"]), start_date=start, end_date=end)
            print("  funnel:", detail.get("funnel"))
            print("  brand_channel_mix:", detail.get("brand_channel_mix"))
            trend = await performance_service.get_agent_trend(db, agent_id=__import__("uuid").UUID(rows[0]["agent"]["id"]), days=7)
            print("  trend(7d) last day:", trend[-1] if trend else None)

        print("\n=== BACKLOG (current) ===")
        print(" ", await performance_service.get_waiting_backlog(db))


if __name__ == "__main__":
    asyncio.run(main())
