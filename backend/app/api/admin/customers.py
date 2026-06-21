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

    # Apply search filter
    if search:
        search_pattern = f"%{search}%"
        query = query.where(
            or_(
                Customer.name.ilike(search_pattern),
                Customer.phone.ilike(search_pattern),
            )
        )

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
    if search:
        search_pattern = f"%{search}%"
        count_query = count_query.where(
            or_(
                Customer.name.ilike(search_pattern),
                Customer.phone.ilike(search_pattern),
            )
        )

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Apply pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    # Execute query
    result = await db.execute(query)
    customers = result.scalars().all()

    # Format response
    items = []
    for cust in customers:
        items.append({
            "id": str(cust.id),
            "phone": (f"+91 {cust.phone}" if not cust.phone.startswith("+") else cust.phone) if cust.phone else None,
            "name": cust.name or (f"+{cust.phone}" if cust.phone else None) or cust.instagram_username or "Customer",
            "email": cust.email,
            "city": cust.city,
            "lead_status": cust.lead_status.value if cust.lead_status else "new_lead",
            "lead_score": cust.lead_score or 0,
            "total_orders": 0,  # TODO: Count actual orders
            "total_spent": "₹0",  # TODO: Sum actual order totals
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

    return {
        "id": str(cust.id),
        "phone": (f"+91 {cust.phone}" if not cust.phone.startswith("+") else cust.phone) if cust.phone else None,
        "name": cust.name or (f"+{cust.phone}" if cust.phone else None) or cust.instagram_username or "Customer",
        "email": cust.email,
        "city": cust.city,
        "lead_status": cust.lead_status.value if cust.lead_status else "new_lead",
        "lead_score": cust.lead_score or 0,
        "notes": cust.notes,
        "total_orders": 0,
        "total_spent": "₹0",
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

    return {
        "id": str(cust.id),
        "phone": (f"+91 {cust.phone}" if not cust.phone.startswith("+") else cust.phone) if cust.phone else None,
        "name": cust.name or (f"+{cust.phone}" if cust.phone else None) or cust.instagram_username or "Customer",
        "email": cust.email,
        "city": cust.city,
        "lead_status": cust.lead_status.value if cust.lead_status else "new_lead",
        "lead_score": cust.lead_score or 0,
        "notes": cust.notes,
        "total_orders": 0,
        "total_spent": "₹0",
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
    customer_id: str,
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get all orders for a customer.
    """
    # TODO: Replace with actual database query
    # For now, return empty list
    return []
