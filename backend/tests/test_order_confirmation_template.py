"""Isolated confirmation contract checks; every WhatsApp call is mocked."""

import unittest
from decimal import Decimal

import httpx
from tenacity import Future, RetryError
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.integrations.whatsapp_client import WhatsAppAPIError
from app.services.notification_service import NotificationService


class OrderConfirmationTemplateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = SimpleNamespace(
            send_template_message=AsyncMock(return_value={"messages": [{"id": "wamid.test"}]}),
            send_text_message=AsyncMock(),
        )
        self.service = NotificationService.__new__(NotificationService)
        self.service.whatsapp = self.client
        self.service._save_outbound_message = AsyncMock()
        self.args = dict(
            phone="+91 8149804558", customer_name="Test buyer", order_number="CC-TEST-0001",
            product_name="Sugar Daddy", amount=Decimal("2400"), payment_type="advance",
            card_link_token="signed-card-link-token",
        )

    async def test_carboncraft_matches_approved_template_and_logs_actual_fields(self):
        db = object()
        self.assertTrue(await self.service.send_order_confirmation(**self.args, db=db, brand_id="cc"))
        self.client.send_template_message.assert_awaited_once_with(
            to="918149804558", template_name="order_confirm_details_v2", language_code="en",
            components=[{"type": "body", "parameters": [
                {"type": "text", "text": "Test buyer"},
                {"type": "text", "text": "CC-TEST-0001"},
                {"type": "text", "text": "Sugar Daddy"},
                {"type": "text", "text": "₹2,400"},
            ]}, {"type": "button", "sub_type": "url", "index": "0",
                 "parameters": [{"type": "text", "text": "signed-card-link-token"}]}],
        )
        logged = self.service._save_outbound_message.await_args.kwargs
        self.assertEqual(logged["whatsapp_message_id"], "wamid.test")
        self.assertEqual(logged["brand_id"], "cc")
        for field in ("CC-TEST-0001", "Sugar Daddy", "₹2,400", "[Template: order_confirm_details_v2]"):
            self.assertIn(field, logged["content"])
        self.client.send_text_message.assert_not_awaited()

    async def test_uae_advance_template_and_inbox_preserve_aed(self):
        args={**self.args,"phone":"+971501234567","amount":Decimal("49"),"currency":"AED"}
        self.assertTrue(await self.service.send_order_confirmation(**args,db=object(),brand_id="cc"))
        call=self.client.send_template_message.await_args.kwargs
        self.assertEqual(call["to"],"971501234567")
        self.assertEqual(call["components"][0]["parameters"][3]["text"],"AED 49.00")
        logged=self.service._save_outbound_message.await_args.kwargs["content"]
        self.assertIn("AED 49.00",logged)
        self.assertNotIn("₹",logged)
        self.assertNotIn("COD",logged)
        self.client.send_text_message.assert_not_awaited()

    async def test_metalexpress_keeps_its_language_payload_and_sending_client(self):
        brand_client = SimpleNamespace(send_template_message=AsyncMock(
            return_value={"messages": [{"id": "wamid.mx"}]},
        ))
        self.assertTrue(await self.service.send_order_confirmation(
            **{key: value for key, value in self.args.items() if key != "card_link_token"},
            brand_slug="metalexpress", client=brand_client,
        ))
        call = brand_client.send_template_message.await_args.kwargs
        self.assertEqual(call["template_name"], "order_confirm")
        self.assertEqual(call["language_code"], "en")
        self.assertEqual([p["text"] for p in call["components"][0]["parameters"]],
                         ["Test buyer", "CC-TEST-0001", "Sugar Daddy", "₹2,400"])
        self.assertEqual(len(call["components"]), 1)
        self.client.send_template_message.assert_not_awaited()

    async def test_carboncraft_missing_card_link_cannot_send_a_confirmation_without_details(self):
        for token in (None, "", "   "):
            with self.subTest(token=token):
                args = {**self.args, "card_link_token": token}
                self.assertIs(await self.service.send_order_confirmation(**args, db=object()), False)
        self.client.send_template_message.assert_not_awaited()
        self.client.send_text_message.assert_not_awaited()
        self.service._save_outbound_message.assert_not_awaited()

    async def test_rejection_never_falls_back_to_text_or_logs_success(self):
        for code in (132000, 132001, 131047):
            with self.subTest(code=code):
                self.client.send_template_message.side_effect = WhatsAppAPIError("Rejected", code)
                self.assertFalse(await self.service.send_order_confirmation(**self.args, db=object()))
        self.client.send_text_message.assert_not_awaited()
        self.service._save_outbound_message.assert_not_awaited()

    async def test_transport_timeout_and_wrapped_timeout_are_uncertain(self):
        timeout = httpx.ReadTimeout("Response lost")
        future = Future(3)
        future.set_exception(timeout)
        for error in (timeout, RetryError(future)):
            with self.subTest(error=type(error).__name__):
                self.client.send_template_message.side_effect = error
                self.assertIsNone(await self.service.send_order_confirmation(**self.args))
        self.client.send_text_message.assert_not_awaited()

    async def test_wrapped_definitive_api_rejection_remains_failure(self):
        future = Future(3)
        future.set_exception(WhatsAppAPIError("Rejected", 132000))
        self.client.send_template_message.side_effect = RetryError(future)
        self.assertIs(await self.service.send_order_confirmation(**self.args), False)

    async def test_missing_provider_message_id_is_not_success(self):
        for response in (None, {}, {"messages": []}, {"messages": [{}]}):
            with self.subTest(response=response):
                self.client.send_template_message.return_value = response
                self.assertFalse(await self.service.send_order_confirmation(**self.args, db=object()))
        self.service._save_outbound_message.assert_not_awaited()
        self.client.send_text_message.assert_not_awaited()

    async def test_names_and_recipients_cover_payment_first_and_international_buyers(self):
        for phone, expected in (("8149804558", "918149804558"),
                                ("08149804558", "918149804558"),
                                ("+39 329 497 1821", "393294971821")):
            for name in (None, "  ", " Customer "):
                with self.subTest(phone=phone, name=name):
                    args = {**self.args, "phone": phone, "customer_name": name, "product_name": ""}
                    self.assertTrue(await self.service.send_order_confirmation(**args))
                    sent = self.client.send_template_message.await_args.kwargs
                    self.assertEqual(sent["to"], expected)
                    self.assertEqual(sent["components"][0]["parameters"][0]["text"], "there")
                    self.assertEqual(sent["components"][0]["parameters"][2]["text"], "Metal Card")

    async def test_delivery_tracking_registered_before_inbox_logging(self):
        events = []

        async def register(payment_id, message_id):
            events.append((payment_id, message_id))

        async def log(**kwargs):
            self.assertEqual(events, [("order_provider", "wamid.test")])

        self.service._save_outbound_message.side_effect = log
        with patch("app.services.order_confirmation_delivery.register_confirmation_message", new=register):
            self.assertTrue(await self.service.send_order_confirmation(
                **self.args, db=object(), confirmation_payment_id="order_provider",
            ))
        self.service._save_outbound_message.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
