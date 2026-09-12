"""Prepare/test a CarbonCraft video greeting; never changes the live welcome.

--register creates the separate Meta template if missing. --send sends exactly
one preview to the owner's allowlisted number, only after template approval.
--send-session previews the same image/body/button in an open 24-hour window.
Without either flag, inspect status. No orders or greeting settings are changed.
"""

import argparse
import asyncio
import json
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from app.core.config import settings
from app.core.database import async_session_maker
from app.integrations.whatsapp_client import whatsapp_client_for
from app.models import Brand, Channel, Conversation, ConversationChannel, Customer
from app.services.whatsapp_service import WhatsAppService

GRAPH = "https://graph.facebook.com/v21.0"
NAME = "carboncraft_order_video_v2"
LANGUAGE = "en"
VIDEO = "https://youtu.be/742ZIBOSYqs"
IMAGE = "https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg"
BUTTON = "Watch Order Process"
BODY = (
    "*Welcome to CarbonCraft!* 👋\n\n"
    "Thinking about your own metal card? 💳\n"
    "Watch our step-by-step video to see exactly how to place your order.\n\n"
    "👇 *Tap below to watch the full guide on YouTube.*"
)
RECIPIENT = "918149804558"


def checked(response):
    data = response.json()
    if response.is_error:
        error = data.get("error", {})
        raise RuntimeError(json.dumps({"http": response.status_code,
            "code": error.get("code"), "message": error.get("message"),
            "detail": error.get("error_user_msg")}))
    return data


async def main(args):
    async with async_session_maker() as db, httpx.AsyncClient(timeout=45) as http:
        brand = (await db.execute(select(Brand).where(Brand.slug == "carboncraft"))).scalar_one()
        channel = (await db.execute(select(Channel).where(
            Channel.brand_id == brand.id, Channel.is_active.is_(True),
            Channel.channel_type == ConversationChannel.WHATSAPP,
        ))).scalar_one()
        assert channel.phone_number_id == "905436155992099", "Unexpected sender"
        customer = (await db.execute(select(Customer).where(Customer.phone == "8149804558"))).scalar_one()
        conversation = (await db.execute(select(Conversation).where(
            Conversation.customer_id == customer.id, Conversation.channel_id == channel.id,
        ))).scalar_one()
        wa = whatsapp_client_for(channel)
        headers = wa._get_headers()
        management = {"Authorization": f"Bearer {settings.whatsapp_token}"}
        endpoint = f"{GRAPH}/{settings.whatsapp_business_account_id}/message_templates"
        data = checked(await http.get(endpoint, headers=management, params={"name": NAME}))
        matches = [t for t in data.get("data", []) if t["name"] == NAME and t["language"] == LANGUAGE]
        if not matches and args.register:
            app = checked(await http.get(f"{GRAPH}/app", headers=management, params={"fields": "id"}))
            image = await http.get(IMAGE)
            image.raise_for_status()
            assert image.headers.get("content-type", "").startswith("image/jpeg")
            assert 10000 < len(image.content) < 5_000_000
            upload = checked(await http.post(f"{GRAPH}/{app['id']}/uploads", headers=management,
                params={"file_name": "carboncraft-order-guide.jpg", "file_length": len(image.content),
                        "file_type": "image/jpeg"}))
            handle = checked(await http.post(f"{GRAPH}/{upload['id']}",
                headers={"Authorization": f"OAuth {settings.whatsapp_token}", "file_offset": "0",
                         "Content-Type": "application/octet-stream"}, content=image.content))["h"]
            payload = {"name": NAME, "language": LANGUAGE, "category": "MARKETING", "components": [
                {"type": "HEADER", "format": "IMAGE", "example": {"header_handle": [handle]}},
                {"type": "BODY", "text": BODY},
                {"type": "FOOTER", "text": "CarbonCraft"},
                {"type": "BUTTONS", "buttons": [{"type": "URL", "text": BUTTON, "url": VIDEO}]},
            ]}
            result = checked(await http.post(endpoint, headers=management, json=payload))
            print(json.dumps({"name": NAME, **result}), flush=True)
            return
        if not matches:
            print(json.dumps({"name": NAME, "status": "NOT_CREATED"}))
            return
        template = matches[0]
        print(json.dumps({k: template.get(k) for k in ("name", "id", "status", "category", "language")}), flush=True)
        components = template["components"]
        assert next(c["text"] for c in components if c["type"] == "BODY") == BODY
        assert next(c["format"] for c in components if c["type"] == "HEADER") == "IMAGE"
        buttons = next(c["buttons"] for c in components if c["type"] == "BUTTONS")
        assert len(buttons) == 1 and buttons[0]["text"] == BUTTON and buttons[0]["url"] == VIDEO
        if not (args.send or args.send_session):
            return
        if args.send_session:
            last = conversation.last_customer_message_at
            assert last is not None
            elapsed = (datetime.now(timezone.utc) - last).total_seconds()
            assert 0 <= elapsed < 24 * 3600, "Owner must message CarbonCraft to open the reply window"
            result = await wa.send_cta_url(
                to=RECIPIENT, body_text=BODY, button_text=BUTTON, url=VIDEO,
                header_image_url=IMAGE, footer_text="CarbonCraft",
            )
        else:
            assert template["status"] == "APPROVED", "Wait for Meta approval before preview"
            result = await send_template(http, channel, headers)
        wamid = result["messages"][0]["id"]
        print(json.dumps({"accepted": True, "wamid": wamid, "recipient": RECIPIENT,
                          "sender": channel.display_phone_number}), flush=True)
        mode = "interactive preview" if args.send_session else f"Template: {NAME}; owner preview"
        record = await WhatsAppService().log_outbound_message(
            db, customer_id=customer.id, brand_id=brand.id, whatsapp_message_id=wamid,
            content=f"{BODY}\n\n[{BUTTON}] {VIDEO}\n[{mode}]",
        )
        print(json.dumps({"message_id": str(record.id) if record else None,
                          "conversation_id": str(conversation.id),
                          "sent_at": datetime.now(timezone.utc).isoformat()}), flush=True)


async def send_template(http, channel, headers):
    # A single HTTP request: do not automatically retry an ambiguous send.
    return checked(await http.post(f"{GRAPH}/{channel.phone_number_id}/messages", headers=headers,
        json={"messaging_product": "whatsapp", "to": RECIPIENT, "type": "template",
              "template": {"name": NAME, "language": {"code": LANGUAGE}, "components": [
                  {"type": "header", "parameters": [{"type": "image", "image": {"link": IMAGE}}]},
              ]}}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--register", action="store_true")
    action.add_argument("--send", action="store_true")
    action.add_argument("--send-session", action="store_true")
    asyncio.run(main(parser.parse_args()))
