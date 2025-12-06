"""
CarbonCraft AI System - Product Schemas

Pydantic schemas for product catalog data validation and serialization.
"""

from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class ProductCreate(BaseModel):
    """Schema for creating a new product."""

    sku: str = Field(..., max_length=50, description="Stock Keeping Unit")
    name: str = Field(..., max_length=200, description="Internal product name")
    display_name: Optional[str] = Field(None, max_length=200, description="Customer-facing name")

    # Pricing
    base_price: Decimal = Field(..., ge=Decimal("0"), description="Base price before discount")
    discount_percentage: int = Field(default=0, ge=0, le=100)
    final_price: Decimal = Field(..., ge=Decimal("0"), description="Final selling price")
    compare_at_price: Optional[Decimal] = Field(None, ge=Decimal("0"), description="Original/MRP price")

    # Details
    description: Optional[str] = Field(None, max_length=5000)
    short_description: Optional[str] = Field(None, max_length=500)
    category: str = Field(..., max_length=50, description="Product category")
    card_type: Optional[str] = Field(None, max_length=50, description="Card type identifier")
    has_nfc: bool = Field(default=False)

    # Features
    features: List[str] = Field(default_factory=list)
    specifications: Dict[str, str] = Field(default_factory=dict)

    # Images
    main_image: Optional[str] = Field(None, max_length=500)
    variant_images: List[str] = Field(default_factory=list)
    thumbnail: Optional[str] = Field(None, max_length=500)

    # Inventory
    stock: int = Field(default=100, ge=0)
    low_stock_threshold: int = Field(default=10, ge=0)
    track_inventory: bool = Field(default=True)

    # Status
    is_active: bool = Field(default=True)
    is_featured: bool = Field(default=False)
    display_order: int = Field(default=0, ge=0)

    # SEO
    slug: Optional[str] = Field(None, max_length=200)
    meta_title: Optional[str] = Field(None, max_length=200)
    meta_description: Optional[str] = Field(None, max_length=500)


class ProductUpdate(BaseModel):
    """Schema for updating a product."""

    name: Optional[str] = Field(None, max_length=200)
    display_name: Optional[str] = Field(None, max_length=200)

    # Pricing
    base_price: Optional[Decimal] = Field(None, ge=Decimal("0"))
    discount_percentage: Optional[int] = Field(None, ge=0, le=100)
    final_price: Optional[Decimal] = Field(None, ge=Decimal("0"))
    compare_at_price: Optional[Decimal] = Field(None, ge=Decimal("0"))

    # Details
    description: Optional[str] = Field(None, max_length=5000)
    short_description: Optional[str] = Field(None, max_length=500)
    has_nfc: Optional[bool] = None

    # Features
    features: Optional[List[str]] = None
    specifications: Optional[Dict[str, str]] = None

    # Images
    main_image: Optional[str] = Field(None, max_length=500)
    variant_images: Optional[List[str]] = None
    thumbnail: Optional[str] = Field(None, max_length=500)

    # Inventory
    stock: Optional[int] = Field(None, ge=0)
    low_stock_threshold: Optional[int] = Field(None, ge=0)

    # Status
    is_active: Optional[bool] = None
    is_featured: Optional[bool] = None
    display_order: Optional[int] = Field(None, ge=0)

    # SEO
    slug: Optional[str] = Field(None, max_length=200)
    meta_title: Optional[str] = Field(None, max_length=200)
    meta_description: Optional[str] = Field(None, max_length=500)

    model_config = {"from_attributes": True}


class ProductResponse(BaseModel):
    """Product response schema."""

    id: UUID
    sku: str
    name: str
    display_name: Optional[str] = None

    # Pricing
    base_price: Decimal
    discount_percentage: int
    final_price: Decimal
    compare_at_price: Optional[Decimal] = None

    # Details
    description: Optional[str] = None
    short_description: Optional[str] = None
    category: str
    card_type: Optional[str] = None
    has_nfc: bool

    # Features
    features: Optional[List[str]] = None
    specifications: Optional[Dict[str, str]] = None

    # Images
    main_image: Optional[str] = None
    variant_images: Optional[List[str]] = None
    thumbnail: Optional[str] = None

    # Inventory
    stock: int
    low_stock_threshold: int
    track_inventory: bool
    is_low_stock: bool = False
    is_out_of_stock: bool = False

    # Status
    is_active: bool
    is_featured: bool
    display_order: int

    # SEO
    slug: Optional[str] = None
    meta_title: Optional[str] = None
    meta_description: Optional[str] = None

    # Timestamps
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProductSummary(BaseModel):
    """Minimal product info for listings and dropdowns."""

    id: UUID
    sku: str
    name: str
    display_name: Optional[str] = None
    final_price: Decimal
    main_image: Optional[str] = None
    is_active: bool
    stock: int

    model_config = {"from_attributes": True}
