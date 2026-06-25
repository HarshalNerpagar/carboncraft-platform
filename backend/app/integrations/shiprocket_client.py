"""
CarbonCraft AI System - Shiprocket Shipping API Client

Handles creating shipments, adding pickup locations, and pincode lookups
via Shiprocket's REST API and India Post's public pincode API.
"""

import time
from typing import Any, Dict, Optional

import httpx
from app.integrations.http_pool import pooled_client
import structlog
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings

logger = structlog.get_logger(__name__)

SHIPROCKET_API_BASE = "https://apiv2.shiprocket.in/v1/external"
PINCODE_API_BASE = "https://api.postalpincode.in/pincode"

# Shiprocket tokens expire after 10 days; refresh at 9 days
TOKEN_EXPIRY_SECONDS = 9 * 24 * 60 * 60


class ShiprocketAPIError(Exception):
    """Custom exception for Shiprocket API errors."""

    def __init__(
        self,
        message: str,
        error_code: Optional[int] = None,
        details: Optional[dict] = None,
    ):
        self.message = message
        self.error_code = error_code
        self.details = details or {}
        super().__init__(self.message)


class ShiprocketClient:
    """
    Client for Shiprocket Shipping API.

    Handles authentication with token caching, order creation,
    pickup location management, and courier serviceability checks.
    Includes retry logic with exponential backoff for transient failures.
    """

    def __init__(self) -> None:
        """Initialize Shiprocket client with credentials from settings."""
        self.email = settings.shiprocket_email
        self.password = settings.shiprocket_password
        self._token: Optional[str] = None
        self._token_obtained_at: float = 0.0

        if not self.email or not self.password:
            logger.warning("Shiprocket credentials not configured")

    async def _authenticate(self) -> str:
        """
        Authenticate with Shiprocket and return a bearer token.

        Returns:
            Bearer token string

        Raises:
            ShiprocketAPIError: If authentication fails
        """
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{SHIPROCKET_API_BASE}/auth/login",
                json={
                    "email": self.email,
                    "password": self.password,
                },
            )

        data = await self._parse_response(response)

        token = data.get("token")
        if not token:
            raise ShiprocketAPIError(
                "Authentication failed: no token in response",
                error_code=response.status_code,
                details=data,
            )

        logger.info("Shiprocket authentication successful")
        return token

    async def _get_token(self) -> str:
        """
        Return a valid token, refreshing if expired or missing.

        Returns:
            Valid bearer token
        """
        now = time.time()
        if self._token and (now - self._token_obtained_at) < TOKEN_EXPIRY_SECONDS:
            return self._token

        self._token = await self._authenticate()
        self._token_obtained_at = now
        return self._token

    async def _get_headers(self) -> Dict[str, str]:
        """Get authorization headers for API requests."""
        token = await self._get_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    async def _parse_response(self, response: httpx.Response) -> Dict[str, Any]:
        """
        Parse API response and raise on error.

        Args:
            response: httpx Response object

        Returns:
            Parsed JSON response

        Raises:
            ShiprocketAPIError: If the API returns an error
        """
        try:
            data = response.json()
        except Exception:
            data = {"raw_text": response.text}

        if response.status_code >= 400:
            error_msg = data.get("message", data.get("error", response.text))
            logger.error(
                "Shiprocket API error",
                status_code=response.status_code,
                error=error_msg,
                details=data,
            )
            raise ShiprocketAPIError(
                message=f"Shiprocket API error: {error_msg}",
                error_code=response.status_code,
                details=data,
            )

        return data

    @retry(
        retry=retry_if_exception_type(httpx.TransportError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def create_order(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Create an ad-hoc forward order in Shiprocket.

        Used for DELIVERY mode: ship from registered pickup location to customer.

        Args:
            payload: Order creation payload matching Shiprocket API spec

        Returns:
            API response with order_id, shipment_id, etc.

        Raises:
            ShiprocketAPIError: If order creation fails or response is invalid
        """
        headers = await self._get_headers()
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{SHIPROCKET_API_BASE}/orders/create/adhoc",
                headers=headers,
                json=payload,
            )

        data = await self._parse_response(response)

        logger.info(
            "Shiprocket create_order response",
            response_data=data,
            payload_order_id=payload.get("order_id"),
        )

        # Validate that Shiprocket actually created the order.
        # A 200 response with null order_id means the order was NOT created
        # (typically caused by an invalid pickup_location name).
        order_id = data.get("order_id")
        if not order_id:
            raise ShiprocketAPIError(
                message=(
                    "Shiprocket returned success but did not create the order. "
                    "This usually means the pickup_location name does not match "
                    "any registered location in your Shiprocket account. "
                    f"Check SHIPROCKET_PICKUP_LOCATION in .env (current: '{settings.shiprocket_pickup_location}')"
                ),
                error_code=response.status_code,
                details=data,
            )

        logger.info(
            "Shiprocket order created",
            order_id=order_id,
            shipment_id=data.get("shipment_id"),
        )
        return data

    @retry(
        retry=retry_if_exception_type(httpx.TransportError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def add_pickup_location(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Register a new pickup location in Shiprocket.

        Used for PICKUP mode: register the customer's address so it can be
        used as a pickup_location in a forward order.

        Args:
            payload: Pickup location data (pickup_location, name, address, etc.)

        Returns:
            API response with pickup_id

        Raises:
            ShiprocketAPIError: If registration fails
        """
        headers = await self._get_headers()
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{SHIPROCKET_API_BASE}/settings/company/addpickup",
                headers=headers,
                json=payload,
            )

        data = await self._parse_response(response)

        logger.info(
            "Shiprocket add_pickup_location response",
            response_data=data,
            pickup_location=payload.get("pickup_location"),
        )
        return data

    @retry(
        retry=retry_if_exception_type(httpx.TransportError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def create_return_order(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Create a return/reverse order in Shiprocket.

        Used for PICKUP mode: courier picks up from customer address and
        delivers to warehouse. This is the correct API for reverse pickups —
        it accepts the customer's pickup address directly without needing
        to register it as a pickup location first.

        Args:
            payload: Return order payload with pickup_* and shipping_* fields

        Returns:
            API response with order_id, shipment_id, etc.

        Raises:
            ShiprocketAPIError: If order creation fails or response is invalid
        """
        headers = await self._get_headers()
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{SHIPROCKET_API_BASE}/orders/create/return",
                headers=headers,
                json=payload,
            )

        data = await self._parse_response(response)

        logger.info(
            "Shiprocket create_return_order response",
            response_data=data,
            payload_order_id=payload.get("order_id"),
        )

        order_id = data.get("order_id")
        if not order_id:
            raise ShiprocketAPIError(
                message=(
                    "Shiprocket returned success but did not create the return order. "
                    f"Full response: {data}"
                ),
                error_code=response.status_code,
                details=data,
            )

        logger.info(
            "Shiprocket return order created",
            order_id=order_id,
            shipment_id=data.get("shipment_id"),
        )
        return data

    @retry(
        retry=retry_if_exception_type(httpx.TransportError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def check_serviceability(
        self,
        pickup_pincode: str,
        delivery_pincode: str,
        weight: float = 0.5,
    ) -> Dict[str, Any]:
        """
        Check courier serviceability between two pincodes.

        Args:
            pickup_pincode: Origin pincode
            delivery_pincode: Destination pincode
            weight: Package weight in kg

        Returns:
            Serviceability data with available couriers

        Raises:
            ShiprocketAPIError: If serviceability check fails
        """
        headers = await self._get_headers()
        async with pooled_client(timeout=30.0) as client:
            response = await client.get(
                f"{SHIPROCKET_API_BASE}/courier/serviceability",
                headers=headers,
                params={
                    "pickup_postcode": pickup_pincode,
                    "delivery_postcode": delivery_pincode,
                    "weight": weight,
                    "cod": 0,
                },
            )

        return await self._parse_response(response)

    @staticmethod
    async def lookup_pincode(pincode: str) -> Optional[Dict[str, str]]:
        """
        Look up city and state for an Indian pincode using India Post API.

        This is a public API that doesn't require authentication.

        Args:
            pincode: 6-digit Indian pincode

        Returns:
            Dict with city and state, or None if not found
        """
        try:
            async with pooled_client(timeout=10.0) as client:
                response = await client.get(f"{PINCODE_API_BASE}/{pincode}")

            data = response.json()

            if not data or data[0].get("Status") != "Success":
                return None

            post_offices = data[0].get("PostOffice", [])
            if not post_offices:
                return None

            first = post_offices[0]
            return {
                "city": first.get("District", ""),
                "state": first.get("State", ""),
            }
        except Exception as e:
            logger.warning("Pincode lookup failed", pincode=pincode, error=str(e))
            return None


# Module-level singleton (lazy - only used if credentials are configured)
shiprocket_client = ShiprocketClient()
