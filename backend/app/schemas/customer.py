"""
CarbonCraft AI System - Customer Schemas

Pydantic schemas for customer data validation and serialization.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.customer import CustomerSource, LeadStatus
from app.utils.phone import normalize_phone_for_db


class CustomerBase(BaseModel):
    """Base customer schema with shared fields."""

    name: Optional[str] = Field(None, max_length=100, examples=["Rahul Sharma"])
    email: Optional[EmailStr] = Field(None, examples=["rahul@example.com"])
    city: Optional[str] = Field(None, max_length=100, examples=["Mumbai"])
    state: Optional[str] = Field(None, max_length=100, examples=["Maharashtra"])


class CustomerCreate(CustomerBase):
    """Schema for creating a new customer."""

    phone: str = Field(
        ...,
        min_length=7,
        max_length=32,
        examples=["9876543210"],
        description="Phone with country code; Indian national numbers are also accepted",
    )
    source: CustomerSource = Field(
        default=CustomerSource.WHATSAPP,
        examples=[CustomerSource.WHATSAPP],
    )

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return normalize_phone_for_db(v)


class CustomerUpdate(BaseModel):
    """Schema for updating customer information."""

    name: Optional[str] = Field(None, max_length=100)
    email: Optional[EmailStr] = None
    city: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=100)
    lead_status: Optional[LeadStatus] = None
    lead_score: Optional[int] = Field(None, ge=0, le=100)

    model_config = {"from_attributes": True}


class CustomerResponse(CustomerBase):
    """Schema for customer API responses."""

    id: UUID
    phone: str
    lead_status: LeadStatus
    lead_score: int = Field(ge=0, le=100)
    source: CustomerSource
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CustomerSummary(BaseModel):
    """Minimal customer info for nested responses."""

    id: UUID
    phone: str
    name: Optional[str] = None
    lead_status: LeadStatus
    lead_score: int

    model_config = {"from_attributes": True}
