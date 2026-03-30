"""
CarbonCraft AI System - Shipping Service

Business logic for Shiprocket shipping integration.
Creates standalone Shiprocket shipments from customer-submitted address forms.

Both modes use Shiprocket FORWARD orders:
- Delivery: pickup=warehouse, delivery=customer  (adhoc order from registered location)
- Pickup:   pickup=customer,  delivery=warehouse  (register customer as pickup location, then adhoc order)
"""

import re
from datetime import datetime, timedelta
from typing import Optional

import structlog

from app.core.config import settings
from app.integrations.shiprocket_client import ShiprocketAPIError, shiprocket_client
from app.schemas.shipping import ShippingFormRequest, ShippingMode

logger = structlog.get_logger(__name__)

# CarbonCraft warehouse address (business constants)
WAREHOUSE = {
    "name": "CarbonCraft Workshop",
    "address": "Flat No. 203, B Wing, GeetaGokulam, Nandur Naka Rd",
    "address_2": "Sri Ram Nagar, Konark Nagar",
    "city": "Nashik",
    "state": "Maharashtra",
    "pincode": "422003",
    "country": "India",
    "phone": "8830137470",
    "email": "support@carboncraft.in",
}


class ShippingService:
    """
    Service for creating Shiprocket shipments.

    Handles both delivery (warehouse → customer) and pickup (customer → warehouse)
    modes as standalone shipments — no database order required.
    """

    async def create_shipment(self, request: ShippingFormRequest) -> dict:
        """
        Create a Shiprocket shipment from form data.

        Args:
            request: Validated shipping form data

        Returns:
            Dict with shipment details (order_id, tracking_number, courier, etc.)

        Raises:
            ShiprocketAPIError: If Shiprocket API call fails
        """
        ref_id = self._generate_ref_id()

        if request.mode == ShippingMode.DELIVERY:
            result = await self._create_delivery(ref_id, request)
        else:
            result = await self._create_pickup(ref_id, request)

        logger.info(
            "Shipment created successfully",
            ref_id=ref_id,
            mode=request.mode.value,
            shiprocket_order_id=result.get("order_id"),
            customer_name=request.name,
            customer_phone=request.phone,
        )

        estimated = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d")

        return {
            "order_number": ref_id,
            "shiprocket_order_id": result.get("order_id"),
            "shiprocket_shipment_id": result.get("shipment_id"),
            "tracking_number": result.get("awb_code") or None,
            "courier": result.get("courier_name") or None,
            "estimated_delivery": estimated,
        }

    async def _create_delivery(
        self, ref_id: str, request: ShippingFormRequest
    ) -> dict:
        """
        Create a DELIVERY (forward) order: warehouse → customer.

        Uses Shiprocket's ad-hoc order endpoint. The pickup_location must match
        an existing registered location in the Shiprocket account (configured
        via SHIPROCKET_PICKUP_LOCATION env var).
        """
        now = datetime.now()
        payload = {
            "order_id": ref_id,
            "order_date": now.strftime("%Y-%m-%d %H:%M"),
            "pickup_location": settings.shiprocket_pickup_location,
            "billing_customer_name": request.name,
            "billing_last_name": "",
            "billing_address": request.address,
            "billing_address_2": request.landmark or "",
            "billing_city": request.city,
            "billing_pincode": request.pincode,
            "billing_state": request.state,
            "billing_country": "India",
            "billing_email": request.email or WAREHOUSE["email"],
            "billing_phone": request.phone,
            "shipping_is_billing": True,
            "order_items": [
                {
                    "name": "Custom Metal Card",
                    "sku": "CMC001",
                    "units": 1,
                    "selling_price": 3999,
                    "hsn": 441122,
                },
            ],
            "payment_method": "Prepaid",
            "shipping_charges": 0,
            "giftwrap_charges": 0,
            "transaction_charges": 0,
            "total_discount": 0,
            "sub_total": 3999,
            "length": 15,
            "breadth": 10,
            "height": 5,
            "weight": 0.3,
            "is_insurance_opt": False,
        }

        return await shiprocket_client.create_order(payload)

    async def _create_pickup(
        self, ref_id: str, request: ShippingFormRequest
    ) -> dict:
        """
        Create a PICKUP (forward) order: customer → warehouse.

        Steps:
        1. Register customer's address as a Shiprocket pickup location
        2. Create a forward order from that pickup location to warehouse

        Both delivery and pickup use forward orders so they appear in the
        same "Orders" section of the Shiprocket dashboard.
        """
        # Step 1: Register customer address as a pickup location
        pickup_name = self._pickup_location_name(request.name, request.phone)
        await self._register_pickup_location(pickup_name, request)

        # Step 2: Create forward order from customer to warehouse
        now = datetime.now()
        payload = {
            "order_id": ref_id,
            "order_date": now.strftime("%Y-%m-%d %H:%M"),
            "pickup_location": pickup_name,
            "billing_customer_name": WAREHOUSE["name"],
            "billing_last_name": "",
            "billing_address": WAREHOUSE["address"],
            "billing_address_2": WAREHOUSE["address_2"],
            "billing_city": WAREHOUSE["city"],
            "billing_pincode": WAREHOUSE["pincode"],
            "billing_state": WAREHOUSE["state"],
            "billing_country": "India",
            "billing_email": WAREHOUSE["email"],
            "billing_phone": WAREHOUSE["phone"],
            "shipping_is_billing": True,
            "order_items": [
                {
                    "name": "Plastic Card",
                    "sku": "PC001",
                    "units": 1,
                    "selling_price": 100,
                    "hsn": 441122,
                },
            ],
            "payment_method": "Prepaid",
            "shipping_charges": 0,
            "giftwrap_charges": 0,
            "transaction_charges": 0,
            "total_discount": 0,
            "sub_total": 100,
            "length": 15,
            "breadth": 10,
            "height": 5,
            "weight": 0.3,
            "is_insurance_opt": False,
            "company_name": "CarbonCraft",
            "order_tag": "Pickup",
        }

        return await shiprocket_client.create_order(payload)

    async def _register_pickup_location(
        self, pickup_name: str, request: ShippingFormRequest
    ) -> None:
        """
        Register customer's address as a Shiprocket pickup location.

        Shiprocket's addpickup API requires the address field to contain
        a house/flat/road number. If the address doesn't have one, we raise
        a clear error for the user.
        """
        payload = {
            "pickup_location": pickup_name,
            "name": request.name,
            "email": request.email or WAREHOUSE["email"],
            "phone": request.phone,
            "address": request.address,
            "address_2": request.landmark or "",
            "city": request.city,
            "state": request.state,
            "pin_code": request.pincode,
            "country": "India",
        }

        try:
            await shiprocket_client.add_pickup_location(payload)
            logger.info(
                "Pickup location registered",
                pickup_name=pickup_name,
                city=request.city,
            )
        except ShiprocketAPIError as e:
            error_lower = str(e.message).lower()
            # If pickup location already exists, that's fine — reuse it
            if "already" in error_lower:
                logger.info(
                    "Pickup location already exists, reusing",
                    pickup_name=pickup_name,
                )
                return

            # If address validation failed, raise user-friendly error
            if "address" in error_lower and (
                "house" in error_lower or "flat" in error_lower or "road" in error_lower
            ):
                raise ShiprocketAPIError(
                    message=(
                        "Please include your house number, flat number, or road number "
                        "in the address field (e.g., 'Flat 101, Building Name, Street')."
                    ),
                    error_code=422,
                    details=e.details,
                )

            raise

    @staticmethod
    def _pickup_location_name(name: str, phone: str) -> str:
        """
        Generate a deterministic pickup location name from customer info.

        Uses name + phone so repeated pickups from the same customer
        reuse the same location instead of creating duplicates.
        """
        # Sanitize name: keep only alphanumeric and spaces, limit length
        clean_name = re.sub(r"[^a-zA-Z0-9 ]", "", name).strip()[:30]
        # Use last 10 digits of phone
        clean_phone = re.sub(r"\D", "", phone)[-10:]
        return f"{clean_name}_{clean_phone}"

    @staticmethod
    def _generate_ref_id() -> str:
        """Generate a unique reference ID for a standalone shipment."""
        now = datetime.now()
        return f"SHIP-{now.strftime('%y%m%d-%H%M%S')}"

    @staticmethod
    async def lookup_pincode(pincode: str) -> Optional[dict]:
        """
        Look up city and state for an Indian pincode.

        Args:
            pincode: 6-digit Indian pincode

        Returns:
            Dict with city and state, or None if not found
        """
        return await shiprocket_client.lookup_pincode(pincode)
