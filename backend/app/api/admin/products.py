"""
CarbonCraft AI System - Products API Endpoints

Product catalog management API for the admin dashboard.
"""

from typing import List, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.agent import Agent
from app.api.deps import get_current_agent, require_admin
from app.schemas.product import ProductCreate, ProductResponse, ProductSummary, ProductUpdate
from app.services.product_service import ProductService

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Products"])


@router.get("", response_model=List[ProductResponse])
async def list_products(
    category: Optional[str] = Query(default=None, description="Filter by category"),
    has_nfc: Optional[bool] = Query(default=None, description="Filter by NFC capability"),
    is_active: Optional[bool] = Query(default=True, description="Filter by active status"),
    is_featured: Optional[bool] = Query(default=None, description="Filter featured products"),
    search: Optional[str] = Query(default=None, description="Search by name, SKU, description"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    List all products with optional filters.

    - **category**: Filter by product category (metal_card, nfc_card, etc.)
    - **has_nfc**: Filter products with/without NFC capability
    - **is_active**: Filter by active status (default: true)
    - **is_featured**: Filter featured products only
    - **search**: Search by name, SKU, or description
    """
    service = ProductService(db)
    products = await service.list_products(
        category=category,
        has_nfc=has_nfc,
        is_active=is_active,
        is_featured=is_featured,
        search=search,
    )

    return [
        ProductResponse(
            id=p.id,
            sku=p.sku,
            name=p.name,
            display_name=p.display_name,
            base_price=p.base_price,
            discount_percentage=p.discount_percentage,
            final_price=p.final_price,
            compare_at_price=p.compare_at_price,
            description=p.description,
            short_description=p.short_description,
            category=p.category,
            card_type=p.card_type,
            has_nfc=p.has_nfc,
            features=p.features,
            specifications=p.specifications,
            main_image=p.main_image,
            variant_images=p.variant_images,
            thumbnail=p.thumbnail,
            stock=p.stock,
            low_stock_threshold=p.low_stock_threshold,
            track_inventory=p.track_inventory,
            is_low_stock=p.is_low_stock,
            is_out_of_stock=p.is_out_of_stock,
            is_active=p.is_active,
            is_featured=p.is_featured,
            display_order=p.display_order,
            slug=p.slug,
            meta_title=p.meta_title,
            meta_description=p.meta_description,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in products
    ]


@router.get("/summary", response_model=List[ProductSummary])
async def list_products_summary(
    is_active: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get simplified product list for dropdowns and selection."""
    service = ProductService(db)
    products = await service.list_products(is_active=is_active)

    return [
        ProductSummary(
            id=p.id,
            sku=p.sku,
            name=p.name,
            display_name=p.display_name,
            final_price=p.final_price,
            main_image=p.main_image,
            is_active=p.is_active,
            stock=p.stock,
        )
        for p in products
    ]


@router.get("/low-stock", response_model=List[ProductResponse])
async def get_low_stock_products(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get products that are low on stock (stock <= low_stock_threshold)."""
    service = ProductService(db)
    products = await service.get_low_stock_products()

    return [
        ProductResponse(
            id=p.id,
            sku=p.sku,
            name=p.name,
            display_name=p.display_name,
            base_price=p.base_price,
            discount_percentage=p.discount_percentage,
            final_price=p.final_price,
            compare_at_price=p.compare_at_price,
            description=p.description,
            short_description=p.short_description,
            category=p.category,
            card_type=p.card_type,
            has_nfc=p.has_nfc,
            features=p.features,
            specifications=p.specifications,
            main_image=p.main_image,
            variant_images=p.variant_images,
            thumbnail=p.thumbnail,
            stock=p.stock,
            low_stock_threshold=p.low_stock_threshold,
            track_inventory=p.track_inventory,
            is_low_stock=True,
            is_out_of_stock=p.stock <= 0,
            is_active=p.is_active,
            is_featured=p.is_featured,
            display_order=p.display_order,
            slug=p.slug,
            meta_title=p.meta_title,
            meta_description=p.meta_description,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in products
    ]


@router.get("/{product_id}", response_model=ProductResponse)
async def get_product(
    product_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get a specific product by ID."""
    service = ProductService(db)
    product = await service.get_product(product_id)

    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found",
        )

    return ProductResponse(
        id=product.id,
        sku=product.sku,
        name=product.name,
        display_name=product.display_name,
        base_price=product.base_price,
        discount_percentage=product.discount_percentage,
        final_price=product.final_price,
        compare_at_price=product.compare_at_price,
        description=product.description,
        short_description=product.short_description,
        category=product.category,
        card_type=product.card_type,
        has_nfc=product.has_nfc,
        features=product.features,
        specifications=product.specifications,
        main_image=product.main_image,
        variant_images=product.variant_images,
        thumbnail=product.thumbnail,
        stock=product.stock,
        low_stock_threshold=product.low_stock_threshold,
        track_inventory=product.track_inventory,
        is_low_stock=product.is_low_stock,
        is_out_of_stock=product.is_out_of_stock,
        is_active=product.is_active,
        is_featured=product.is_featured,
        display_order=product.display_order,
        slug=product.slug,
        meta_title=product.meta_title,
        meta_description=product.meta_description,
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


@router.post("", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(
    data: ProductCreate,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """Create a new product (admin only)."""
    logger.info(
        "Creating product",
        sku=data.sku,
        name=data.name,
    )

    service = ProductService(db)

    # Check for duplicate SKU
    existing = await service.get_product_by_sku(data.sku)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Product with SKU '{data.sku}' already exists",
        )

    product = await service.create_product(data)

    return ProductResponse(
        id=product.id,
        sku=product.sku,
        name=product.name,
        display_name=product.display_name,
        base_price=product.base_price,
        discount_percentage=product.discount_percentage,
        final_price=product.final_price,
        compare_at_price=product.compare_at_price,
        description=product.description,
        short_description=product.short_description,
        category=product.category,
        card_type=product.card_type,
        has_nfc=product.has_nfc,
        features=product.features,
        specifications=product.specifications,
        main_image=product.main_image,
        variant_images=product.variant_images,
        thumbnail=product.thumbnail,
        stock=product.stock,
        low_stock_threshold=product.low_stock_threshold,
        track_inventory=product.track_inventory,
        is_low_stock=product.is_low_stock,
        is_out_of_stock=product.is_out_of_stock,
        is_active=product.is_active,
        is_featured=product.is_featured,
        display_order=product.display_order,
        slug=product.slug,
        meta_title=product.meta_title,
        meta_description=product.meta_description,
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


@router.put("/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: UUID,
    data: ProductUpdate,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """Update a product (admin only)."""
    logger.info(
        "Updating product",
        product_id=str(product_id),
        updates=data.model_dump(exclude_unset=True),
    )

    service = ProductService(db)

    try:
        product = await service.update_product(product_id, data)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    return ProductResponse(
        id=product.id,
        sku=product.sku,
        name=product.name,
        display_name=product.display_name,
        base_price=product.base_price,
        discount_percentage=product.discount_percentage,
        final_price=product.final_price,
        compare_at_price=product.compare_at_price,
        description=product.description,
        short_description=product.short_description,
        category=product.category,
        card_type=product.card_type,
        has_nfc=product.has_nfc,
        features=product.features,
        specifications=product.specifications,
        main_image=product.main_image,
        variant_images=product.variant_images,
        thumbnail=product.thumbnail,
        stock=product.stock,
        low_stock_threshold=product.low_stock_threshold,
        track_inventory=product.track_inventory,
        is_low_stock=product.is_low_stock,
        is_out_of_stock=product.is_out_of_stock,
        is_active=product.is_active,
        is_featured=product.is_featured,
        display_order=product.display_order,
        slug=product.slug,
        meta_title=product.meta_title,
        meta_description=product.meta_description,
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


@router.patch("/{product_id}/stock")
async def update_product_stock(
    product_id: UUID,
    quantity_change: int = Query(..., description="Positive to add stock, negative to subtract"),
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """
    Update product stock (admin only).

    - Positive values: Add to stock
    - Negative values: Subtract from stock
    """
    logger.info(
        "Updating product stock",
        product_id=str(product_id),
        quantity_change=quantity_change,
    )

    service = ProductService(db)

    try:
        product = await service.update_stock(product_id, quantity_change)
        return {
            "product_id": str(product.id),
            "sku": product.sku,
            "previous_stock": product.stock - quantity_change,
            "new_stock": product.stock,
            "is_low_stock": product.is_low_stock,
        }
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.delete("/{product_id}")
async def deactivate_product(
    product_id: UUID,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """
    Soft delete (deactivate) a product (admin only).

    The product will be marked as inactive but not removed from database.
    """
    logger.info(
        "Deactivating product",
        product_id=str(product_id),
    )

    service = ProductService(db)

    try:
        await service.deactivate_product(product_id)
        return {"message": "Product deactivated successfully"}
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.post("/seed")
async def seed_default_products(
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """
    Seed default CarbonCraft products (admin only).

    Only seeds if no products exist in the database.
    """
    logger.info("Seeding default products")

    service = ProductService(db)
    count = await service.seed_default_products()

    if count == 0:
        return {"message": "Products already exist, no seeding performed"}

    return {"message": f"Successfully seeded {count} default products"}
