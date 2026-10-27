"""
Create the re-engagement MARKETING templates on the CarbonCraft WABA.

Re-engaging a quiet lead is marketing under Meta's categories; submitting it as
utility gets it reclassified and can hurt the account's quality rating.
Image header + quick replies. A tap arrives as message.type 'button' with the
button text as content, so Mira reads it like a typed reply.

Idempotent: an existing template is reported, never recreated.

  docker exec carboncraft_backend python scripts/create_reengage_templates.py
"""
import asyncio
from pathlib import Path

import httpx

from app.core.config import settings

GRAPH = "https://graph.facebook.com/v21.0"
WABA = settings.whatsapp_business_account_id or "869377562929829"
HERO = Path("/app/uploads/cc-reengage-hero-v1.jpg")
FOOTER = "CarbonCraft · 5,000+ metal cards made"


def templates(handle):
    header = {"type": "HEADER", "format": "IMAGE", "example": {"header_handle": [handle]}}
    footer = {"type": "FOOTER", "text": FOOTER}
    return [
        {"name": "cc_offer_return_v1", "language": "en", "category": "MARKETING", "components": [
            header,
            {"type": "BODY", "text": (
                "Hi {{1}} 👋\n\nYour *{{2}}* is still waiting for you ✨\n\n"
                "Whenever you are ready, tap *Send payment QR* and I will confirm your order. "
                "Have a question first? Just ask here, I reply within a minute."),
             "example": {"body_text": [["Rahul", "custom metal card"]]}},
            footer,
            {"type": "BUTTONS", "buttons": [
                {"type": "QUICK_REPLY", "text": "Send payment QR"},
                {"type": "QUICK_REPLY", "text": "I have a question"},
                {"type": "QUICK_REPLY", "text": "Not interested"}]}]},
        {"name": "cc_design_return_v1", "language": "en", "category": "MARKETING", "components": [
            header,
            {"type": "BODY", "text": (
                "Hi {{1}} 👋\n\nStill thinking about your metal card? 💳\n\n"
                "Choose from 300+ ready designs or get your own artwork made, and keep using "
                "the same debit or credit card. Tap below and I will help you in a minute."),
             "example": {"body_text": [["Rahul"]]}},
            footer,
            {"type": "BUTTONS", "buttons": [
                {"type": "QUICK_REPLY", "text": "Show me designs"},
                {"type": "QUICK_REPLY", "text": "Continue my order"},
                {"type": "QUICK_REPLY", "text": "Not interested"}]}]},
    ]


async def main():
    token = settings.whatsapp_token
    auth = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(timeout=60) as c:
        app_id = (await c.get(f"{GRAPH}/debug_token", params={"input_token": token}, headers=auth)).json()["data"]["app_id"]
        data = HERO.read_bytes()
        session = (await c.post(f"{GRAPH}/{app_id}/uploads", headers=auth, params={
            "file_name": HERO.name, "file_length": len(data), "file_type": "image/jpeg"})).json()["id"]
        handle = (await c.post(f"{GRAPH}/{session}", content=data, headers={
            "Authorization": f"OAuth {token}", "file_offset": "0", "Content-Type": "image/jpeg"})).json()["h"]
        for payload in templates(handle):
            name = payload["name"]
            found = [t for t in (await c.get(f"{GRAPH}/{WABA}/message_templates", headers=auth,
                     params={"name": name, "fields": "name,status,category"})).json().get("data", []) if t["name"] == name]
            if found:
                print("EXISTS ", name, found[0]["status"], found[0]["category"]); continue
            r = await c.post(f"{GRAPH}/{WABA}/message_templates", headers=auth, json=payload)
            body = r.json()
            if r.status_code >= 400:
                err = body.get("error", {})
                print("FAILED ", name, r.status_code, err.get("message"), "|", err.get("error_user_msg")); continue
            print("CREATED", name, body.get("id"), body.get("status"), body.get("category"))


if __name__ == "__main__":
    asyncio.run(main())
