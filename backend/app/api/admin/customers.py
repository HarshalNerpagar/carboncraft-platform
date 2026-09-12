"""
CarbonCraft AI System - Customers API Endpoints

Endpoints for managing customers/leads in the admin dashboard.
"""

from typing import Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Customer, LeadStatus, Agent
from app.api.deps import get_current_agent
from app.utils.phone import format_phone_display
from app.services.customer_order_context import batch_customer_totals

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Customers"])


class PaginatedResponse(BaseModel):
    """Paginated response wrapper."""
    items: list
    total: int
    page: int
    page_size: int
    total_pages: int


@router.get("", response_model=PaginatedResponse)
async def get_customers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    lead_status: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get paginated list of customers.

    Args:
        page: Page number (1-indexed)
        page_size: Number of items per page
        lead_status: Filter by lead status
        search: Search by name or phone
    """
    # Build base query
    query = select(Customer)

    # Apply lead status filter
    if lead_status:
        try:
            status_enum = LeadStatus(lead_status)
            query = query.where(Customer.lead_status == status_enum)
        except ValueError:
            pass

    # Apply search filter. Phone matching works on digits only, so "+1 941..."
    # finds the stored "19412685772"; stored Indian numbers carry no country
    # code, so 91/+91/0-prefixed queries also get a stripped variant.
    search_filter = None
    if search:
        search_pattern = f"%{search}%"
        conditions = [Customer.name.ilike(search_pattern)]
        digits = "".join(c for c in search if c.isdigit())
        if digits:
            variants = {digits}
            if len(digits) == 12 and digits.startswith("91"):
                variants.add(digits[2:])
            if len(digits) == 11 and digits.startswith("0"):
                variants.add(digits[1:])
            conditions.extend(Customer.phone.ilike(f"%{v}%") for v in variants)
        else:
            conditions.append(Customer.phone.ilike(search_pattern))
        search_filter = or_(*conditions)
        query = query.where(search_filter)

    # Order by most recent first
    query = query.order_by(Customer.created_at.desc())

    # Get total count
    count_query = select(func.count()).select_from(Customer)
    if lead_status:
        try:
            status_enum = LeadStatus(lead_status)
            count_query = count_query.where(Customer.lead_status == status_enum)
        except ValueError:
            pass
    if search_filter is not None:
        count_query = count_query.where(search_filter)

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Apply pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    # Execute query
    result = await db.execute(query)
    customers = result.scalars().all()

    totals = await batch_customer_totals(db, [cust.id for cust in customers])

    # Format response
    items = []
    for cust in customers:
        items.append({
            "id": str(cust.id),
            "phone": format_phone_display(cust.phone),
            "name": cust.name or format_phone_display(cust.phone) or cust.instagram_username or "Customer",
            "email": cust.email,
            "city": cust.city,
            "lead_status": cust.lead_status.value if cust.lead_status else "new_lead",
            "lead_score": cust.lead_score or 0,
            **totals[cust.id],
            "created_at": cust.created_at.isoformat() if cust.created_at else None,
            "updated_at": cust.updated_at.isoformat() if cust.updated_at else None,
        })

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size if total > 0 else 1,
    )


@router.get("/{customer_id}")
async def get_customer(
    customer_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get a specific customer by ID.
    """
    try:
        cust_uuid = UUID(customer_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid customer ID format",
        )

    query = select(Customer).where(Customer.id == cust_uuid)
    result = await db.execute(query)
    cust = result.scalar_one_or_none()

    if not cust:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found",
        )

    totals = await batch_customer_totals(db, [cust.id])
    return {
        "id": str(cust.id),
        "phone": format_phone_display(cust.phone),
        "name": cust.name or format_phone_display(cust.phone) or cust.instagram_username or "Customer",
        "email": cust.email,
        "city": cust.city,
        "lead_status": cust.lead_status.value if cust.lead_status else "new_lead",
        "lead_score": cust.lead_score or 0,
        "notes": cust.notes,
        **totals[cust.id],
        "created_at": cust.created_at.isoformat() if cust.created_at else None,
        "updated_at": cust.updated_at.isoformat() if cust.updated_at else None,
    }


class UpdateCustomerRequest(BaseModel):
    """Request body for updating customer."""
    name: Optional[str] = None
    email: Optional[str] = None
    city: Optional[str] = None
    lead_status: Optional[str] = None
    lead_score: Optional[int] = None
    notes: Optional[str] = None


@router.patch("/{customer_id}")
async def update_customer(
    customer_id: str,
    request: UpdateCustomerRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Update customer information.
    """
    try:
        cust_uuid = UUID(customer_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid customer ID format",
        )

    query = select(Customer).where(Customer.id == cust_uuid)
    result = await db.execute(query)
    cust = result.scalar_one_or_none()

    if not cust:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found",
        )

    logger.info(
        "Updating customer",
        customer_id=customer_id,
        updates=request.model_dump(exclude_none=True),
    )

    # Apply updates
    if request.name is not None:
        cust.name = request.name
    if request.email is not None:
        cust.email = request.email
    if request.city is not None:
        cust.city = request.city
    if request.lead_status is not None:
        try:
            cust.lead_status = LeadStatus(request.lead_status)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid lead status: {request.lead_status}",
            )
    if request.lead_score is not None:
        cust.lead_score = request.lead_score
    if request.notes is not None:
        cust.notes = request.notes

    await db.commit()
    await db.refresh(cust)

    totals = await batch_customer_totals(db, [cust.id])
    return {
        "id": str(cust.id),
        "phone": format_phone_display(cust.phone),
        "name": cust.name or format_phone_display(cust.phone) or cust.instagram_username or "Customer",
        "email": cust.email,
        "city": cust.city,
        "lead_status": cust.lead_status.value if cust.lead_status else "new_lead",
        "lead_score": cust.lead_score or 0,
        "notes": cust.notes,
        **totals[cust.id],
        "created_at": cust.created_at.isoformat() if cust.created_at else None,
        "updated_at": cust.updated_at.isoformat() if cust.updated_at else None,
    }


@router.get("/{customer_id}/conversations")
async def get_customer_conversations(
    customer_id: str,
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get all conversations for a customer.
    """
    # TODO: Replace with actual database query
    # For now, return empty list
    return []


@router.get("/{customer_id}/orders")
async def get_customer_orders(
    customer_id: UUID,
    brand_id: Optional[UUID] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Return persisted orders; optionally restrict to the current inbox brand."""
    from app.api.admin.orders import _order_to_response
    from app.services.customer_order_context import list_customer_orders

    customer = await db.execute(select(Customer.id).where(Customer.id == customer_id))
    if customer.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    orders = await list_customer_orders(db, customer_id, brand_id)
    return [_order_to_response(order) for order in orders]
