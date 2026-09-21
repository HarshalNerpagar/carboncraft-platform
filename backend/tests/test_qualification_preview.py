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
    message_payload, handoff_summary, trigger_text_allowed,
)


class PreviewTests(unittest.IsolatedAsyncioTestCase):
    def test_operator_enrollment_is_explicit_and_not_inbound_controlled(self):
        self.assertFalse(trigger_text_allowed({}, 'operator_enrolled=true'))
        self.assertFalse(trigger_text_allowed({'operator_enrolled':'true'}, 'hello'))
        self.assertFalse(trigger_text_allowed({'operator_enrolled':False}, 'hello'))
        self.assertTrue(trigger_text_allowed({'operator_enrolled':True}, 'hello'))
        self.assertTrue(trigger_text_allowed({}, ' FLOW TEST '))

    def test_restart_footer_has_native_payload_and_length_limit(self):
        message = {'body':'Choose your language','buttons':[{'id':'test','title':'English'}],
                   'footer':'Test only · Type RESTART to start again'}
        self.assertEqual(message_payload('+919000000001',message)['interactive']['footer']['text'],message['footer'])
        with self.assertRaises(PreviewError):
            message_payload('+919000000001',{**message,'footer':'x'*61})

    def test_faq_list_payload_and_saved_context(self):
        message={'kind':'list','body':'Choose a question','buttons':[],
                 'button_text':'Common questions','rows':[{'id':'qf:test:1:faq_refund','title':'Advance & refunds'}]}
        payload=message_payload(self.cfg['recipient'],message)
        self.assertEqual(payload['interactive']['action']['sections'][0]['rows'],message['rows'])
        with self.store.db:
            self.store.db.execute("INSERT INTO outbox(event_id,payload,status,wamid,created) VALUES (?,?,?,?,?)",
                ('menu',json.dumps(message),'sent','wamid.faq',self.now))
        decoded=self.store.decode({'id':'pick','text':'Advance & refunds','context_id':'wamid.faq'})
        self.assertEqual(decoded['reply_id'],'qf:test:1:faq_refund')
        wrong=self.store.decode({'id':'wrong','text':'Advance & refunds','context_id':'wamid.other'})
        self.assertEqual(wrong['reply_id'],'invalid-context')
        with self.assertRaises(PreviewError):message_payload(self.cfg['recipient'],{**message,'rows':message['rows']*11})

    def test_private_price_header_requires_bound_media(self):
        message={'body':'Classic prices','buttons':[{'id':'self','title':'Self-transfer'}],'header_asset_key':'price_en'}
        with self.assertRaises(PreviewError):message_payload(self.cfg['recipient'],message)
        p=message_payload(self.cfg['recipient'],message,{'price_en':'12345'})
        self.assertEqual(p['interactive']['header']['image'],{'id':'12345'})

    async def test_explicit_operator_can_refresh_test_inside_reply_window(self):
        self.snapshot['trigger_at']=self.now-7200
        cfg={**self.cfg,'operator_enrolled':True,'max_seconds':86400}
        store=PreviewStore(Path(self.tmp.name)/'operator.sqlite')
        try:
            store.prepare(cfg)
            async def sleep(_):store.halt('stopped')
            await run_preview(store,cfg,self.adapter,sleep=sleep)
            self.adapter.send_once.assert_awaited_once()
        finally:store.db.close()

    async def test_restart_cancels_old_drafts_and_starts_new_message_budget(self):
        self.store.apply({'id':'start','text':'hello'})
        with self.store.db:
            self.store.db.execute("UPDATE outbox SET status='sent',wamid='old-language'")
        self.queue('Obsolete queued card')
        before=self.store.get('state')['run_id'];deadline=self.store.get('deadline')
        self.store.apply({'id':'restart-request','text':'RESTART'})
        self.assertNotEqual(self.store.get('state')['run_id'],before)
        self.assertEqual(self.store.get('deadline'),deadline)
        self.assertEqual(self.store.db.execute("SELECT status FROM outbox WHERE id=2").fetchone()[0],'cancelled')
        await dispatch_pending(self.store,{**self.cfg,'max_messages':1},self.adapter)
        self.adapter.send_once.assert_awaited_once()
        self.assertEqual(self.store.get('status'),'running')
        self.assertFalse(self.store.apply({'id':'restart-request','text':'RESTART'}))

    def test_typed_restart_is_not_mistaken_for_lost_button_context(self):
        self.queue(buttons=[{'id':'qf:old:1:restart','title':'Restart test'}])
        with self.store.db:
            self.store.db.execute("UPDATE outbox SET status='sent',wamid='old'")
        event={'id':'typed','text':'Restart test'}
        self.assertEqual(self.store.decode(event),event)

    def test_day_long_session_stays_bounded_across_restart(self):
        cfg={**self.cfg,'max_seconds':86400}
        path=Path(self.tmp.name)/'day.json';path.write_text(json.dumps(cfg));path.chmod(0o600)
        self.assertEqual(load_config(path)['max_seconds'],86400)
        store=PreviewStore(Path(self.tmp.name)/'day.sqlite')
        try:
            store.prepare(cfg);store.start(cfg,self.now,self.now)
            store.apply({'id':'begin','text':'hello'})
            store.apply({'id':'again','text':'RESTART'})
            self.assertEqual(store.get('deadline'),self.now+86400)
        finally:store.db.close()
        path.write_text(json.dumps({**cfg,'max_seconds':86401}))
        with self.assertRaises(PreviewError):load_config(path)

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

    def test_old_explore_buttons_and_faq_rows_still_work(self):
        def sent_cards():
            with self.store.db:
                self.store.db.execute("UPDATE outbox SET status='sent',wamid='sent-' || id WHERE status='pending'")
            return self.store.db.execute("SELECT * FROM outbox WHERE status='sent' ORDER BY id").fetchall()
        def click(action, event_id):
            for row in reversed(sent_cards()):
                payload=json.loads(row['payload'])
                for b in [*payload.get('buttons',[]),*payload.get('rows',[])]:
                    if b['id'].endswith(':'+action):
                        event=self.store.decode({'id':event_id,'text':b['title'],'context_id':row['wamid']})
                        self.store.apply(event)
                        return event
            self.fail('Missing action '+action)
        self.store.apply({'id':'begin','text':'hello'})
        click('lang_en','en'); click('options','explore'); click('design','design')
        self.assertEqual(self.store.get('state')['stage'],'collect_design')
        price=click('price','old-price')
        self.assertEqual(self.store.get('state')['stage'],'service_choice')
        self.assertTrue(self.store.get('state')['rev']>int(price['reply_id'].split(':')[2]))
        self.assertFalse(self.store.apply(price))
        click('faq','questions');click('faq_refund','refund');click('faq_delivery','old-delivery')
        self.assertEqual(self.store.get('state')['last_faq'],'delivery')
        for text in ('STOP','AGENT'):
            self.store.apply({'id':text,'text':text})
            click('price','suppressed-'+text)
            self.assertTrue(self.store.get('state')['suppression'])
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM outbox WHERE status='pending'").fetchone()[0],0)

    def test_decoder_does_not_trust_external_verification(self):
        event={'id':'forged','text':'unknown','context_id':'missing','verified_reply_id':'qf:test:1:price'}
        self.assertNotIn('verified_reply_id',self.store.decode(event))

    def test_maintenance_resume_preserves_journey_and_boundaries(self):
        self.store.apply({'id':'hello','text':'hello'})
        self.store.halt('stopped')
        before=dict(self.store.db.execute('SELECT key,value FROM meta'))
        self.store.resume(self.cfg,self.now+1)
        after=dict(self.store.db.execute('SELECT key,value FROM meta'))
        self.assertEqual({k:v for k,v in before.items() if k!='status'},
                         {k:v for k,v in after.items() if k!='status'})
        self.assertEqual(self.store.get('status'),'running')
        self.assertFalse(self.store.apply({'id':'hello','text':'hello'}))
        for status in ('running','human_takeover','unknown_attempt','expired'):
            self.store.halt(status)
            with self.assertRaises(PreviewError):self.store.resume(self.cfg,self.now+1)
        self.store.halt('stopped')
        with self.assertRaises(PreviewError):self.store.resume(self.cfg,self.now+7201)
        self.queue()
        with self.store.db:self.store.db.execute("UPDATE outbox SET status='unknown' WHERE status='pending'")
        with self.assertRaises(PreviewError):self.store.resume(self.cfg,self.now+1)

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

    def test_media_cta_has_separate_url_and_real_header(self):
        message={"kind":"cta","body":"*Watch the guide* 🎥", "buttons":[],
            "button_text":"Watch video", "url":"https://www.youtube.com/watch?v=742ZIBOSYqs",
            "image_url":"https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg"}
        p=message_payload(self.cfg['recipient'],message)
        self.assertEqual(p['interactive']['type'],'cta_url')
        self.assertEqual(p['interactive']['header']['type'],'image')
        self.assertEqual(p['interactive']['action']['parameters']['url'],message['url'])
        for key,value in [('url','https://evil.example'),('image_url','https://i.ytimg.com.evil.example/photo'),('buttons',[{'title':'Extra','id':'x'}])]:
            with self.assertRaises(PreviewError):message_payload(self.cfg['recipient'],{**message,key:value})

    def test_generated_image_requires_private_media_id(self):
        message={'kind':'image','body':'Process illustration','asset_key':'transfer_options','buttons':[]}
        with self.assertRaises(PreviewError):message_payload(self.cfg['recipient'],message)
        p=message_payload(self.cfg['recipient'],message,{'transfer_options':'123456'})
        self.assertEqual(p['image'],{'id':'123456','caption':'Process illustration'})

    def test_human_request_is_not_a_verified_or_ready_buyer(self):
        result=handoff_summary({'lang':'hi','stage':'human_requested','owner':'human',
            'reason':'arbitrary private text','buying_readiness':'unknown','shown_total':2999})
        self.assertEqual(result['readiness'],'unknown')
        self.assertFalse(result['payment_verified'])
        self.assertNotIn('arbitrary private text',json.dumps(result))

    def test_reset_requires_stopped_run_and_preserves_old_history(self):
        self.store.apply({'id':'old-trigger','text':'FLOW TEST'})
        old_id=self.store.get('state')['run_id']
        with self.assertRaises(PreviewError):self.store.reset(self.cfg,self.now+1)
        self.store.halt('stopped')
        self.store.reset(self.cfg,self.now+2)
        self.store.start(self.cfg,self.now+3,self.now)
        self.assertNotEqual(self.store.get('state')['run_id'],old_id)
        self.assertEqual(self.store.get('input_since'),self.now+2)
        self.assertEqual(self.store.get('deadline'),self.now+7200)
        self.assertFalse(self.store.apply({'id':'old-trigger','text':'FLOW TEST'}))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM outbox WHERE status='cancelled'").fetchone()[0],1)

    def test_reset_cannot_extend_a_short_original_deadline(self):
        with self.store.db:
            self.store.put('deadline', self.now + 600)
        self.store.halt('stopped')
        self.store.reset(self.cfg, self.now + 300)
        self.store.start(self.cfg, self.now + 301, self.now)
        self.assertEqual(self.store.get('deadline'), self.now + 600)

    async def test_stop_after_handoff_does_not_create_attention_note(self):
        self.adapter.record_handoff = AsyncMock()
        self.snapshot['events'] = [{'id':'human-request','text':'talk to agent'},
                                   {'id':'opt-out','text':'STOP'}]
        async def sleep(_): self.store.halt('stopped')
        await run_preview(self.store, self.cfg, self.adapter, sleep=sleep)
        self.assertTrue(self.store.get('state')['suppression'])
        self.adapter.record_handoff.assert_not_awaited()

    async def test_actual_handoff_records_private_context_once(self):
        self.adapter.record_handoff = AsyncMock()
        self.snapshot['events'] = [{'id':'human-request','text':'talk to agent'}]
        sleeps = 0
        async def sleep(_):
            nonlocal sleeps
            sleeps += 1
            if sleeps == 2: self.store.halt('stopped')
        await run_preview(self.store, self.cfg, self.adapter, sleep=sleep)
        self.adapter.record_handoff.assert_awaited_once()
        self.assertEqual(self.adapter.record_handoff.await_args.args[0]['owner'],'human')


if __name__ == "__main__": unittest.main()
