"""
CarbonCraft AI System - Product Catalog Service

Manages product listings, inventory, and catalog operations.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.product import Product
from app.schemas.product import ProductCreate, ProductUpdate


class ProductService:
    """Service for managing products."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_products(
        self,
        category: Optional[str] = None,
        has_nfc: Optional[bool] = None,
        is_active: Optional[bool] = True,
        search: Optional[str] = None,
        is_featured: Optional[bool] = None,
        brand_id: Optional[uuid.UUID] = None,
    ) -> List[Product]:
        """List products with optional filters."""
        query = select(Product)

        filters = []

        if brand_id is not None:
            filters.append(Product.brand_id == brand_id)

        if is_active is not None:
            filters.append(Product.is_active == is_active)

        if category:
            filters.append(Product.category == category)

        if has_nfc is not None:
            filters.append(Product.has_nfc == has_nfc)

        if is_featured is not None:
            filters.append(Product.is_featured == is_featured)

        if search:
            search_filter = or_(
                Product.name.ilike(f"%{search}%"),
                Product.sku.ilike(f"%{search}%"),
                Product.description.ilike(f"%{search}%"),
                Product.display_name.ilike(f"%{search}%"),
            )
            filters.append(search_filter)

        if filters:
            query = query.where(and_(*filters))

        query = query.order_by(Product.display_order, Product.name)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_product(self, product_id: uuid.UUID) -> Optional[Product]:
        """Get product by ID."""
        result = await self.db.execute(select(Product).where(Product.id == product_id))
        return result.scalar_one_or_none()

    async def get_product_by_sku(self, sku: str) -> Optional[Product]:
        """Get product by SKU."""
        result = await self.db.execute(select(Product).where(Product.sku == sku))
        return result.scalar_one_or_none()

    async def get_product_by_slug(self, slug: str) -> Optional[Product]:
        """Get product by URL slug."""
        result = await self.db.execute(select(Product).where(Product.slug == slug))
        return result.scalar_one_or_none()

    async def create_product(self, data: ProductCreate) -> Product:
        """Create a new product."""
        # Generate slug if not provided
        slug = data.slug
        if not slug:
            slug = data.name.lower().replace(" ", "-").replace("_", "-")
            # Ensure slug is unique
            existing = await self.get_product_by_slug(slug)
            if existing:
                slug = f"{slug}-{uuid.uuid4().hex[:6]}"

        product_data = data.model_dump()
        product_data["slug"] = slug

        product = Product(**product_data)
        self.db.add(product)
        await self.db.commit()
        await self.db.refresh(product)

        return product

    async def update_product(self, product_id: uuid.UUID, data: ProductUpdate) -> Product:
        """Update product."""
        product = await self.get_product(product_id)
        if not product:
            raise ValueError(f"Product {product_id} not found")

        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(product, field, value)

        product.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(product)

        return product

    async def update_stock(self, product_id: uuid.UUID, quantity_change: int) -> Product:
        """
        Update product stock.

        Args:
            product_id: Product UUID
            quantity_change: Positive to add, negative to subtract

        Returns:
            Updated product

        Raises:
            ValueError: If product not found or stock would go negative
        """
        product = await self.get_product(product_id)
        if not product:
            raise ValueError(f"Product {product_id} not found")

        new_stock = product.stock + quantity_change
        if new_stock < 0:
            raise ValueError(f"Insufficient stock. Current: {product.stock}, Requested change: {quantity_change}")

        product.stock = new_stock
        product.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(product)

        return product

    async def deactivate_product(self, product_id: uuid.UUID) -> Product:
        """Soft delete (deactivate) a product."""
        product = await self.get_product(product_id)
        if not product:
            raise ValueError(f"Product {product_id} not found")

        product.is_active = False
        product.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(product)

        return product

    async def seed_default_products(self) -> int:
        """
        Seed default CarbonCraft products if none exist.

        Returns:
            Number of products seeded
        """
        # Check if products already exist
        existing = await self.list_products(is_active=None)
        if existing:
            return 0

        default_products = [
            {
                "sku": "CC-MATTE-BLK",
                "name": "Matte Black Metal",
                "display_name": "Matte Black Metal Card",
                "base_price": Decimal("3999"),
                "discount_percentage": 25,
                "final_price": Decimal("2999"),
                "compare_at_price": Decimal("3999"),
                "category": "metal_card",
                "card_type": "matte_black",
                "has_nfc": False,
                "description": "Premium matte black finish metal card with laser engraving. "
                "The most popular choice for those who want a sleek, understated look.",
                "short_description": "Most popular - Premium matte black finish",
                "stock": 100,
                "is_active": True,
                "is_featured": True,
                "display_order": 1,
                "features": [
                    "Premium matte black finish",
                    "Laser engraving",
                    "Durable stainless steel",
                    "Full chip transfer",
                ],
                "slug": "matte-black-metal-card",
            },
            {
                "sku": "CC-GLOSSY",
                "name": "Glossy Finish",
                "display_name": "Glossy Metal Card",
                "base_price": Decimal("4499"),
                "discount_percentage": 22,
                "final_price": Decimal("3499"),
                "compare_at_price": Decimal("4499"),
                "category": "metal_card",
                "card_type": "glossy",
                "has_nfc": False,
                "description": "Sleek glossy finish metal card with mirror-like shine. "
                "Perfect for those who want their card to stand out.",
                "short_description": "Mirror-like glossy finish",
                "stock": 100,
                "is_active": True,
                "is_featured": True,
                "display_order": 2,
                "features": [
                    "High-gloss mirror finish",
                    "Laser engraving",
                    "Durable stainless steel",
                    "Full chip transfer",
                ],
                "slug": "glossy-metal-card",
            },
            {
                "sku": "CC-GOLD",
                "name": "Gold Metal",
                "display_name": "Gold Metal Card",
                "base_price": Decimal("5999"),
                "discount_percentage": 17,
                "final_price": Decimal("4999"),
                "compare_at_price": Decimal("5999"),
                "category": "metal_card",
                "card_type": "gold",
                "has_nfc": False,
                "description": "Luxurious gold finish metal card that exudes elegance and prestige. "
                "Make a statement with every transaction.",
                "short_description": "Luxurious gold finish",
                "stock": 50,
                "is_active": True,
                "is_featured": True,
                "display_order": 3,
                "features": [
                    "Premium gold finish",
                    "Laser engraving",
                    "Durable stainless steel",
                    "Full chip transfer",
                ],
                "slug": "gold-metal-card",
            },
            {
                "sku": "CC-ROSE-GOLD",
                "name": "Rose Gold Metal",
                "display_name": "Rose Gold Metal Card",
                "base_price": Decimal("6999"),
                "discount_percentage": 14,
                "final_price": Decimal("5999"),
                "compare_at_price": Decimal("6999"),
                "category": "metal_card",
                "card_type": "rose_gold",
                "has_nfc": False,
                "description": "Elegant rose gold finish metal card with a warm, sophisticated tone. "
                "Perfect for those who appreciate refined aesthetics.",
                "short_description": "Elegant rose gold finish",
                "stock": 50,
                "is_active": True,
                "is_featured": False,
                "display_order": 4,
                "features": [
                    "Premium rose gold finish",
                    "Laser engraving",
                    "Durable stainless steel",
                    "Full chip transfer",
                ],
                "slug": "rose-gold-metal-card",
            },
            {
                "sku": "CC-NFC-TAP",
                "name": "NFC Tap-to-Pay",
                "display_name": "NFC Tap-to-Pay Metal Card",
                "base_price": Decimal("8999"),
                "discount_percentage": 11,
                "final_price": Decimal("7999"),
                "compare_at_price": Decimal("8999"),
                "category": "nfc_card",
                "card_type": "matte_black",
                "has_nfc": True,
                "description": "Full NFC functionality with tap-to-pay support. "
                "The ultimate premium card experience with contactless payment capability.",
                "short_description": "Full NFC tap-to-pay functionality",
                "stock": 30,
                "is_active": True,
                "is_featured": True,
                "display_order": 5,
                "features": [
                    "Full NFC tap-to-pay",
                    "Premium matte black finish",
                    "Laser engraving",
                    "Durable stainless steel",
                    "Contactless payments",
                ],
                "slug": "nfc-tap-to-pay-metal-card",
            },
        ]

        for product_data in default_products:
            product = Product(**product_data)
            self.db.add(product)

        await self.db.commit()
        return len(default_products)

    async def get_low_stock_products(self) -> List[Product]:
        """Get products that are low on stock."""
        result = await self.db.execute(
            select(Product).where(
                and_(
                    Product.is_active == True,
                    Product.track_inventory == True,
                    Product.stock <= Product.low_stock_threshold,
                )
            )
        )
        return list(result.scalars().all())
