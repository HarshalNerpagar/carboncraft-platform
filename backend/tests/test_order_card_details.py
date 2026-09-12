"""Isolated notification regressions; no database, network or real WhatsApp sends.

Run with: python -m unittest discover -s tests -p test_order_card_details.py
"""

import unittest
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from arq import Retry

from app.api.website import orders as api
from app.integrations.whatsapp_client import WhatsAppAPIError
from app.models.order import OrderStatus, PaymentStatus, ServiceType
from app.queue.tasks import send_card_details_request_task


def order(**overrides):
    values = dict(
        id=uuid4(), brand_id=uuid4(), customer_id=uuid4(), order_number="CC-TEST-9999",
        shipping_phone="9000000000", shipping_name="Test buyer",
        service_type=ServiceType.DIY, card_details_submitted_at=None,
        status=OrderStatus.CONFIRMED, payment_status=PaymentStatus.ADVANCE_PAID,
        advance_paid=Decimal("1000"), balance_paid=Decimal("0"),
    )
    return SimpleNamespace(**(values | overrides))


def result(value):
    return SimpleNamespace(scalar_one_or_none=lambda: value)


class EligibilityTests(unittest.TestCase):
    def test_paid_missing_details_eligible(self):
        self.assertTrue(api.needs_card_details_request(order()))
        self.assertTrue(api.needs_card_details_request(order(payment_status=PaymentStatus.COD)))

    def test_carboncraft_combined_template_excludes_every_separate_reminder(self):
        for service in (ServiceType.DIY, ServiceType.FULL_SERVICE):
            self.assertFalse(api.needs_card_details_request(order(service_type=service), brand_slug="carboncraft"))
        self.assertTrue(api.needs_card_details_request(order(), brand_slug="metalexpress"))
        self.assertFalse(api.needs_card_details_request(order(service_type=ServiceType.FULL_SERVICE), brand_slug="metalexpress"))

    def test_unpaid_completed_and_fulfilment_orders_excluded(self):
        cases = [
            {"payment_status": PaymentStatus.PENDING},
            {"payment_status": PaymentStatus.REFUNDED},
            {"payment_status": PaymentStatus.COD, "advance_paid": Decimal("0")},
            {"advance_paid": Decimal("0")},
            {"card_details_submitted_at": datetime.now()},
        ]
        cases += [{"status": value} for value in (
            OrderStatus.IN_PRODUCTION, OrderStatus.QUALITY_CHECK, OrderStatus.READY_TO_SHIP,
            OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED, OrderStatus.REFUNDED,
        )]
        for values in cases:
            with self.subTest(values=values):
                self.assertFalse(api.needs_card_details_request(order(**values)))


class SendTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.order = order()
        self.db = SimpleNamespace(execute=AsyncMock(side_effect=[
            result(SimpleNamespace(slug="carboncraft")),
            result(SimpleNamespace(name="Test buyer", phone="9000000000")),
        ]))
        self.redis = SimpleNamespace(set=AsyncMock(return_value=True), eval=AsyncMock(), aclose=AsyncMock())
        self.client = SimpleNamespace(send_template_message=AsyncMock(return_value={"messages": [{"id": "wamid.test"}]}))
        self.log = AsyncMock()
        self.patches = [
            patch.dict(api.CARD_DETAILS_TEMPLATES, {"carboncraft": "card_details_request_v3"}),
            patch("app.services.order_confirmation_delivery.register_card_details_message", new_callable=AsyncMock),
            patch.object(api, "get_brand_whatsapp_channel", AsyncMock(return_value=object())),
            patch.object(api, "whatsapp_client_for", return_value=self.client),
            patch("redis.asyncio.from_url", return_value=self.redis),
            patch("app.services.whatsapp_service.WhatsAppService.log_outbound_message", self.log),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    async def test_template_parameters_and_actual_crm_name(self):
        self.assertTrue(await api.send_card_details_link(self.db, self.order))
        args = self.client.send_template_message.call_args.kwargs
        self.assertEqual(args["template_name"], "card_details_request_v3")
        self.assertEqual(args["language_code"], "en")
        self.assertEqual([p["text"] for p in args["components"][0]["parameters"]], ["Test buyer", self.order.order_number])
        token = args["components"][1]["parameters"][0]["text"]
        self.assertEqual(api._resolve_card_link_token(token), str(self.order.id))
        self.assertIn("[Template: card_details_request_v3]", self.log.call_args.kwargs["content"])
        self.assertEqual(self.log.call_args.kwargs["whatsapp_message_id"], "wamid.test")
        self.redis.eval.assert_not_awaited()

    async def test_rejection_releases_owned_claim_and_reports_failure(self):
        self.client.send_template_message.side_effect = WhatsAppAPIError("Meta rejected", error_code=132000)
        self.assertFalse(await api.send_card_details_link(self.db, self.order))
        self.redis.eval.assert_awaited_once()
        args = self.redis.eval.call_args.args
        self.assertEqual(args[2], f"cc:cardreq:sent:{self.order.id}")
        self.assertEqual(args[3], self.redis.set.call_args.args[1])
        self.log.assert_not_awaited()

    async def test_missing_message_id_is_failure(self):
        self.client.send_template_message.return_value = {"messages": []}
        self.assertFalse(await api.send_card_details_link(self.db, self.order))
        self.redis.eval.assert_awaited_once()
        self.log.assert_not_awaited()

    async def test_duplicate_does_not_send(self):
        self.redis.set.return_value = False
        self.assertFalse(await api.send_card_details_link(self.db, self.order))
        self.client.send_template_message.assert_not_awaited()

    async def test_failed_forced_send_does_not_release_another_claim(self):
        self.redis.set.return_value = False
        self.client.send_template_message.side_effect = WhatsAppAPIError("Meta rejected", error_code=132000)
        self.assertFalse(await api.send_card_details_link(self.db, self.order, force=True))
        self.redis.eval.assert_not_awaited()

    async def test_queue_mode_propagates_error_after_releasing_claim(self):
        self.client.send_template_message.side_effect = WhatsAppAPIError("Meta rejected", error_code=132000)
        with self.assertRaisesRegex(WhatsAppAPIError, "Meta rejected"):
            await api.send_card_details_link(self.db, self.order, raise_on_failure=True)
        self.redis.eval.assert_awaited_once()

    async def test_uncertain_transport_failure_retains_claim_without_retry(self):
        self.client.send_template_message.side_effect = TimeoutError("Response lost")
        self.assertFalse(await api.send_card_details_link(self.db, self.order, raise_on_failure=True))
        self.redis.eval.assert_not_awaited()
        self.log.assert_not_awaited()

    async def test_placeholder_customer_name_is_not_sent(self):
        self.db.execute.side_effect = [
            result(SimpleNamespace(slug="carboncraft")),
            result(SimpleNamespace(name="Customer", phone="9000000000")),
        ]
        await api.send_card_details_link(self.db, self.order)
        args = self.client.send_template_message.call_args.kwargs
        self.assertEqual(args["components"][0]["parameters"][0]["text"], "there")

    async def test_unrecognised_template_override_cannot_send(self):
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            await api.send_card_details_link(self.db, self.order, template_name="arbitrary_template")
        self.client.send_template_message.assert_not_awaited()
        self.redis.set.assert_not_awaited()


class ConfirmationRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_brand_channel_never_falls_back_to_another_number(self):
        @asynccontextmanager
        async def session():
            yield object()

        with patch.object(api, "async_session_maker", session), \
             patch.object(api, "claim_order_confirmation", AsyncMock(return_value=True)), \
             patch.object(api, "release_order_confirmation", AsyncMock()) as release, \
             patch.object(api, "get_brand_whatsapp_channel", AsyncMock(return_value=None)), \
             patch.object(api, "whatsapp_client_for") as client, \
             patch.object(api.notification_service, "send_order_confirmation", AsyncMock()) as send, \
             patch.object(api.email_service, "send_order_confirmation_email", AsyncMock()) as email:
            await api._send_order_confirmation_notification(
                phone="9000000000", customer_name="Test", order_number="CC-TEST-9999",
                product_name="Test design", amount=Decimal("1000"), payment_type="advance",
                estimated_delivery="soon", brand_id=uuid4(), brand_name="CarbonCraft",
                brand_color="#000", brand_slug="carboncraft", email="test@example.com",
                razorpay_order_id="order_test",
            )
        client.assert_not_called()
        send.assert_not_awaited()
        email.assert_awaited_once()
        release.assert_awaited_once_with("order_test")

    async def call_confirmation(self, o, *, found=True, slug="carboncraft"):
        db = SimpleNamespace(execute=AsyncMock(return_value=result(o if found else None)))

        @asynccontextmanager
        async def session():
            yield db

        with patch.object(api, "async_session_maker", session), \
             patch.object(api, "claim_order_confirmation", AsyncMock(return_value=True)), \
             patch.object(api, "release_order_confirmation", AsyncMock()) as release, \
             patch.object(api, "get_brand_whatsapp_channel", AsyncMock(return_value=object())), \
             patch.object(api, "whatsapp_client_for", return_value=object()), \
             patch.object(api.notification_service, "send_order_confirmation", AsyncMock(return_value=True)) as send:
            await api._send_order_confirmation_notification(
                phone="9000000000", customer_name="Test", order_number=o.order_number,
                product_name="Test design", amount=Decimal("1000"), payment_type="advance",
                estimated_delivery="soon", brand_id=o.brand_id, brand_name="Test brand",
                brand_color="#000", brand_slug=slug, email=None, razorpay_order_id="order_test",
            )
        return db, send, release

    async def test_carboncraft_resolves_own_brand_order_and_passes_signed_details_link(self):
        o = order()
        db, send, release = await self.call_confirmation(o)
        send.assert_awaited_once()
        sent = send.await_args.kwargs
        self.assertEqual(api._resolve_card_link_token(sent["card_link_token"]), str(o.id))
        self.assertEqual(sent["confirmation_payment_id"], "order_test")
        self.assertEqual(sent["brand_id"], o.brand_id)
        query = db.execute.await_args.args[0]
        compiled = query.compile()
        self.assertIn("orders.brand_id =", str(compiled))
        self.assertIn("orders.order_number =", str(compiled))
        self.assertIn(o.brand_id, compiled.params.values())
        self.assertIn(o.order_number, compiled.params.values())
        release.assert_not_awaited()

    async def test_missing_order_cannot_generate_or_send_combined_confirmation(self):
        _, send, release = await self.call_confirmation(order(), found=False)
        send.assert_not_awaited()
        release.assert_awaited_once_with("order_test")

    async def test_metalexpress_confirmation_does_not_require_card_link_lookup(self):
        db, send, release = await self.call_confirmation(order(), found=False, slug="metalexpress")
        db.execute.assert_not_awaited()
        send.assert_awaited_once()
        self.assertIsNone(send.await_args.kwargs.get("card_link_token"))
        release.assert_not_awaited()

    async def test_known_confirmation_failure_releases_but_uncertain_result_retains_claim(self):
        o = order()
        db = SimpleNamespace(execute=AsyncMock(return_value=result(o)))

        @asynccontextmanager
        async def session():
            yield db

        for outcome in (False, None, True):
            with self.subTest(outcome=outcome), \
                 patch.object(api, "async_session_maker", session), \
                 patch.object(api, "claim_order_confirmation", AsyncMock(return_value=True)), \
                 patch.object(api, "release_order_confirmation", AsyncMock()) as release, \
                 patch.object(api, "get_brand_whatsapp_channel", AsyncMock(return_value=object())), \
                 patch.object(api, "whatsapp_client_for", return_value=object()), \
                 patch.object(api.notification_service, "send_order_confirmation", AsyncMock(return_value=outcome)):
                await api._send_order_confirmation_notification(
                    phone="9000000000", customer_name="Test", order_number="CC-TEST-9999",
                    product_name="Test design", amount=Decimal("1000"), payment_type="advance",
                    estimated_delivery="soon", brand_id=o.brand_id, brand_name="CarbonCraft",
                    brand_color="#000", brand_slug="carboncraft", email=None,
                    razorpay_order_id="order_test",
                )
                if outcome is False:
                    release.assert_awaited_once_with("order_test")
                else:
                    release.assert_not_awaited()


class QueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_schedule_uses_common_delay_and_order_job_id(self):
        o = order()
        with patch("app.queue.client.enqueue", new_callable=AsyncMock) as enqueue:
            self.assertTrue(await api.schedule_card_details_request(o))
        enqueue.assert_awaited_once_with(
            "send_card_details_request_task", str(o.id),
            _defer_by=api.settings.card_details_request_delay_seconds, _job_id=f"cardreq:{o.id}",
        )

    async def test_no_schedule_when_unpaid(self):
        with patch("app.queue.client.enqueue", new_callable=AsyncMock) as enqueue:
            self.assertFalse(await api.schedule_card_details_request(order(payment_status=PaymentStatus.PENDING)))
        enqueue.assert_not_awaited()

    async def run_job(self, o, *, attempt=1, error=None, brand_slug="metalexpress"):
        db = SimpleNamespace(execute=AsyncMock(side_effect=[result(o), result(brand_slug)]))

        @asynccontextmanager
        async def session():
            yield db

        send = AsyncMock(side_effect=error)
        with patch("app.core.database.async_session_maker", session), patch.object(api, "send_card_details_link", send):
            await send_card_details_request_task({"job_try": attempt}, str(o.id))
        return send

    async def test_old_carboncraft_queued_job_is_skipped_after_combined_confirmation_rollout(self):
        for service in (ServiceType.DIY, ServiceType.FULL_SERVICE):
            send = await self.run_job(order(service_type=service), brand_slug="carboncraft")
            send.assert_not_awaited()

    async def test_carboncraft_combined_template_never_schedules_second_message(self):
        with patch("app.queue.client.enqueue", new_callable=AsyncMock) as enqueue:
            self.assertFalse(await api.schedule_card_details_request(order(), brand_slug="carboncraft"))
        enqueue.assert_not_awaited()

    async def test_worker_rechecks_completion_after_enqueue(self):
        send = await self.run_job(order(card_details_submitted_at=datetime.now()))
        send.assert_not_awaited()

    async def test_worker_requests_bounded_retry_on_send_failure(self):
        with self.assertRaises(Retry):
            await self.run_job(order(), error=RuntimeError("Meta rejected"))
        with self.assertRaisesRegex(RuntimeError, "Meta rejected"):
            await self.run_job(order(), attempt=3, error=RuntimeError("Meta rejected"))


if __name__ == "__main__":
    unittest.main()
