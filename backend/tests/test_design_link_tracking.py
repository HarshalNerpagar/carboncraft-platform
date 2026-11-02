"""Catalogue redirects and message counts stay separate within one greeting."""
import json
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI
from sqlalchemy import create_engine, text

from app.api.website.greeting_links import router
from app.models import SenderType
from app.services import greeting_click_tracking as tracking
from app.services import message_link_tracking as indicators

LEGACY_KINDS = ("video", "designs", "amex")


class DesignTrackingTests(unittest.IsolatedAsyncioTestCase):
    async def test_each_signed_destination_opens_without_database_dependency(self):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        run = uuid4()
        with patch.object(tracking, "_insert_event", AsyncMock(side_effect=RuntimeError("offline"))):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
                for kind, destination in tracking.DESTINATIONS.items():
                    url = tracking.create_tracking_url(run_id=run, kind=kind, preview=True)
                    response = await client.get(url + "?next=https://evil.example")
                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(response.headers["location"], destination)
                    self.assertIn("no-store", response.headers["cache-control"])
                    link = tracking.verify_token(tracking.token_from_url(url))
                    self.assertEqual((link.kind, link.run_id, link.preview), (kind, run.hex, True))

    async def test_destination_and_message_marker_cannot_be_swapped(self):
        run = uuid4()
        url = tracking.create_tracking_url(run_id=run, kind="designs")
        with self.assertRaises(ValueError):
            tracking.verify_token(tracking.token_from_url(url.replace(".designs.", ".amex.")))
        with self.assertRaises(ValueError):
            tracking.create_tracking_url(kind="https://evil.example")
        m = NS(sender_type=SenderType.AGENT, whatsapp_message_id="wamid.example",
               content=f"{url}\n[Greeting sequence: {run}; amex]")
        self.assertIsNone(indicators.tracked_link(m))
        m.content = m.content.replace("; amex]", "; designs]")
        self.assertEqual(indicators.tracked_link(m).kind, "designs")

    async def test_same_sequence_links_have_independent_indicators_and_reports(self):
        run = uuid4()
        messages = []
        # Chapter kinds share the guide's campaign on purpose, so one run id could not tell them apart here.
        for kind in LEGACY_KINDS:
            suffix = "" if kind == "video" else f"; {kind}"
            url = tracking.create_tracking_url(run_id=run, kind=kind)
            messages.append(NS(id=kind, sender_type=SenderType.AGENT, whatsapp_message_id=f"wamid.{kind}",
                               content=f"{url}\n[Greeting sequence: {run}{suffix}]"))
        engine = create_engine("sqlite:///:memory:")
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE TABLE website_events (brand_id TEXT, event TEXT, session_id TEXT, utm_campaign TEXT, meta JSON, created_at DATETIME)"))
                for kind in LEGACY_KINDS:
                    for event, classification in [(tracking.SENT_EVENT, None),
                                                  (tracking.REQUEST_EVENT, "estimated_human" if kind == "designs" else "prefetch")]:
                        conn.execute(text("INSERT INTO website_events VALUES (:brand,:event,:run,:campaign,:meta,:stamp)"),
                            dict(brand=tracking.BRAND_ID.hex, event=event, run=run.hex,
                                 campaign=tracking.CAMPAIGNS[kind], stamp="2026-09-12 10:00:00",
                                 meta=json.dumps(dict(classification=classification, preview=False, issued_at=int(time.time())))))
            with engine.connect() as conn:
                db = NS(execute=AsyncMock(side_effect=conn.execute))
                result = await indicators.tracking_for_messages(db, messages)
                self.assertEqual(db.execute.await_count, 1)
                self.assertEqual({k:v["click_count"] for k,v in result.items()}, dict(video=0, designs=1, amex=0))
                for kind in LEGACY_KINDS:
                    report = await tracking.aggregate_report(db, run_id=str(run), kind=kind)
                    self.assertEqual(report["accepted_greeting_links"], 1)
                    self.assertEqual(report["unique_opened_greeting_links"], int(kind == "designs"))
        finally:
            engine.dispose()

    async def test_design_response_is_sent_before_analytics(self):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        messages = []
        async def record(*args, **kwargs):
            self.assertEqual(messages[0]["status"], 302)
            self.assertEqual(messages[-1]["type"], "http.response.body")
        async def send(message):
            messages.append(message)
        token = tracking.token_from_url(tracking.create_tracking_url(kind="amex"))
        scope = dict(type="http", asgi={"version":"3.0"}, http_version="1.1", method="GET",
                     scheme="https", path="/api/v1/greeting-links/"+token, query_string=b"", headers=[],
                     server=("test",443), client=("127.0.0.1",1), root_path="")
        with patch.object(tracking, "_insert_event", AsyncMock(side_effect=record)):
            await app(scope, AsyncMock(return_value={"type":"http.request"}), send)
        self.assertEqual(dict(messages[0]["headers"])[b"location"].decode(), tracking.DESTINATIONS["amex"])
