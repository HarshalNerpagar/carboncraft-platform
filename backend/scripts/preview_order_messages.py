"""Preview the approved combined order template on an existing order owner's WhatsApp.

Requires --send and verifies the recipient owns the selected order. No order,
payment, reminder job or production duplicate-send guard is created/changed.
Only one test message and its normal CRM delivery record are written.
"""

import argparse
import asyncio
import json
from decimal import Decimal

import httpx
from sqlalchemy import select

from app.api.website.orders import _make_card_link_token
from app.core.config import settings
from app.core.database import async_session_maker
from app.integrations.whatsapp_client import WhatsAppClient
from app.models import Brand, Channel, Conversation, Customer, Order
from app.models.conversation import ConversationChannel
from app.services.notification_service import NotificationService
from app.services.order_message_templates import (
    ORDER_CONFIRM_DETAILS_TEMPLATE_NAME, ORDER_CONFIRM_DETAILS_TEMPLATE_BODY,
    ORDER_CONFIRM_DETAILS_TEMPLATE_LANGUAGE, CARD_DETAILS_BUTTON_URL,
)
from app.utils.phone import normalize_phone_for_db, to_wa_send_number


async def main(args):
    recipient = to_wa_send_number(normalize_phone_for_db(args.to))
    async with async_session_maker() as db:
        order = (await db.execute(select(Order).where(Order.order_number == args.order))).scalar_one()
        customer = await db.get(Customer, order.customer_id)
        assert customer and to_wa_send_number(customer.phone) == recipient, "Recipient must own this order"
        brand = await db.get(Brand, order.brand_id)
        assert brand.slug == "carboncraft", "This preview is for CarbonCraft only"
        channel = (await db.execute(select(Channel).where(
            Channel.brand_id == order.brand_id,
            Channel.channel_type == ConversationChannel.WHATSAPP,
            Channel.is_active.is_(True),
        ))).scalar_one()
        conversations = (await db.execute(select(Conversation).where(
            Conversation.customer_id == customer.id, Conversation.channel_id == channel.id,
        ))).scalars().all()
        print(json.dumps({"sender": channel.display_phone_number, "recipient": recipient,
                          "existing_order": order.order_number,
                          "last_customer_message_at": [str(c.last_customer_message_at) for c in conversations]}), flush=True)

        class PreviewClient(WhatsAppClient):
            async def send_template_message(self, to, template_name, **kwargs):
                assert to_wa_send_number(normalize_phone_for_db(to)) == recipient
                assert template_name == ORDER_CONFIRM_DETAILS_TEMPLATE_NAME
                return await super().send_template_message(to=recipient, template_name=template_name, **kwargs)

        wa = PreviewClient(phone_number_id=channel.phone_number_id, access_token=channel.access_token)
        token = _make_card_link_token(order.id)
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as http:
            response = await http.get(
                f"https://graph.facebook.com/v21.0/{settings.whatsapp_business_account_id}/message_templates",
                headers=wa._get_headers(), params={"fields": "name,status,language,components", "limit": 100},
            )
            response.raise_for_status()
            templates = {t["name"]: t for t in response.json()["data"]}
            confirmation = templates[ORDER_CONFIRM_DETAILS_TEMPLATE_NAME]
            assert confirmation["status"] == "APPROVED"
            assert confirmation["language"] == ORDER_CONFIRM_DETAILS_TEMPLATE_LANGUAGE
            body = next(c["text"] for c in confirmation["components"] if c["type"] == "BODY")
            assert body == ORDER_CONFIRM_DETAILS_TEMPLATE_BODY
            buttons = next(c["buttons"] for c in confirmation["components"] if c["type"] == "BUTTONS")
            assert len(buttons) == 1 and buttons[0]["url"] == CARD_DETAILS_BUTTON_URL
            # Read-only end-to-end check of this owner's existing form bootstrap.
            response = await http.get(f"https://carboncraft.in/api/orders/card-link/{token}")
            response.raise_for_status()
            boot = response.json()
            assert boot.get("success") and boot.get("order_number") == order.order_number
            assert not boot.get("locked")
        print(json.dumps({"combined_template": ORDER_CONFIRM_DETAILS_TEMPLATE_NAME, "status": confirmation["status"],
                          "existing_order_link_verified": True}), flush=True)
        if not args.send:
            print("DRY RUN: pass --send to deliver one combined preview template")
            return

        preview_order = f"TEST PREVIEW / {order.order_number}"
        accepted = await NotificationService().send_order_confirmation(
            phone=recipient, customer_name="there (test preview)", order_number=preview_order,
            product_name="Test message only - no new purchase", amount=Decimal("0"),
            payment_type="advance", db=db, brand_name=brand.name, brand_id=brand.id,
            brand_slug=brand.slug, client=wa, card_link_token=token,
        )
        assert accepted, "Combined confirmation was not accepted"
        print(json.dumps({"preview_accepted": True, "combined_template": ORDER_CONFIRM_DETAILS_TEMPLATE_NAME,
                          "order_reference": preview_order}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--to", required=True)
    parser.add_argument("--order", required=True)
    parser.add_argument("--send", action="store_true")
    asyncio.run(main(parser.parse_args()))
