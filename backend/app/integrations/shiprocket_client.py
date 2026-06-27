"""
CarbonCraft AI System - Shiprocket Shipping API Client

Handles the full forward-shipment lifecycle (create order, courier serviceability,
AWB assignment, label/manifest/invoice generation, pickup scheduling, tracking),
pickup-location management, wallet balance, cancellation, and India-Post pincode
lookups.

Every authenticated call goes through `_request`, which:
  - attaches the Bearer token (cached ~9 days; Shiprocket tokens are valid 10 days
    and have NO refresh endpoint, so we re-login),
  - reactively re-logs-in ONCE on a 401 (token invalidated early),
  - retries transient transport errors and HTTP 429 (rate limit) with backoff.
"""

import time
from typing import Any, Dict, List, Optional

import httpx
import structlog
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings
from app.integrations.http_pool import pooled_client

logger = structlog.get_logger(__name__)

SHIPROCKET_API_BASE = "https://apiv2.shiprocket.in/v1/external"
PINCODE_API_BASE = "https://api.postalpincode.in/pincode"

# Shiprocket tokens expire after 10 days; refresh proactively at 9 days.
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


class ShiprocketRateLimitError(ShiprocketAPIError):
    """HTTP 429 — Shiprocket rate limit hit (retryable with backoff)."""


class ShiprocketTokenExpiredError(ShiprocketAPIError):
    """HTTP 401 — token invalid/expired; triggers a one-shot re-login."""


class ShiprocketClient:
    """
    Client for the Shiprocket Shipping API.

    Handles authentication with token caching, order creation + fulfillment,
    courier serviceability, tracking, pickup-location management and wallet
    balance. Retries transient failures and rate limits with exponential backoff.
    """

    def __init__(self) -> None:
        """Initialize Shiprocket client with credentials from settings."""
        self.email = settings.shiprocket_email
        self.password = settings.shiprocket_password
        self._token: Optional[str] = None
        self._token_obtained_at: float = 0.0

        if not self.email or not self.password:
            logger.warning("Shiprocket credentials not configured")

    # ------------------------------------------------------------------ auth

    async def _authenticate(self) -> str:
        """Authenticate with Shiprocket and return a bearer token."""
        if not self.email or not self.password:
            raise ShiprocketAPIError("Shiprocket credentials are not configured")

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{SHIPROCKET_API_BASE}/auth/login",
                json={"email": self.email, "password": self.password},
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

    async def _get_token(self, force_refresh: bool = False) -> str:
        """Return a valid token, refreshing if expired, missing, or forced."""
        now = time.time()
        if (
            not force_refresh
            and self._token
            and (now - self._token_obtained_at) < TOKEN_EXPIRY_SECONDS
        ):
            return self._token

        self._token = await self._authenticate()
        self._token_obtained_at = now
        return self._token

    async def _headers(self, force_refresh: bool = False) -> Dict[str, str]:
        """Authorization headers for API requests."""
        token = await self._get_token(force_refresh=force_refresh)
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    async def _parse_response(self, response: httpx.Response) -> Dict[str, Any]:
        """Parse an API response, raising a specific error on failure."""
        try:
            data = response.json()
        except Exception:
            data = {"raw_text": response.text}

        if response.status_code >= 400:
            error_msg = data.get("message", data.get("error", response.text)) if isinstance(data, dict) else response.text

            if response.status_code == 401:
                raise ShiprocketTokenExpiredError(
                    message=f"Shiprocket auth expired: {error_msg}",
                    error_code=401,
                    details=data if isinstance(data, dict) else {},
                )
            if response.status_code == 429:
                raise ShiprocketRateLimitError(
                    message="Shiprocket rate limit exceeded (HTTP 429)",
                    error_code=429,
                    details=data if isinstance(data, dict) else {},
                )

            logger.error(
                "Shiprocket API error",
                status_code=response.status_code,
                error=error_msg,
                details=data,
            )
            raise ShiprocketAPIError(
                message=f"Shiprocket API error: {error_msg}",
                error_code=response.status_code,
                details=data if isinstance(data, dict) else {},
            )

        return data

    @retry(
        retry=retry_if_exception_type((httpx.TransportError, ShiprocketRateLimitError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
        timeout: float = 30.0,
    ) -> Dict[str, Any]:
        """
        Make an authenticated request with one reactive 401 re-login retry.

        Transport errors and 429 are retried by the tenacity decorator; a 401 is
        handled inline (force a fresh login once, then retry the same call).
        """
        url = f"{SHIPROCKET_API_BASE}{path}"
        for attempt in (1, 2):
            headers = await self._headers(force_refresh=(attempt == 2))
            async with pooled_client(timeout=timeout) as client:
                response = await client.request(method, url, headers=headers, params=params, json=json)
            try:
                return await self._parse_response(response)
            except ShiprocketTokenExpiredError:
                if attempt == 2:
                    raise
                logger.warning("Shiprocket 401 — forcing token refresh and retrying once")
                self._token = None  # force re-login on the next loop
        # Unreachable, but satisfies type checkers.
        raise ShiprocketAPIError("Shiprocket request failed unexpectedly")

    # --------------------------------------------------------------- orders

    async def create_order(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Create an ad-hoc forward order in Shiprocket (warehouse -> customer).

        Returns the API response with order_id, shipment_id, etc.
        Raises ShiprocketAPIError if creation fails or the response is invalid.
        """
        data = await self._request("POST", "/orders/create/adhoc", json=payload)

        logger.info(
            "Shiprocket create_order response",
            response_data=data,
            payload_order_id=payload.get("order_id"),
        )

        # A 200 with null order_id means the order was NOT created — usually an
        # invalid pickup_location nickname.
        order_id = data.get("order_id")
        if not order_id:
            raise ShiprocketAPIError(
                message=(
                    "Shiprocket returned success but did not create the order. "
                    "This usually means the pickup_location name does not match any "
                    "registered location in your Shiprocket account."
                ),
                error_code=200,
                details=data,
            )

        logger.info(
            "Shiprocket order created",
            order_id=order_id,
            shipment_id=data.get("shipment_id"),
        )
        return data

    async def create_return_order(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Create a return/reverse order in Shiprocket (customer -> warehouse)."""
        data = await self._request("POST", "/orders/create/return", json=payload)

        logger.info(
            "Shiprocket create_return_order response",
            response_data=data,
            payload_order_id=payload.get("order_id"),
        )

        order_id = data.get("order_id")
        if not order_id:
            raise ShiprocketAPIError(
                message=f"Shiprocket did not create the return order. Full response: {data}",
                error_code=200,
                details=data,
            )
        return data

    async def cancel_order(self, shiprocket_order_ids: List[int]) -> Dict[str, Any]:
        """Cancel one or more Shiprocket orders by their Shiprocket order id."""
        return await self._request("POST", "/orders/cancel", json={"ids": shiprocket_order_ids})

    # ------------------------------------------------------ pickup locations

    async def add_pickup_location(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Register a new pickup location (seller/return identity) in Shiprocket."""
        data = await self._request("POST", "/settings/company/addpickup", json=payload)
        logger.info(
            "Shiprocket add_pickup_location response",
            pickup_location=payload.get("pickup_location"),
        )
        return data

    async def list_pickup_locations(self) -> Dict[str, Any]:
        """List registered pickup locations (data.shipping_address[])."""
        return await self._request("GET", "/settings/company/pickup")

    # ----------------------------------------------------- courier / fulfil

    async def check_serviceability(
        self,
        pickup_pincode: str,
        delivery_pincode: str,
        weight: float = 0.5,
        cod: int = 0,
        length: Optional[float] = None,
        breadth: Optional[float] = None,
        height: Optional[float] = None,
        declared_value: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Check courier serviceability + rates between two pincodes.

        Returns data.available_courier_companies[] and the recommended courier id.
        """
        params: Dict[str, Any] = {
            "pickup_postcode": pickup_pincode,
            "delivery_postcode": delivery_pincode,
            "weight": weight,
            "cod": 1 if cod else 0,
        }
        if length is not None:
            params["length"] = length
        if breadth is not None:
            params["breadth"] = breadth
        if height is not None:
            params["height"] = height
        if declared_value is not None:
            params["declared_value"] = declared_value

        return await self._request("GET", "/courier/serviceability/", params=params)

    async def assign_awb(
        self, shipment_id: int, courier_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Assign an AWB (and courier) to a Shiprocket shipment.

        courier_id is optional — Shiprocket auto-assigns its recommended courier
        when omitted. The AWB is at response.data.awb_code.
        """
        body: Dict[str, Any] = {"shipment_id": shipment_id}
        if courier_id is not None:
            body["courier_id"] = courier_id

        data = await self._request("POST", "/courier/assign/awb", json=body)

        # Success is indicated by awb_assign_status == 1 with a non-null awb_code.
        awb = (((data.get("response") or {}).get("data") or {})).get("awb_code")
        if data.get("awb_assign_status") != 1 or not awb:
            raise ShiprocketAPIError(
                message=f"AWB assignment failed: {data.get('message') or data}",
                error_code=200,
                details=data,
            )
        logger.info("Shiprocket AWB assigned", shipment_id=shipment_id, awb=awb)
        return data

    async def generate_label(self, shipment_ids: List[int]) -> Dict[str, Any]:
        """Generate the shipping label PDF. Returns label_url."""
        data = await self._request(
            "POST", "/courier/generate/label", json={"shipment_id": shipment_ids}
        )
        if data.get("label_created") != 1 or not data.get("label_url"):
            raise ShiprocketAPIError(
                message=f"Label generation failed: {data.get('response') or data}",
                error_code=200,
                details=data,
            )
        return data

    async def generate_pickup(self, shipment_ids: List[int]) -> Dict[str, Any]:
        """Schedule a courier pickup. Returns pickup_token_number + scheduled date."""
        return await self._request(
            "POST", "/courier/generate/pickup", json={"shipment_id": shipment_ids}
        )

    async def generate_manifest(self, shipment_ids: List[int]) -> Dict[str, Any]:
        """Generate the manifest PDF. Returns manifest_url."""
        return await self._request(
            "POST", "/manifests/generate", json={"shipment_id": shipment_ids}
        )

    async def print_invoice(self, shiprocket_order_ids: List[int]) -> Dict[str, Any]:
        """Generate the tax-invoice PDF. Returns invoice_url."""
        return await self._request(
            "POST", "/orders/print/invoice", json={"ids": shiprocket_order_ids}
        )

    # ------------------------------------------------------------ tracking

    async def track_by_shipment(self, shipment_id: int) -> Dict[str, Any]:
        """Track a single shipment by Shiprocket shipment id."""
        return await self._request("GET", f"/courier/track/shipment/{shipment_id}")

    async def track_by_awbs(self, awbs: List[str]) -> Dict[str, Any]:
        """Batch-track multiple shipments by AWB (response keyed by AWB)."""
        return await self._request("POST", "/courier/track/awbs", json={"awbs": awbs})

    # ------------------------------------------------------------- account

    async def wallet_balance(self) -> Dict[str, Any]:
        """Get the Shiprocket wallet balance (data.balance_amount)."""
        return await self._request("GET", "/account/details/wallet-balance")

    # --------------------------------------------------------- pincode util

    @staticmethod
    async def lookup_pincode(pincode: str) -> Optional[Dict[str, str]]:
        """
        Look up city and state for an Indian pincode using India Post's public API
        (no authentication required).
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
