"""Isolated sequence checks; all sends, queues and DB operations are mocked."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from arq import Retry
from app.models.conversation import ConversationChannel
from app.services import greeting_sequence as seq
from app.services import greeting_click_tracking as tracking


class GreetingSequenceTests(unittest.IsolatedAsyncioTestCase):
    def setup_objects(self):
        brand=NS(id=uuid4(),slug="carboncraft")
        channel=NS(id=uuid4(),brand_id=brand.id,is_active=True,greeting_enabled=True,
                   channel_type=ConversationChannel.WHATSAPP,phone_number_id="905436155992099")
        customer=NS(id=uuid4(),phone="+918149804558")
        conv=NS(id=uuid4(),channel_id=channel.id,customer_id=customer.id,brand_id=brand.id,
                assigned_to_id=None,last_agent_reply_at=None,
                last_customer_message_at=datetime.now(timezone.utc),last_greeted_at=datetime.now(timezone.utc))
        return channel,customer,conv,brand

    async def test_followup_reserved_before_video_and_no_designs_sent_immediately(self):
        pool=NS(set=AsyncMock(return_value=True),enqueue_job=AsyncMock(return_value=object()))
        async def send(**kwargs):
            pool.enqueue_job.assert_awaited_once()
            self.assertIn("/greeting-links/",kwargs["url"])
            self.assertEqual(kwargs["button_text"],"Watch Order Process")
            return {"messages":[{"id":"wamid.video"}]}
        client=NS(send_cta_url_once=AsyncMock(side_effect=send))
        with patch.object(seq,"get_arq_pool",AsyncMock(return_value=pool)), \
             patch.object(seq,"whatsapp_client_for",return_value=client), \
             patch.object(seq,"record_greeting_sent",AsyncMock()), \
             patch("app.services.welcome_service._log_and_broadcast",AsyncMock()):
            state=await seq.start_sequence(None,None,*self.setup_objects(),preview=True)
        self.assertEqual(state["video_wamid"],"wamid.video")
        self.assertEqual(client.send_cta_url_once.await_count,1)
        args=pool.enqueue_job.await_args
        self.assertEqual(args.args[0],"send_greeting_designs_task")
        self.assertGreater((args.kwargs["_defer_until"]-datetime.now(timezone.utc)).total_seconds(),295)

    async def test_reservation_failure_prevents_video(self):
        pool=NS(set=AsyncMock(return_value=True),enqueue_job=AsyncMock(side_effect=ConnectionError("queue offline")))
        factory=NS(send_cta_url_once=AsyncMock())
        with patch.object(seq,"get_arq_pool",AsyncMock(return_value=pool)),patch.object(seq,"whatsapp_client_for",return_value=factory):
            with self.assertRaises(ConnectionError):
                await seq.start_sequence(None,None,*self.setup_objects(),preview=True)
        factory.send_cta_url_once.assert_not_awaited()

    async def test_preview_is_owner_only_and_closed_window_cannot_send(self):
        for wrong_phone in (True,False):
            channel,customer,conv,brand=self.setup_objects()
            if wrong_phone:
                customer.phone="+919000000000"
            else:
                conv.last_customer_message_at-=timedelta(hours=25)
            with patch.object(seq,"get_arq_pool",AsyncMock()) as pool:
                with self.assertRaises(AssertionError):
                    await seq.start_sequence(None,None,channel,customer,conv,brand,preview=True)
                pool.assert_not_awaited()

    async def test_duplicate_start_does_not_send(self):
        pool=NS(set=AsyncMock(return_value=False),enqueue_job=AsyncMock())
        with patch.object(seq,"get_arq_pool",AsyncMock(return_value=pool)), \
             patch.object(seq,"whatsapp_client_for") as factory:
            self.assertIsNone(await seq.start_sequence(None,None,*self.setup_objects(),preview=True))
        factory.assert_not_called()
        pool.enqueue_job.assert_not_awaited()

    async def test_early_job_waits_full_five_minutes_from_acceptance(self):
        state={"status":"waiting","video_accepted_at":datetime.now(timezone.utc).isoformat()}
        pool=NS(get=AsyncMock(return_value=json.dumps(state)))
        with self.assertRaises(Retry):
            await seq.send_greeting_designs_task({"redis":pool},str(uuid4()))

    async def test_unknown_acceptance_completed_or_stale_job_cannot_send(self):
        for state in ({"status":"reserved"},{"status":"complete"},
                      {"status":"waiting","video_accepted_at":(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat()}):
            pool=NS(get=AsyncMock(return_value=json.dumps(state)))
            with patch.object(seq,"async_session_maker") as db:
                await seq.send_greeting_designs_task({"redis":pool},str(uuid4()))
                db.assert_not_called()

    async def test_rollout_defaults_off_and_redis_failure_does_not_enable(self):
        for value in (None,b"0"):
            with patch.object(seq,"get_arq_pool",AsyncMock(return_value=NS(get=AsyncMock(return_value=value)))):
                self.assertFalse(await seq.sequence_enabled())
        with patch.object(seq,"get_arq_pool",AsyncMock(side_effect=ConnectionError())):
            self.assertFalse(await seq.sequence_enabled())


if __name__=="__main__": unittest.main()


class GreetingFollowupExecutionTests(unittest.IsolatedAsyncioTestCase):
    """Execute the due-job branch with realistic outbound rows and atomic claims."""

    async def run_followup(self, *, existing=(), claimed=(), guard=None, preview=False, after_first=None):
        from app.models.conversation import ConversationStatus
        from app.models import Conversation, Channel, Customer, Brand, Message
        from app.models.customer_pilot import PilotSession
        from app.models.qualification import QualificationSession
        from unittest.mock import MagicMock

        channel, customer, conv, brand = GreetingSequenceTests().setup_objects()
        conv.status = ConversationStatus.WAITING
        accepted = datetime.now(timezone.utc)-timedelta(seconds=305)
        conv.last_customer_message_at = accepted-timedelta(seconds=2)
        source_inbound = conv.last_customer_message_at
        flags = dict(pilot=False, legacy=None, progressed=False, video_failed=False)
        def apply_guard(value):
            if value == "closed_window": conv.last_customer_message_at -= timedelta(hours=25)
            elif value == "closed_conversation": conv.status = ConversationStatus.CLOSED
            elif value == "wrong_channel": conv.channel_id = uuid4()
            elif value == "wrong_brand": conv.brand_id = uuid4()
            elif value == "disabled_channel": channel.is_active = False
            elif value == "wrong_preview": customer.phone = "+919000000000"
            elif value == "mira": flags['pilot'] = True
            elif value == "assigned": conv.assigned_to_id = uuid4()
            elif value == "escalated": conv.status = ConversationStatus.ESCALATED
            elif value == "human_replied": conv.last_agent_reply_at = datetime.now(timezone.utc)
            elif value == "new_inbound": conv.last_customer_message_at = datetime.now(timezone.utc)
            elif value == "delayed_inbound": flags['progressed'] = True
            elif value == "stop": flags['legacy'] = NS(status="stopped",state={})
            elif value == "legacy_human": flags['legacy'] = NS(status="active",state={"owner":"human"})
            elif value == "legacy_suppressed": flags['legacy'] = NS(status="active",state={"suppression":"optout"})
            elif value == "failed_video": flags['video_failed'] = True
        apply_guard(guard)
        run_id = str(uuid4())
        state = dict(run_id=run_id, status="waiting", preview=preview,
                     conversation_id=str(conv.id), channel_id=str(channel.id),
                     customer_id=str(customer.id), brand_id=str(brand.id),
                     created_at=(accepted-timedelta(seconds=1)).isoformat(),
                     source_inbound_at=source_inbound.isoformat(),video_accepted_at=accepted.isoformat(),
                     video_wamid="wamid.video")
        keys = {f"{seq.PREFIX}{run_id}:{part}" for part in claimed}
        async def atomic_set(key, value, **kwargs):
            if kwargs.get("nx"):
                if key in keys:
                    return False
                keys.add(key)
            return True
        pool = NS(get=AsyncMock(return_value=json.dumps(state)), set=AsyncMock(side_effect=atomic_set))
        video_result = NS(scalar_one_or_none=lambda: NS(delivery_status="failed" if flags['video_failed'] else "delivered"))
        existing_result = NS(scalars=lambda: NS(all=lambda: list(existing)))
        async def scalar(stmt):
            entity = stmt.column_descriptions[0]['entity']
            if entity is Conversation:
                self.assertIsNotNone(stmt._for_update_arg)
                self.assertTrue(stmt.get_execution_options()['populate_existing'])
                db.locked = True
                return conv
            if entity is PilotSession: return uuid4() if flags['pilot'] else None
            if entity is QualificationSession: return flags['legacy']
            if entity is Message: return uuid4() if flags['progressed'] else None
            raise AssertionError("unexpected query")
        async def get(entity, identity, **kwargs):
            self.assertTrue(kwargs['populate_existing'])
            return {Channel:channel,Customer:customer,Brand:brand}[entity]
        async def commit(): db.locked = False
        db = NS(get=AsyncMock(side_effect=get), scalar=AsyncMock(side_effect=scalar),
                commit=AsyncMock(side_effect=commit),locked=False,
                execute=AsyncMock(side_effect=[video_result, existing_result, video_result, existing_result]))
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=db)
        context.__aexit__ = AsyncMock(return_value=False)
        sent_ids = iter(["wamid.designs","wamid.amex"])
        async def send(**kwargs):
            self.assertTrue(db.locked, "recipient lock must cover provider call")
            return {"messages":[{"id":next(sent_ids)}]}
        async def log(*args, **kwargs):
            await db.commit()
            apply_guard(after_first)
        client = NS(send_cta_url_once=AsyncMock(side_effect=send))
        with patch.object(seq, "async_session_maker", return_value=context), \
             patch.object(seq, "sequence_enabled", AsyncMock(return_value=True)), \
             patch.object(seq, "record_greeting_sent", AsyncMock()) as recorded, \
             patch.object(seq, "whatsapp_client_for", return_value=client), \
             patch("app.services.welcome_service._log_and_broadcast", AsyncMock(side_effect=log)) as logged:
            await seq.send_greeting_designs_task({"redis": pool}, run_id)
        self.assertEqual(recorded.await_count, client.send_cta_url_once.await_count)
        for sent, saved, event in zip(client.send_cta_url_once.await_args_list, logged.await_args_list, recorded.await_args_list):
            link = tracking.verify_token(tracking.token_from_url(sent.kwargs["url"]))
            self.assertEqual(link.run_id, run_id.replace("-", ""))
            self.assertEqual(link.preview, state["preview"])
            self.assertIn(f"[Greeting sequence: {run_id}; {link.kind}]", saved.args[4])
            self.assertEqual(event.args[0], tracking.token_from_url(sent.kwargs["url"]))
            self.assertEqual(event.kwargs["message_id"], saved.kwargs["wa_message_id"])
        return client, logged, pool

    async def test_failed_prior_catalogue_does_not_suppress_either_card(self):
        cfg = seq.wa_welcome_for("carboncraft")
        existing = [NS(content=cfg.cat_url, delivery_status="failed")]
        client, logged, pool = await self.run_followup(existing=existing)
        self.assertEqual(client.send_cta_url_once.await_count, 2)
        urls = [call.kwargs["url"] for call in client.send_cta_url_once.await_args_list]
        self.assertEqual([tracking.verify_token(tracking.token_from_url(url)).destination_url for url in urls], [cfg.cat_url, cfg.extra_cards[0].url])
        self.assertEqual(logged.await_count, 2)
        self.assertTrue(all(call.kwargs["to"] == seq.OWNER_PHONE
                            for call in client.send_cta_url_once.await_args_list))
        self.assertEqual(json.loads(pool.set.await_args.args[1])["status"], "complete")

    async def test_delivered_prior_catalogue_only_suppresses_that_card(self):
        cfg = seq.wa_welcome_for("carboncraft")
        existing = [NS(content=cfg.cat_url, delivery_status="delivered")]
        client, logged, _ = await self.run_followup(existing=existing)
        self.assertEqual(client.send_cta_url_once.await_count, 1)
        self.assertEqual(tracking.verify_token(tracking.token_from_url(client.send_cta_url_once.await_args.kwargs["url"])).destination_url, cfg.extra_cards[0].url)
        self.assertEqual(logged.await_count, 1)

    async def test_delivered_tracked_catalogue_suppresses_only_matching_destination(self):
        from app.models import SenderType
        prior = uuid4()
        url = tracking.create_tracking_url(run_id=prior, kind="designs")
        existing = [NS(content=f"{url}\n[Greeting sequence: {prior}; designs]",
                       delivery_status="delivered", sender_type=SenderType.AGENT,
                       whatsapp_message_id="wamid.prior")]
        client, logged, _ = await self.run_followup(existing=existing)
        self.assertEqual(client.send_cta_url_once.await_count, 1)
        link = tracking.verify_token(tracking.token_from_url(client.send_cta_url_once.await_args.kwargs["url"]))
        self.assertEqual(link.kind, "amex")

    async def test_attempt_claims_prevent_resend_when_job_is_replayed(self):
        client, logged, _ = await self.run_followup(claimed=("designs", "amex"))
        client.send_cta_url_once.assert_not_awaited()
        logged.assert_not_awaited()

    async def test_completed_first_card_claim_does_not_block_remaining_card(self):
        cfg = seq.wa_welcome_for("carboncraft")
        client, logged, _ = await self.run_followup(claimed=("designs",))
        self.assertEqual(client.send_cta_url_once.await_count, 1)
        self.assertEqual(tracking.verify_token(tracking.token_from_url(client.send_cta_url_once.await_args.kwargs["url"])).destination_url, cfg.extra_cards[0].url)

    async def test_closed_window_closed_conversation_and_changed_channel_never_send(self):
        for guard in ("closed_window", "closed_conversation", "wrong_channel"):
            with self.subTest(guard=guard):
                client, logged, _ = await self.run_followup(guard=guard)
                client.send_cta_url_once.assert_not_awaited()
                logged.assert_not_awaited()

    async def test_pending_catalogue_stops_when_conversation_has_progressed(self):
        guards = {"mira":"mira_session", "assigned":"human_owned", "escalated":"human_owned",
                  "human_replied":"human_replied", "new_inbound":"newer_inbound",
                  "delayed_inbound":"conversation_progressed", "stop":"legacy_suppressed",
                  "legacy_human":"legacy_suppressed", "legacy_suppressed":"legacy_suppressed",
                  "wrong_brand":"scope_changed", "disabled_channel":"scope_changed",
                  "failed_video":"video_failed"}
        for guard, reason in guards.items():
            with self.subTest(guard=guard):
                client, logged, pool = await self.run_followup(guard=guard)
                client.send_cta_url_once.assert_not_awaited()
                logged.assert_not_awaited()
                cancellation = json.loads(pool.set.await_args.args[1])
                self.assertEqual(cancellation['status'], 'cancelled')
                self.assertEqual(cancellation['cancel_reason'], reason)
                self.assertIn('cancelled_at', cancellation)

    async def test_second_card_rechecks_after_first_card_commit(self):
        for guard in ('mira','assigned','human_replied','new_inbound','delayed_inbound','stop','closed_window','disabled_channel'):
            with self.subTest(guard=guard):
                client, logged, pool = await self.run_followup(after_first=guard)
                self.assertEqual(client.send_cta_url_once.await_count,1)
                self.assertEqual(logged.await_count,1)
                self.assertEqual(json.loads(pool.set.await_args.args[1])['status'],'cancelled')

    async def test_founder_preview_keeps_explicit_ownership_exception(self):
        for guard in ('mira','assigned','new_inbound','stop'):
            with self.subTest(guard=guard):
                client, _, _ = await self.run_followup(guard=guard,preview=True)
                self.assertEqual(client.send_cta_url_once.await_count,2)
        for guard in ('closed_window','wrong_preview','wrong_brand','disabled_channel'):
            with self.subTest(guard=guard):
                client, _, _ = await self.run_followup(guard=guard,preview=True)
                client.send_cta_url_once.assert_not_awaited()
