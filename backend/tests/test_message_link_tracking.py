"""Message indicators use persisted human-open events, never delivery ticks."""
import unittest
import json
from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from uuid import uuid4
from sqlalchemy import create_engine, text

from app.models import SenderType
from app.services import message_link_tracking as service
from app.services import greeting_click_tracking as tracking


def message(*, run=None, sender=SenderType.AGENT, tracked=True):
    run=run or uuid4()
    url=tracking.create_tracking_url(run_id=run)
    return NS(id=uuid4(),conversation_id=uuid4(),sender_type=sender,whatsapp_message_id="wamid."+str(run),
              content=f"[Watch Order Process] {url}\n[Greeting sequence: {run}]" if tracked else "https://youtu.be/742ZIBOSYqs")


class MessageIndicatorTests(unittest.IsolatedAsyncioTestCase):
    async def test_legacy_inbound_unverified_and_quoted_links_have_no_indicator(self):
        inbound=message(sender=SenderType.CUSTOMER)
        legacy=message(tracked=False)
        quoted=message();quoted.content=quoted.content.split("\n")[0]
        bad=message();bad.content=bad.content.replace("/v1.","/v2.")
        db=NS(execute=AsyncMock())
        self.assertEqual(await service.tracking_for_messages(db,[inbound,legacy,quoted,bad]),{})
        db.execute.assert_not_awaited()

    async def test_batch_matches_only_human_opens_for_each_message(self):
        engine=create_engine("sqlite:///:memory:")
        run1,run2=uuid4(),uuid4()
        opened,pending=message(run=run1),message(run=run2)
        legacy=message(tracked=False)
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE TABLE website_events (brand_id TEXT, event TEXT, session_id TEXT, utm_campaign TEXT, meta JSON, created_at DATETIME)"))
                for run,classification,stamp in [(run1,"estimated_human","2026-09-12 10:00:00"),
                    (run1,"estimated_human","2026-09-12 10:01:00"),(run1,"prefetch","2026-09-12 09:00:00"),
                    (run2,"bot_or_unknown","2026-09-12 10:02:00"),(uuid4(),"estimated_human","2026-09-12 10:03:00")]:
                    conn.execute(text("INSERT INTO website_events VALUES (:brand,:event,:run,:campaign,:meta,:stamp)"),
                        dict(brand=tracking.BRAND_ID.hex,event=tracking.REQUEST_EVENT,run=run.hex,
                             campaign=tracking.CAMPAIGN,meta=json.dumps({"classification":classification}),stamp=stamp))
            with engine.connect() as conn:
                db=NS(execute=AsyncMock(side_effect=conn.execute))
                result=await service.tracking_for_messages(db,[opened,pending,legacy])
                self.assertEqual(db.execute.await_count,1)
                self.assertEqual(result[str(opened.id)],dict(status="clicked",click_count=2,
                    first_clicked_at="2026-09-12T10:00:00",last_clicked_at="2026-09-12T10:01:00"))
                self.assertEqual(result[str(pending.id)],service.indicator())
                self.assertNotIn(str(legacy.id),result)
        finally:engine.dispose()

    async def test_bots_and_failed_recording_do_not_broadcast_clicks(self):
        link=tracking.verify_token(tracking.token_from_url(tracking.create_tracking_url()))
        with patch.object(tracking,"_record",AsyncMock(return_value=True)), \
             patch.object(service,"broadcast_greeting_link_state",AsyncMock()) as broadcast:
            await tracking.record_link_request(link,"prefetch")
            broadcast.assert_not_awaited()
        with patch.object(tracking,"_record",AsyncMock(return_value=False)), \
             patch.object(service,"broadcast_greeting_link_state",AsyncMock()) as broadcast:
            await tracking.record_link_request(link,"estimated_human")
            broadcast.assert_not_awaited()

    async def test_successful_click_and_initial_send_publish_state(self):
        url=tracking.create_tracking_url()
        token=tracking.token_from_url(url)
        link=tracking.verify_token(token)
        with patch.object(tracking,"_record",AsyncMock(return_value=True)), \
             patch.object(service,"broadcast_greeting_link_state",AsyncMock()) as broadcast:
            await tracking.record_link_request(link,"estimated_human")
            await tracking.record_greeting_sent(token,message_id="wamid.example")
            self.assertEqual(broadcast.await_count,2)


if __name__=="__main__":unittest.main()
