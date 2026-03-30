"""
CarbonCraft AI System - Shipping Schemas

Pydantic request/response schemas for the Shiprocket shipping integration.
"""

import enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class ShippingMode(str, enum.Enum):
    """Shipping mode for the order."""

    PICKUP = "pickup"       # Courier picks up FROM customer
    DELIVERY = "delivery"   # Courier delivers TO customer


class ShippingFormRequest(BaseModel):
    """Request body for creating a shipment."""

    mode: ShippingMode = Field(..., description="Shipping mode: pickup or delivery")
    name: str = Field(..., min_length=1, max_length=100, description="Recipient/sender name")
    phone: str = Field(..., min_length=10, max_length=15, description="Phone number for shipping label")
    address: str = Field(..., min_length=5, max_length=500, description="Full street address")
    city: str = Field(..., min_length=2, max_length=100, description="City name")
    state: str = Field(..., min_length=2, max_length=100, description="State name")
    pincode: str = Field(..., pattern=r"^\d{6}$", description="6-digit Indian pincode")
    email: str = Field(..., max_length=200, description="Email for shipping updates")
    landmark: Optional[str] = Field(None, max_length=200, description="Optional landmark")

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(cls, v: str) -> str:
        """Strip country code prefix."""
        v = v.strip().replace(" ", "").replace("-", "")
        if v.startswith("+91"):
            v = v[3:]
        elif v.startswith("91") and len(v) > 10:
            v = v[2:]
        elif v.startswith("0"):
            v = v[1:]
        return v


class ShippingFormResponse(BaseModel):
    """Response from shipment creation."""

    success: bool
    message: str
    order_number: Optional[str] = None
    tracking_number: Optional[str] = None
    courier: Optional[str] = None
    estimated_delivery: Optional[str] = None
    shiprocket_order_id: Optional[int] = None


class PincodeLookupResponse(BaseModel):
    """Response from pincode lookup."""

    success: bool
    city: Optional[str] = None
    state: Optional[str] = None
    message: Optional[str] = None
