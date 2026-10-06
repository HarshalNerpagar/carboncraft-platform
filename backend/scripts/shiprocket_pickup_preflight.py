"""Read-only Shiprocket pickup feasibility check; never creates a shipment.

Run from the backend environment with configured Shiprocket credentials:
  python scripts/shiprocket_pickup_preflight.py --pickup-pincode 248001 \
      --delivery-pincode 422003 --declared-value 100

The declared value is an explicit operator input, not a new business default.
Only authentication and GET operations are performed. No customer contacts,
credentials, OTPs, bookings, wallet changes or notifications are printed.
"""

import argparse
import asyncio
import contextlib
import io
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone

from app.core.config import settings
from app.integrations.shiprocket_client import shiprocket_client


def pincode(value):
    if not re.fullmatch(r"[1-9][0-9]{5}", value):
        raise argparse.ArgumentTypeError("Use a six-digit Indian pincode")
    return value


def positive_number(value):
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use a positive number") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("Use a finite positive number")
    return number


def courier_summary(response):
    couriers = (response.get("data") or {}).get("available_courier_companies") or []
    return {
        "status": response.get("status"),
        "courier_count": len(couriers),
        "couriers": [
            {key: courier.get(key) for key in (
                "courier_company_id", "courier_name", "rate", "charge_weight",
                "estimated_delivery_days", "pickup_availability", "blocked",
            )}
            for courier in couriers
        ],
    }


async def inspect(args, client=shiprocket_client):
    locations = (await client.list_pickup_locations()).get("data", {}).get("shipping_address", [])
    workshop = [location for location in locations
        if location.get("pickup_location") == settings.shiprocket_pickup_location]
    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "route": {"pickup_pincode": args.pickup_pincode, "delivery_pincode": args.delivery_pincode},
        "parcel": {"weight_kg": args.weight, "length_cm": args.length,
            "breadth_cm": args.breadth, "height_cm": args.height,
            "declared_value_inr": args.declared_value},
        "registered_location_count": len(locations),
        "phone_verification_counts": dict(Counter(str(location.get("phone_verified")) for location in locations)),
        "configured_workshop": [
            {key: location.get(key) for key in ("id", "pin_code", "phone_verified", "status")}
            for location in workshop
        ],
        "checks": {},
        "limitations": [
            "Serviceability is not booking, OTP exemption, or proof of collection.",
            "Pickup-location phone verification and actual collection remain untested.",
            "Courier rates and availability can change before assignment.",
        ],
    }
    response = await client._request("GET", "/courier/serviceability/", params={
        "pickup_postcode": args.pickup_pincode,
        "delivery_postcode": args.delivery_pincode,
        "weight": args.weight, "cod": 0, "is_return": 0,
        "length": args.length, "breadth": args.breadth, "height": args.height,
        "declared_value": args.declared_value,
    })
    report["checks"]["forward"] = courier_summary(response)
    return report


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--pickup-pincode", type=pincode, required=True)
    result.add_argument("--delivery-pincode", type=pincode, required=True)
    result.add_argument("--declared-value", type=positive_number, required=True)
    result.add_argument("--weight", type=positive_number, default=0.3)
    result.add_argument("--length", type=positive_number, default=15)
    result.add_argument("--breadth", type=positive_number, default=10)
    result.add_argument("--height", type=positive_number, default=5)
    return result


if __name__ == "__main__":
    args = parser().parse_args()
    try:
        # The shared client's normal error logger can include provider bodies.
        # The research CLI emits only the finite summary, never that raw output.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            report = asyncio.run(inspect(args))
    except Exception:
        raise SystemExit("Provider check failed; raw response details withheld.")
    print(json.dumps(report, indent=2))
