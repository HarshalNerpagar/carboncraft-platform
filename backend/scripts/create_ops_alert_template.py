"""
Create the 'ops_alert_v1' UTILITY template on the CarbonCraft WABA.

Free-form WhatsApp text is only delivered inside the 24-hour customer-service
window. Every watchdog alert to the founder since at least 2026-10-19 failed with
131047 (re-engagement) while being logged as sent. An approved template is
delivered regardless of the window.

Idempotent: if the template exists, prints its status and exits.

  docker exec carboncraft_backend python scripts/create_ops_alert_template.py
"""
import asyncio

import httpx

from app.core.config import settings

GRAPH = "https://graph.facebook.com/v21.0"
NAME = "ops_account_alert_v1"
WABA = settings.whatsapp_business_account_id or "869377562929829"
BODY = ("Automated update for your CarbonCraft business account.\n\nAccount alert: {{1}}\n"
        "Details: {{2}}\n\n"
        "No reply is needed. Review it in your CarbonCraft dashboard.")
PAYLOAD = {
    "name": NAME, "language": "en", "category": "UTILITY",
    "components": [{"type": "BODY", "text": BODY, "example": {"body_text": [[
        "Disk usage critical on the server",
        "Disk at 91 percent, 17 GB free. First seen 26 Oct 20:21 IST.",
    ]]}}],
}


async def main():
    headers = {"Authorization": f"Bearer {settings.whatsapp_token}"}
    async with httpx.AsyncClient(timeout=30) as c:
        existing = (await c.get(f"{GRAPH}/{WABA}/message_templates", headers=headers,
                                params={"name": NAME, "fields": "name,status,category"})).json()
        rows = [t for t in existing.get("data", []) if t.get("name") == NAME]
        if rows:
            print("EXISTS", rows[0].get("status"), rows[0].get("category"))
            return
        r = await c.post(f"{GRAPH}/{WABA}/message_templates", headers=headers, json=PAYLOAD)
        data = r.json()
        if r.status_code >= 400:
            print("FAILED", r.status_code, data.get("error", {}).get("message"),
                  data.get("error", {}).get("error_user_msg"))
            return
        print("CREATED", data.get("id"), data.get("status"), data.get("category"))


if __name__ == "__main__":
    asyncio.run(main())
