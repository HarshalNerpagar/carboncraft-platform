"""
CarbonCraft AI System - Website Product API

Maintains Laravel API response format for backwards compatibility.
"""

from typing import List, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.api.website.deps import get_website_brand
from app.models import Brand
from app.services.product_service import ProductService

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/products", tags=["website-products"])


# Response format matching Laravel
class ProductImageResponse(BaseModel):
    """Product images in Laravel format."""

    main: Optional[str] = None
    variants: List[str] = []
    thumbnail: Optional[str] = None


class WebsiteProductResponse(BaseModel):
    """Matches Laravel ProductApiController response format."""

    _id: Optional[str] = None  # MongoDB ID (for compatibility)
    id: str
    sku: str
    name: str
    display_name: Optional[str] = None
    price: float  # base_price
    discount_p: int  # discount_percentage
    final_price: float
    compare_at_price: Optional[float] = None
    images: ProductImageResponse
    category: str
    card_type: Optional[str] = None
    has_nfc: bool
    stock: int
    is_active: bool
    is_featured: bool
    description: Optional[str] = None
    short_description: Optional[str] = None
    features: List[str] = []
    slug: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


class ProductListResponse(BaseModel):
    """Matches Laravel response format."""

    success: bool = True
    count: int
    products: List[WebsiteProductResponse]


class SingleProductResponse(BaseModel):
    """Single product response."""

    success: bool = True
    product: WebsiteProductResponse


def format_product_for_website(product) -> WebsiteProductResponse:
    """Convert SQLAlchemy Product to Laravel-compatible format."""
    return WebsiteProductResponse(
        _id=str(product.id),  # For MongoDB compatibility
        id=str(product.id),
        sku=product.sku,
        name=product.name,
        display_name=product.display_name,
        price=float(product.base_price),
        discount_p=product.discount_percentage,
        final_price=float(product.final_price),
        compare_at_price=float(product.compare_at_price) if product.compare_at_price else None,
        images=ProductImageResponse(
            main=product.main_image,
            variants=product.variant_images or [],
            thumbnail=product.thumbnail,
        ),
        category=product.category,
        card_type=product.card_type,
        has_nfc=product.has_nfc,
        stock=product.stock,
        is_active=product.is_active,
        is_featured=product.is_featured,
        description=product.description,
        short_description=product.short_description,
        features=product.features or [],
        slug=product.slug,
    )


@router.get("", response_model=ProductListResponse)
@router.get("/", response_model=ProductListResponse)
async def get_products(
    category: Optional[str] = None,
    featured: Optional[bool] = None,
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    GET /api/v1/products
    Returns the requesting brand's product catalog for the website.
    Same response format as Laravel for compatibility.
    """
    logger.info("Website product list request", category=category, featured=featured, brand=brand.slug)

    service = ProductService(db)
    products = await service.list_products(
        category=category,
        is_active=True,
        is_featured=featured,
        brand_id=brand.id,
    )

    return ProductListResponse(
        success=True,
        count=len(products),
        products=[format_product_for_website(p) for p in products],
    )


@router.get("/featured", response_model=ProductListResponse)
async def get_featured_products(
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    GET /api/v1/products/featured
    Returns the requesting brand's featured products for the homepage.
    """
    service = ProductService(db)
    products = await service.list_products(is_active=True, is_featured=True, brand_id=brand.id)

    return ProductListResponse(
        success=True,
        count=len(products),
        products=[format_product_for_website(p) for p in products],
    )


@router.get("/{product_id}", response_model=SingleProductResponse)
async def get_product(
    product_id: str,
    db: AsyncSession = Depends(get_db),
):
    """
    GET /api/v1/products/{id}
    Returns single product details.
    Accepts UUID, SKU, or slug.
    """
    logger.info("Website product detail request", product_id=product_id)

    service = ProductService(db)

    # Try to parse as UUID first
    product = None
    try:
        product = await service.get_product(UUID(product_id))
    except ValueError:
        pass

    # Try SKU lookup
    if not product:
        product = await service.get_product_by_sku(product_id)

    # Try slug lookup
    if not product:
        product = await service.get_product_by_slug(product_id)

    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"success": False, "message": "Product not found"},
        )

    return SingleProductResponse(
        success=True,
        product=format_product_for_website(product),
    )
