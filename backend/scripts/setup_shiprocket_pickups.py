"""
Ensure each brand has its own Shiprocket pickup location (seller identity).

CarbonCraft already ships from the verified primary pickup 'work' (Nashik). This
script registers a distinct 'MetalExpress-HQ' pickup mirroring the same physical
address but with a MetalExpress seller name, so MetalExpress labels/tracking show
the right brand. Idempotent: skips a pickup that already exists.

NOTE: a newly registered pickup phone may need OTP verification in the Shiprocket
panel (Settings -> Pickup Addresses) before it can be used for AWB assignment.

Run inside the backend container:
    docker exec -it carboncraft_backend python scripts/setup_shiprocket_pickups.py
"""

import asyncio

from app.integrations.shiprocket_client import ShiprocketAPIError, shiprocket_client

# Brand -> (nickname, seller name). Address is copied from the source pickup below.
BRAND_PICKUPS = {
    "metalexpress": {"nickname": "MetalExpress-HQ", "name": "MetalExpress"},
}
SOURCE_PICKUP = "work"  # CarbonCraft's verified Nashik workshop — template address


async def main() -> None:
    data = await shiprocket_client.list_pickup_locations()
    locs = (data.get("data") or {}).get("shipping_address") or []
    by_nick = {l.get("pickup_location"): l for l in locs if l.get("pickup_location")}

    print(f"Existing pickup locations: {len(by_nick)}")
    source = by_nick.get(SOURCE_PICKUP)
    if not source:
        print(f"ERROR: source pickup '{SOURCE_PICKUP}' not found — cannot mirror address.")
        return

    for brand_slug, cfg in BRAND_PICKUPS.items():
        nickname = cfg["nickname"]
        if nickname in by_nick:
            existing = by_nick[nickname]
            print(
                f"[{brand_slug}] '{nickname}' already exists "
                f"(id={existing.get('id')}, phone_verified={existing.get('phone_verified')}) — skipping"
            )
            continue

        payload = {
            "pickup_location": nickname,
            "name": cfg["name"],
            "email": source.get("email") or "support@metalexpress.in",
            "phone": str(source.get("phone") or "8830137470"),
            "address": source.get("address") or "",
            "address_2": source.get("address_2") or "",
            "city": source.get("city") or "Nashik",
            "state": source.get("state") or "Maharashtra",
            "country": source.get("country") or "India",
            "pin_code": str(source.get("pin_code") or "422003"),
        }
        try:
            res = await shiprocket_client.add_pickup_location(payload)
            print(f"[{brand_slug}] Registered '{nickname}': {res}")
        except ShiprocketAPIError as e:
            if "already" in str(e.message).lower():
                print(f"[{brand_slug}] '{nickname}' already exists — ok")
            else:
                print(f"[{brand_slug}] FAILED to register '{nickname}': {e.message}")

    print("\nDone. Verify any new pickup's phone in the Shiprocket panel if phone_verified=0.")


if __name__ == "__main__":
    asyncio.run(main())
