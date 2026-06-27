"""
Create the 'order_shipped_tracking' WhatsApp UTILITY template on BOTH brand WABAs
(brand-specific body text, same template name so one send path serves both).

Templates are WABA-scoped, so the same name carries different copy per brand; the
backend sends via each order's brand channel and Meta resolves the right text.

Idempotent: skips a WABA where the template already exists (prints its status).
Uses the shared system-user token (settings.whatsapp_token), which has management
rights on both WABAs (one Meta app / one portfolio).

  docker exec -it carboncraft_backend python scripts/create_whatsapp_templates.py
"""
import asyncio

from app.core.config import settings
from app.integrations.http_pool import pooled_client

GRAPH = "https://graph.facebook.com/v21.0"
TEMPLATE_NAME = "order_shipped_tracking"

# (slug, WABA id, brand-named body). WABA ids from memory project_meta_whatsapp_accounts.
BRANDS = [
    ("carboncraft",
     settings.whatsapp_business_account_id or "869377562929829",
     "Hi {{1}}, your CarbonCraft order {{2}} is on its way! \U0001F69A Tap below to track it."),
    ("metalexpress",
     settings.whatsapp_business_account_id_metalexpress or "1030895269282117",
     "Hi {{1}}, your MetalExpress order {{2}} is on its way! \U0001F69A Tap below to track it."),
]


def build_payload(body: str) -> dict:
    return {
        "name": TEMPLATE_NAME,
        "language": "en_US",
        "category": "UTILITY",
        "components": [
            {"type": "BODY", "text": body, "example": {"body_text": [["Rahul", "CC-2512-0001"]]}},
            {"type": "BUTTONS", "buttons": [{
                "type": "URL",
                "text": "Track order",
                "url": "https://shiprocket.co/tracking/{{1}}",
                "example": ["https://shiprocket.co/tracking/SR123456789"],
            }]},
        ],
    }


async def main() -> None:
    token = settings.whatsapp_token
    if not token:
        print("ERROR: WHATSAPP_TOKEN not set"); return
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    for slug, waba, body in BRANDS:
        print(f"\n=== {slug} (WABA {waba}) ===")
        async with pooled_client(timeout=30.0) as c:
            # existing?
            g = await c.get(f"{GRAPH}/{waba}/message_templates",
                            headers=headers, params={"name": TEMPLATE_NAME})
            gd = g.json()
            existing = [t for t in (gd.get("data") or []) if t.get("name") == TEMPLATE_NAME]
            if existing:
                for t in existing:
                    print(f"  already exists: lang={t.get('language')} status={t.get('status')} id={t.get('id')}")
                continue
            r = await c.post(f"{GRAPH}/{waba}/message_templates",
                             headers=headers, json=build_payload(body))
        data = r.json()
        if r.status_code >= 400:
            print(f"  CREATE FAILED ({r.status_code}): {data}")
        else:
            print(f"  CREATED: id={data.get('id')} status={data.get('status')} category={data.get('category')}")


if __name__ == "__main__":
    asyncio.run(main())
