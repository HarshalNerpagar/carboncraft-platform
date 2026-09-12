"""Isolated link tracking tests: no production database, Redis or WhatsApp."""

import asyncio
import json
import time
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI
from sqlalchemy import create_engine, text
from types import SimpleNamespace

from app.api.website.greeting_links import router
from app.core.database import get_db
from app.services import greeting_click_tracking as tracking


class TrackingTokenTests(unittest.TestCase):
    def test_url_is_unique_signed_and_has_no_customer_data(self):
        url = tracking.create_tracking_url(preview=True)
        link = tracking.verify_token(tracking.token_from_url(url))
        self.assertTrue(link.preview)
        self.assertEqual(len(link.run_id), 32)
        self.assertNotEqual(url, tracking.create_tracking_url(preview=True))
        self.assertTrue(url.startswith(tracking.TRACKING_URL_BASE))

    def test_tampered_preview_flag_or_signature_is_rejected(self):
        token = tracking.token_from_url(tracking.create_tracking_url(preview=True))
        for damaged in (token.replace(".1.", ".0."), token[:-1] + ("a" if token[-1] != "a" else "b"),
                        "https://evil.example", token + "?next=https://evil.example"):
            with self.assertRaises(ValueError):
                tracking.verify_token(damaged)

    def test_old_links_still_open_and_future_timestamp_rejected(self):
        with patch.object(tracking.time, "time", return_value=100):
            token = tracking.token_from_url(tracking.create_tracking_url())
        self.assertEqual(tracking.verify_token(token).issued_at, 100)
        with patch.object(tracking.time, "time", return_value=time.time() + 3600):
            future = tracking.token_from_url(tracking.create_tracking_url())
        with self.assertRaises(ValueError):
            tracking.verify_token(future)

    def test_known_previews_head_and_missing_ua_do_not_count_as_human(self):
        browser = "Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
        self.assertEqual(tracking.classify_request("GET", {"user-agent": browser}), "estimated_human")
        for method, headers in (("HEAD", {"user-agent": browser}), ("GET", {}),
                                ("GET", {"user-agent": "facebookexternalhit/1.1"}),
                                ("GET", {"user-agent": "WhatsApp/2.0"}),
                                ("GET", {"user-agent": browser, "sec-purpose": "prefetch;prerender"})):
            self.assertNotEqual(tracking.classify_request(method, headers), "estimated_human")


class RedirectTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router, prefix="/api/v1")
        async def fake_db():
            yield object()
        self.app.dependency_overrides[get_db] = fake_db

    async def test_response_is_sent_before_analytics_is_attempted(self):
        token = tracking.token_from_url(tracking.create_tracking_url())
        messages = []
        async def failed_write(*args, **kwargs):
            self.assertEqual(messages[0]["status"], 302)
            self.assertEqual(messages[-1]["type"], "http.response.body")
            raise RuntimeError("database unavailable")
        async def send(message):
            messages.append(message)
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                 "method": "GET", "scheme": "https", "path": "/api/v1/greeting-links/" + token,
                 "query_string": b"next=https://evil.example", "headers": [],
                 "server": ("test", 443), "client": ("127.0.0.1", 1), "root_path": ""}
        with patch.object(tracking, "_insert_event", side_effect=failed_write):
            await self.app(scope, AsyncMock(return_value={"type": "http.request"}), send)
        headers = dict(messages[0]["headers"])
        self.assertEqual(headers[b"location"].decode(), tracking.DESTINATION_URL)
        self.assertIn(b"no-store", headers[b"cache-control"])

    async def test_write_timeout_does_not_raise(self):
        async def stuck(*args, **kwargs):
            await asyncio.sleep(60)
        link = tracking.verify_token(tracking.token_from_url(tracking.create_tracking_url()))
        with patch.object(tracking, "_insert_event", side_effect=stuck), \
             patch.object(tracking, "WRITE_TIMEOUT_SECONDS", 0.01):
            self.assertFalse(await tracking.record_link_request(link, "estimated_human"))

    async def test_admin_report_needs_authentication_and_invalid_links_rejected(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="https://test") as client:
            self.assertEqual((await client.get("/api/v1/greeting-links/report")).status_code, 401)
            self.assertEqual((await client.get("/api/v1/greeting-links/not-signed")).status_code, 404)


class MiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_link_passes_website_key_middleware_without_opening_other_routes(self):
        from app.middleware.api_key import APIKeyMiddleware
        app=FastAPI()
        app.include_router(router,prefix="/api/v1")
        app.add_middleware(APIKeyMiddleware)
        async def fake_db():
            yield SimpleNamespace()
        app.dependency_overrides[get_db]=fake_db
        url=tracking.create_tracking_url(preview=True)
        with patch.object(tracking.settings,"website_api_key","isolated-test-key"), \
             patch.object(tracking,"_insert_event",AsyncMock()):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="https://test") as client:
                response=await client.get(url)
                self.assertEqual(response.status_code,302)
                self.assertEqual(response.headers["location"],tracking.DESTINATION_URL)
                self.assertEqual((await client.get("/api/v1/private")).status_code,401)
                self.assertEqual((await client.get("/api/v1/greeting-links/report")).status_code,401)


class AggregateTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_bot_repeat_and_other_campaign_exclusions(self):
        engine = create_engine("sqlite:///:memory:")
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE TABLE website_events (brand_id TEXT, event TEXT, session_id TEXT, utm_campaign TEXT, meta JSON)"))
                normal, preview, old = uuid4().hex, uuid4().hex, uuid4().hex
                rows = []
                def add(run, event, *, is_preview=False, classification=None, issued=None, campaign=None):
                    rows.append(dict(brand_id=tracking.BRAND_ID.hex, event=event, session_id=run,
                                     utm_campaign=campaign or tracking.CAMPAIGN,
                                     meta=json.dumps({"preview": is_preview, "issued_at": issued or int(time.time()),
                                                      "classification": classification})))
                add(normal, tracking.SENT_EVENT)
                add(normal, tracking.SENT_EVENT)  # Retry of analytics does not inflate denominator.
                add(normal, tracking.REQUEST_EVENT, classification="estimated_human")
                add(normal, tracking.REQUEST_EVENT, classification="estimated_human")
                add(normal, tracking.REQUEST_EVENT, classification="prefetch")
                add(preview, tracking.SENT_EVENT, is_preview=True)
                add(preview, tracking.REQUEST_EVENT, is_preview=True, classification="estimated_human")
                add(old, tracking.REQUEST_EVENT, classification="estimated_human", issued=100)
                add(uuid4().hex, tracking.REQUEST_EVENT, classification="estimated_human", campaign="other")
                conn.execute(text("INSERT INTO website_events VALUES (:brand_id,:event,:session_id,:utm_campaign,:meta)"), rows)
            with engine.connect() as connection:
                db = SimpleNamespace(execute=AsyncMock(side_effect=connection.execute))
                report = await tracking.aggregate_report(db)
                self.assertEqual(report["raw_requests"], 3)
                self.assertEqual(report["estimated_human_opens"], 2)
                self.assertEqual(report["unique_opened_greeting_links"], 1)
                self.assertEqual(report["accepted_greeting_links"], 1)
                report = await tracking.aggregate_report(db, include_preview=True, run_id=preview)
                self.assertEqual(report["raw_requests"], 1)
                self.assertEqual(report["unique_opened_greeting_links"], 1)
        finally:
            engine.dispose()
