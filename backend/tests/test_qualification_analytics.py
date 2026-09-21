"""Flow measurement boundaries, priority and authenticated API contract."""
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI
from app.api.website.qualification_links import router
from app.services.qualification_tracking import BASE_URL, DESTINATIONS, tracked_message_url, verify_link
from app.services.qualification_priority import priority


class TrackingTests(unittest.TestCase):
    def test_fixed_destinations_tampering_and_no_customer_identifier(self):
        session, outbox = uuid4(), uuid4()
        for kind, destination in DESTINATIONS.items():
            url = tracked_message_url(session, outbox, destination)
            token = url.removeprefix(BASE_URL)
            self.assertEqual(verify_link(token), (session, outbox, kind))
            for invalid in (token + "?next=https://invalid.example", token[:-1], token.replace(session.hex, uuid4().hex)):
                with self.assertRaises(ValueError):
                    verify_link(invalid)
        self.assertIsNone(tracked_message_url(session, outbox, "https://invalid.example"))

    def test_repeat_taps_never_raise_priority(self):
        initial = {"stage": "menu", "owner": "bot"}
        self.assertEqual(priority(initial), priority({**initial, "clicks": 9999, "button_selections": 9999}))
        self.assertGreater(priority({"human_requested": True})[1], priority({"stage": "ready_order"})[1])
        self.assertEqual(priority({"stage": "payment_support", "blocker": "opt_out"})[0], "support")
        self.assertEqual(priority({"stage": "menu", "blocker": "opt_out"})[0], "stopped")
        self.assertEqual(priority({"stage": "ready_order"}, "resolved")[0], "resolved")


class RedirectTests(unittest.IsolatedAsyncioTestCase):
    async def test_lead_records_require_auth_and_viewer_cannot_claim(self):
        from app.api.admin.qualification import router as admin_router
        from app.api.deps import get_current_agent
        from app.models.agent import Agent, AgentRole
        app = FastAPI()
        app.include_router(admin_router, prefix="/admin")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
            self.assertEqual((await client.get("/admin/qualification/overview")).status_code, 401)
            self.assertEqual((await client.get("/admin/qualification/leads")).status_code, 401)
            app.dependency_overrides[get_current_agent] = lambda: Agent(id=uuid4(), role=AgentRole.VIEWER, is_active=True)
            self.assertEqual((await client.post(f"/admin/qualification/leads/{uuid4()}/claim")).status_code, 403)

    async def test_preview_separation_and_redirect(self):
        app = FastAPI()
        from app.middleware.api_key import APIKeyMiddleware
        app.add_middleware(APIKeyMiddleware)
        app.include_router(router, prefix="/api/v1")
        url = tracked_message_url(uuid4(), uuid4(), DESTINATIONS["designs"])
        with patch("app.api.website.qualification_links.record_request", new_callable=AsyncMock) as record:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
                response = await client.get(url.replace("https://api-dashboard.carboncraft.in", ""), headers={"User-Agent": "facebookexternalhit/1.1"})
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["location"], DESTINATIONS["designs"])
                self.assertEqual(record.call_args.args[-1], "bot_or_unknown")
                response = await client.get(url.replace("https://api-dashboard.carboncraft.in", ""), headers={"User-Agent": "Mozilla/5.0 iPhone Safari/605"})
                self.assertEqual(record.call_args.args[-1], "estimated_human")
                self.assertEqual((await client.get("/api/v1/flow-links/invalid")).status_code, 404)
