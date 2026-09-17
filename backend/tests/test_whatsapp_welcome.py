"""Welcome delivery checks with mocked sends; no database writes or messages."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services import welcome_service
from app.services.catalogue import wa_welcome_for


class WhatsAppWelcomeTests(unittest.IsolatedAsyncioTestCase):
    async def deliver(self, slug, fail_last=False):
        channel = SimpleNamespace(id="sending-channel")
        client = SimpleNamespace(send_cta_url=AsyncMock())
        responses = [{"messages": [{"id": f"message-{i}"}]} for i in range(3)]
        if fail_last:
            responses[-1] = RuntimeError("provider rejected third card")
        client.send_cta_url.side_effect = responses
        with patch.object(welcome_service, "whatsapp_client_for", return_value=client) as factory, \
             patch.object(welcome_service, "_log_and_broadcast", new_callable=AsyncMock) as log:
            await welcome_service._send_wa_welcome(
                None, None, channel, SimpleNamespace(phone="+919000000000"),
                SimpleNamespace(id="conversation"), SimpleNamespace(slug=slug),
            )
            factory.assert_called_once_with(channel)
        return client.send_cta_url.await_args_list, log.await_args_list

    async def test_carboncraft_sends_approved_three_cards_in_order(self):
        sends, logs = await self.deliver("carboncraft")
        self.assertEqual(len(sends), 3)
        self.assertEqual([c.kwargs["button_text"] for c in sends],
                         ["Watch Order Process", "View all designs", "View AmEx designs"])
        self.assertEqual([c.kwargs["url"] for c in sends], [
            "https://youtu.be/742ZIBOSYqs", "https://carboncraft.in/designs",
            "https://metalexpress.in",
        ])
        self.assertEqual([c.kwargs["body_text"] for c in sends], [
            "*Welcome to CarbonCraft!* 👋\n\nThinking about your own metal card? 💳\n"
            "Watch our step-by-step video to see exactly how to place your order.\n\n"
            "👇 *Tap below to watch the full guide on YouTube.*",
            "Explore *216+ card designs*.\n\nChoose your favourite and order online.",
            "Tap below to browse AmEx designs and order online.",
        ])
        self.assertEqual([c.kwargs["to"] for c in sends], ["919000000000"] * 3)
        self.assertEqual(sends[0].kwargs["header_image_url"],
                         "https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg")
        self.assertEqual(sends[0].kwargs["footer_text"], "CarbonCraft")
        self.assertEqual([c.kwargs["wa_message_id"] for c in logs],
                         ["message-0", "message-1", "message-2"])
        for c in sends:
            self.assertLessEqual(len(c.kwargs["button_text"]), 20)
            self.assertTrue(c.kwargs["header_image_url"].startswith("https://"))

    async def test_metalexpress_keeps_its_two_card_greeting(self):
        sends, logs = await self.deliver("metalexpress")
        cfg = wa_welcome_for("metalexpress")
        self.assertEqual(len(sends), 2)
        self.assertEqual(len(logs), 2)
        self.assertEqual([c.kwargs["body_text"] for c in sends], [cfg.hiw_body, cfg.cat_body])
        self.assertEqual([c.kwargs["url"] for c in sends], [cfg.hiw_url, cfg.cat_url])

    async def test_failed_third_card_is_not_logged_as_sent(self):
        sends, logs = await self.deliver("carboncraft", fail_last=True)
        self.assertEqual(len(sends), 3)
        self.assertEqual([c.kwargs["wa_message_id"] for c in logs], ["message-0", "message-1"])


if __name__ == "__main__":
    unittest.main()
