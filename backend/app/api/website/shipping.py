"""
CarbonCraft AI System - Website Shipping API

Public endpoints for the shipping forms on carboncraft.in/shipping/.
Handles shipment creation via Shiprocket and pincode lookup.
"""

import re

import structlog
from fastapi import APIRouter, HTTPException, status

from app.integrations.shiprocket_client import ShiprocketAPIError
from app.schemas.shipping import (
    PincodeLookupResponse,
    ShippingFormRequest,
    ShippingFormResponse,
)
from app.services.shipping_service import ShippingService

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/shipping", tags=["website-shipping"])


@router.post("/create", response_model=ShippingFormResponse)
async def create_shipment(
    request: ShippingFormRequest,
) -> ShippingFormResponse:
    """
    Create a Shiprocket shipment from form data.
    Supports both delivery (to customer) and pickup (from customer) modes.
    """
    service = ShippingService()

    try:
        result = await service.create_shipment(request)
    except ShiprocketAPIError as e:
        logger.error(
            "Shiprocket shipment creation failed",
            mode=request.mode.value,
            error=e.message,
            details=e.details,
        )
        raise HTTPException(
            # Address rejection is correctable input, not an upstream outage.
            # A 502 may be replaced by a proxy's HTML error page, hiding detail.
            status_code=(status.HTTP_422_UNPROCESSABLE_ENTITY
                         if e.error_code == 422 else status.HTTP_502_BAD_GATEWAY),
            detail=e.message if e.error_code == 422 else f"Shipping service error: {e.message}",
        )

    return ShippingFormResponse(
        success=True,
        message="Shipment created successfully! You'll receive tracking updates on WhatsApp.",
        order_number=result.get("order_number"),
        tracking_number=result.get("tracking_number"),
        courier=result.get("courier"),
        estimated_delivery=result.get("estimated_delivery"),
        shiprocket_order_id=result.get("shiprocket_order_id"),
    )


@router.get("/pincode/{pincode}", response_model=PincodeLookupResponse)
async def lookup_pincode(pincode: str) -> PincodeLookupResponse:
    """
    Look up city and state for an Indian pincode.
    Uses India Post public API.
    """
    if not re.match(r"^\d{6}$", pincode):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pincode must be exactly 6 digits",
        )

    result = await ShippingService.lookup_pincode(pincode)

    if not result:
        return PincodeLookupResponse(
            success=False,
            message="Pincode not found",
        )

    return PincodeLookupResponse(
        success=True,
        city=result["city"],
        state=result["state"],
    )
