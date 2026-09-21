"""Private runner tests use synthetic identities and fake CRM/provider only."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

from app.services.qualification_preview import (
    PreviewError, PreviewStore, dispatch_pending, load_config, run_preview,
)


class PreviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = {"recipient": "+919000000001", "conversation_id": str(uuid4()),
                    "channel_id": str(uuid4()), "trigger_message_id": str(uuid4()),
                    "max_seconds": 7200, "max_messages": 80}
        self.store = PreviewStore(Path(self.tmp.name)/"state.sqlite")
        self.addCleanup(self.store.db.close)
        self.store.prepare(self.cfg)
        self.now = time.time()
        self.store.start(self.cfg, self.now, self.now)
        self.binding = {**{k: self.cfg[k] for k in ("recipient","conversation_id","channel_id")},
                        "brand": "carboncraft", "active": True, "channel_type": "whatsapp",
                        "brand_consistent": True}
        self.snapshot = {"binding": self.binding, "window_at": self.now, "human": False,
                         "events": [], "trigger_at": self.now}
        self.adapter = type("FakeAdapter", (), {})()
        self.adapter.snapshot = AsyncMock(side_effect=lambda _: self.snapshot)
        self.adapter.send_once = AsyncMock(return_value="wamid.test")
        self.adapter.log_sent = AsyncMock()

    def queue(self, body="Preview", buttons=None):
        with self.store.db:
            self.store.db.execute("INSERT INTO outbox(event_id,payload,created) VALUES (?,?,?)",
                (str(uuid4()), json.dumps({"body":body,"buttons":buttons or []}), self.now))

    async def test_wrong_recipient_never_calls_provider(self):
        self.queue()
        self.binding["recipient"] = "+919000000002"
        with self.assertRaises(PreviewError):
            await dispatch_pending(self.store,self.cfg,self.adapter)
        self.adapter.send_once.assert_not_awaited()

    async def test_wrong_channel_brand_or_inactive_never_send(self):
        for key,value in (("channel_id",str(uuid4())),("brand","other"),("active",False)):
            original=self.binding[key]
            self.binding[key]=value
            self.queue()
            with self.assertRaises(PreviewError):
                await dispatch_pending(self.store,self.cfg,self.adapter)
            self.binding[key]=original
        self.adapter.send_once.assert_not_awaited()

    async def test_human_takeover_cancels_pending(self):
        self.queue()
        self.snapshot["human"]=True
        await dispatch_pending(self.store,self.cfg,self.adapter)
        self.adapter.send_once.assert_not_awaited()
        self.assertEqual(self.store.get("status"),"human_takeover")

    async def test_expiry_and_closed_window_do_not_send(self):
        self.queue()
        self.snapshot["window_at"]=self.now-24*3600
        await dispatch_pending(self.store,self.cfg,self.adapter)
        self.adapter.send_once.assert_not_awaited()
        self.assertEqual(self.store.get("status"),"window_closed")

    async def test_expired_runtime_does_not_send(self):
        self.queue()
        await dispatch_pending(self.store,self.cfg,self.adapter,now=lambda:self.now+7201)
        self.adapter.send_once.assert_not_awaited()
        self.assertEqual(self.store.get("status"),"expired")

    async def test_unknown_attempt_persisted_and_never_retried(self):
        self.queue()
        async def send(_):
            self.assertEqual(self.store.db.execute("SELECT status FROM outbox").fetchone()[0],"attempted")
            raise TimeoutError()
        self.adapter.send_once.side_effect=send
        await dispatch_pending(self.store,self.cfg,self.adapter)
        await dispatch_pending(self.store,self.cfg,self.adapter)
        self.assertEqual(self.adapter.send_once.await_count,1)
        self.assertEqual(self.store.get("status"),"unknown_attempt")

    async def test_accepted_but_crm_log_failure_does_not_resend(self):
        self.queue()
        self.adapter.log_sent.side_effect=RuntimeError()
        await dispatch_pending(self.store,self.cfg,self.adapter)
        await dispatch_pending(self.store,self.cfg,self.adapter)
        self.assertEqual(self.adapter.send_once.await_count,1)
        self.assertEqual(self.store.get("status"),"crm_log_failed")
        self.assertEqual(self.store.db.execute("SELECT wamid FROM outbox").fetchone()[0],"wamid.test")

    async def test_stop_arriving_between_cards_cancels_remainder(self):
        self.store.apply({"id":"hello","text":"hello"})
        self.store.db.execute("DELETE FROM outbox")
        self.store.db.commit()
        self.queue("First")
        self.queue("Must cancel")
        async def send(_):
            self.snapshot["events"]=[{"id":"stop","text":"STOP","message_type":"text"}]
            return "wamid.first"
        self.adapter.send_once.side_effect=send
        await dispatch_pending(self.store,self.cfg,self.adapter)
        self.assertEqual(self.adapter.send_once.await_count,1)
        self.assertTrue(self.store.get("state")["suppression"])
        self.assertEqual(self.store.db.execute("SELECT status FROM outbox WHERE id=2").fetchone()[0],"cancelled")

    def test_duplicate_inbound_has_one_transition(self):
        e={"id":"same","text":"hello"}
        self.assertTrue(self.store.apply(e))
        self.assertFalse(self.store.apply(e))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM outbox").fetchone()[0],1)

    def test_context_mapping_and_stale_button(self):
        self.store.apply({"id":"hello","text":"hello"})
        row=self.store.db.execute("SELECT * FROM outbox").fetchone()
        payload=json.loads(row["payload"])
        with self.store.db:
            self.store.db.execute("UPDATE outbox SET status='sent',wamid='wamid.language'")
        b=payload["buttons"][0]
        good=self.store.decode({"id":"language","text":b["title"],"context_id":"wamid.language"})
        self.assertEqual(good["reply_id"],b["id"])
        self.store.apply(good)
        prior=self.store.get("state")
        self.store.apply({**good,"id":"stale"})
        self.assertEqual(self.store.get("state")["stage"],prior["stage"])
        typed={"id":"typed","text":b["title"]}
        self.assertEqual(self.store.decode(typed),typed)
        wrong=self.store.decode({"id":"wrong","text":b["title"],"context_id":"wamid.other"})
        self.assertEqual(wrong["reply_id"],"invalid-context")

    def test_quoted_free_text_preserved_including_stop(self):
        for text in ("STOP", "price kya hai", "please help"):
            event={"id":text,"text":text,"context_id":"wamid.quoted"}
            self.assertEqual(self.store.decode(event),event)

    async def test_prestart_stop_after_trigger_cancels_language(self):
        self.snapshot["events"]=[{"id":"trigger","text":"FLOW TEST"}, {"id":"prestart-stop","text":"STOP"}]
        async def sleep(_):self.store.halt("stopped")
        await run_preview(self.store,self.cfg,self.adapter,sleep=sleep)
        self.assertTrue(self.store.get("state")["suppression"])
        for call in self.adapter.send_once.await_args_list:
            self.assertNotIn("Choose your language",call.args[0]["body"])
        self.assertEqual(self.store.get("input_since"),self.snapshot["trigger_at"])

    async def test_old_trigger_does_not_start(self):
        self.snapshot["trigger_at"]=self.now-3601
        with self.assertRaises(PreviewError):
            await run_preview(self.store,self.cfg,self.adapter)
        self.adapter.send_once.assert_not_awaited()

    def test_config_is_private_and_symlink_rejected(self):
        path=Path(self.tmp.name)/"config.json"
        path.write_text(json.dumps(self.cfg))
        path.chmod(0o600)
        self.assertEqual(load_config(path),self.cfg)
        link=Path(self.tmp.name)/"link.json"
        link.symlink_to(path)
        with self.assertRaises(PreviewError):load_config(link)
        path.chmod(0o644)
        with self.assertRaises(PreviewError):load_config(path)

    def test_exclusive_process_lock(self):
        import os
        lock=self.store.lock()
        try:
            with self.assertRaises(PreviewError):self.store.lock()
        finally:os.close(lock)

    def test_interrupted_attempt_cannot_resume(self):
        self.queue()
        with self.store.db:self.store.db.execute("UPDATE outbox SET status='attempted'")
        with self.assertRaises(PreviewError):self.store.start(self.cfg,self.now,self.now)
        self.assertEqual(self.store.get("status"),"unknown_attempt")


if __name__ == "__main__": unittest.main()
