"""Verify the real sequence transport never retries an ambiguous HTTP send."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import httpx
import importlib
module = importlib.import_module("app.integrations.whatsapp_client")


class GreetingTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_submits_exactly_one_http_request(self):
        post=AsyncMock(side_effect=httpx.ReadTimeout("Provider may have accepted"))
        context=AsyncMock()
        context.__aenter__.return_value=SimpleNamespace(post=post)
        client=module.WhatsAppClient(phone_number_id="test",access_token="test-only")
        with patch.object(module,"pooled_client",return_value=context):
            with self.assertRaises(httpx.ReadTimeout):
                await client.send_cta_url_once(to="918149804558",body_text="Test",
                    button_text="Watch Order Process",url="https://youtu.be/742ZIBOSYqs")
        post.assert_awaited_once()

    async def test_existing_sender_delegates_same_payload(self):
        client=module.WhatsAppClient(phone_number_id="test",access_token="test-only")
        client.send_cta_url_once=AsyncMock(return_value={"messages":[{"id":"test"}]})
        args=dict(to="918149804558",body_text="Test",button_text="Watch Order Process",
                  url="https://youtu.be/742ZIBOSYqs",header_image_url=None,footer_text=None)
        result=await client.send_cta_url(**args)
        client.send_cta_url_once.assert_awaited_once_with(**args)
        self.assertEqual(result["messages"][0]["id"],"test")


if __name__=="__main__":unittest.main()
