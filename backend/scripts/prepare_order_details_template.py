"""Register a separate order template without altering the live templates.

Run from a staged backend container with `python scripts/prepare_order_details_template.py`.
Use `--combined` for the single order-confirmation + card-details template.
This does not send any WhatsApp messages or enable the template in production.
"""

import argparse
import asyncio
import json

import httpx

from app.core.config import settings
from app.services.order_message_templates import (
    CARD_DETAILS_TEMPLATE_NAME,
    ORDER_CONFIRM_DETAILS_TEMPLATE_NAME,
    card_details_registration_payload,
    combined_order_registration_payload,
)


async def main(combined=False):
    template_name = ORDER_CONFIRM_DETAILS_TEMPLATE_NAME if combined else CARD_DETAILS_TEMPLATE_NAME
    payload = combined_order_registration_payload() if combined else card_details_registration_payload()
    url = f"https://graph.facebook.com/v21.0/{settings.whatsapp_business_account_id}/message_templates"
    headers = {"Authorization": f"Bearer {settings.whatsapp_token}"}
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(url, headers=headers, params={"name": template_name})
        response.raise_for_status()
        existing = [t for t in response.json().get("data", []) if t["name"] == template_name]
        if existing:
            for template in existing:
                print(json.dumps({k: template.get(k) for k in ("id", "name", "status", "language", "category", "components")}))
            return
        response = await client.post(url, headers=headers, json=payload)
        if response.is_error:
            error = response.json().get("error", {})
            print(json.dumps({"status": response.status_code, "code": error.get("code"),
                              "message": error.get("message"), "details": error.get("error_user_msg")}))
            response.raise_for_status()
        print(json.dumps(response.json()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--combined", action="store_true")
    asyncio.run(main(parser.parse_args().combined))
