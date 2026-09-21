"""Interactive replies remain readable without changing ordinary inbound routing."""
import unittest
from app.schemas.message import WhatsAppMessage
from app.services.whatsapp_service import WhatsAppService


class InteractiveInboundTests(unittest.TestCase):
    def parse(self, kind, **payload):
        message = WhatsAppMessage.model_validate({
            "from": "919999999999", "id": "test-inbound", "timestamp": "1790000000",
            "type": kind, **payload,
        })
        return WhatsAppService().parse_incoming_message(message)

    def test_reply_button_preserves_readable_hindi_and_id(self):
        result = self.parse("interactive", interactive={"type": "button_reply",
            "button_reply": {"id": "qf:run:language:hi", "title": "हिन्दी"}})
        self.assertEqual(result["content"], "हिन्दी")
        self.assertEqual(result["reply_id"], "qf:run:language:hi")

    def test_list_reply(self):
        result = self.parse("interactive", interactive={"type": "list_reply",
            "list_reply": {"id": "design", "title": "Choose a design", "description": "Test"}})
        self.assertEqual(result["content"], "Choose a design")
        self.assertEqual(result["reply_id"], "design")

    def test_template_button(self):
        result = self.parse("button", button={"text": "Continue", "payload": "resume"})
        self.assertEqual((result["content"], result["reply_id"]), ("Continue", "resume"))

    def test_unknown_flow_payload_is_not_exposed_or_claimed_understood(self):
        result = self.parse("interactive", interactive={"type": "nfm_reply", "nfm_reply": {"response_json": "private"}})
        self.assertEqual(result["content"], "[Interactive reply: needs review]")
        self.assertIsNone(result["reply_id"])

    def test_malformed_reply_values_keep_message_visible(self):
        for reply in (None, [], "bad", {"title": 42}, {"title": "   "}):
            with self.subTest(reply=reply):
                result = self.parse("interactive", interactive={"type": "button_reply", "button_reply": reply})
                self.assertEqual(result["content"], "[Interactive reply: needs review]")

    def test_text_unchanged(self):
        result = self.parse("text", text={"body": "price kya hai"})
        self.assertEqual(result["content"], "price kya hai")
        self.assertIsNone(result["reply_id"])

    def test_malformed_optional_object_does_not_reject_webhook_message(self):
        for value in ("unknown", [], 42):
            self.assertEqual(self.parse("interactive", interactive=value)["content"],
                             "[Interactive reply: needs review]")

    def test_audio_remains_audio(self):
        result = self.parse("audio", audio={"id": "media", "mime_type": "audio/ogg"})
        self.assertEqual(result["content"], "[Audio message]")
        self.assertEqual(result["media_id"], "media")

    def test_reply_context_survives_schema(self):
        message = WhatsAppMessage.model_validate({"from": "919999999999", "id": "test",
            "timestamp": "1790000000", "type": "interactive", "context": {"id": "sent-menu"},
            "interactive": {"type": "button_reply", "button_reply": {"id": "en", "title": "English"}}})
        self.assertEqual(message.context.id, "sent-menu")


if __name__ == "__main__":
    unittest.main()
