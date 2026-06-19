"""
CarbonCraft AI System - Product Model

Product catalog for metal cards and accessories.
"""

import enum
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.brand import Brand
    from app.models.order import Order
    from app.models.order_item import OrderItem


class ProductCategory(str, enum.Enum):
    """Product category types."""

    METAL_CARD = "metal_card"
    NFC_CARD = "nfc_card"
    CUSTOM_DESIGN = "custom_design"
    ACCESSORY = "accessory"


class Product(Base):
    """
    Product model for catalog management.

    Stores product details, pricing, inventory, and SEO information.
    """

    __tablename__ = "products"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Brand ownership (which business this product belongs to)
    brand_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="Brand this product belongs to",
    )

    # SKU and Names
    sku: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        index=True,
        nullable=False,
        comment="Stock Keeping Unit - unique product identifier",
    )
    name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        comment="Internal product name",
    )
    display_name: Mapped[Optional[str]] = mapped_column(
        String(200),
        nullable=True,
        comment="Customer-facing product name",
    )

    # Pricing
    base_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Base price before any discount",
    )
    discount_percentage: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Discount percentage (0-100)",
    )
    final_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Final price after discount",
    )
    compare_at_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(10, 2),
        nullable=True,
        comment="Original/MRP price for showing discount",
    )

    # Details
    description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Full product description",
    )
    short_description: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Brief product description for listings",
    )
    category: Mapped[ProductCategory] = mapped_column(
        String(50),
        default=ProductCategory.METAL_CARD.value,
        nullable=False,
        comment="Product category",
    )
    card_type: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        comment="Card type: matte_black, glossy, gold, rose_gold",
    )

    # Features
    has_nfc: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Whether product has NFC capability",
    )
    features: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="List of product features",
    )
    specifications: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        default=dict,
        nullable=True,
        comment="Technical specifications as key-value pairs",
    )

    # Images
    main_image: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Main product image URL",
    )
    variant_images: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="Additional product images",
    )
    thumbnail: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Thumbnail image for listings",
    )

    # Inventory
    stock: Mapped[int] = mapped_column(
        Integer,
        default=100,
        nullable=False,
        comment="Current stock quantity",
    )
    low_stock_threshold: Mapped[int] = mapped_column(
        Integer,
        default=10,
        nullable=False,
        comment="Threshold for low stock alert",
    )
    track_inventory: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Whether to track inventory",
    )

    # Status
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Whether product is available for sale",
    )
    is_featured: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Featured product flag for homepage",
    )
    display_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Order for display sorting",
    )

    # SEO
    slug: Mapped[Optional[str]] = mapped_column(
        String(200),
        unique=True,
        nullable=True,
        comment="URL-friendly identifier",
    )
    meta_title: Mapped[Optional[str]] = mapped_column(
        String(200),
        nullable=True,
        comment="SEO meta title",
    )
    meta_description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="SEO meta description",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    brand: Mapped[Optional["Brand"]] = relationship("Brand")
    orders: Mapped[List["Order"]] = relationship(
        "Order",
        back_populates="product",
    )
    order_items: Mapped[List["OrderItem"]] = relationship(
        "OrderItem",
        back_populates="product",
    )

    @property
    def is_low_stock(self) -> bool:
        """Check if product is low on stock."""
        return self.stock <= self.low_stock_threshold

    @property
    def is_out_of_stock(self) -> bool:
        """Check if product is out of stock."""
        return self.stock <= 0

    def __repr__(self) -> str:
        return f"<Product({self.sku}, {self.name})>"
