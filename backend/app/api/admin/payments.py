"""
CarbonCraft AI System - Payment API Endpoints

Payment management and Razorpay integration for the admin dashboard.
"""

from decimal import Decimal
from typing import List, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.payment import PaymentType
from app.models.agent import Agent
from app.api.deps import get_current_agent, require_admin
from app.schemas.payment import PaymentResponse, PaymentVerify
from app.services.payment_service import PaymentService

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Payments"])


@router.get("/stats")
async def get_payment_stats(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get payment statistics for dashboard."""
    service = PaymentService(db)
    return await service.get_payment_stats()


@router.get("", response_model=List[PaymentResponse])
async def list_payments(
    search: Optional[str] = Query(None, description="Search by order number"),
    status: Optional[str] = Query(None, description="Filter by status"),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """List all payments with optional filters."""
    service = PaymentService(db)
    payments = await service.list_all_payments(
        search=search,
        status=status,
        page=page,
        per_page=per_page,
    )
    return [PaymentResponse.from_payment(p) for p in payments]


@router.post("/create-razorpay-order")
async def create_razorpay_order(
    order_id: UUID = Query(..., description="Internal order ID"),
    amount: Decimal = Query(..., gt=Decimal("0"), description="Amount in INR"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Create a Razorpay order for payment.
    Returns order details needed for Razorpay checkout on frontend.

    SECURITY: Amount is validated against the order's expected amount.
    """
    logger.info(
        "Creating Razorpay order",
        order_id=str(order_id),
        amount=float(amount),
        agent=current_agent.name,
    )

    service = PaymentService(db)

    try:
        result = await service.create_razorpay_order(amount=amount, order_id=order_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("Razorpay order creation failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Razorpay error: {str(e)}",
        )


@router.post("/verify", response_model=PaymentResponse)
async def verify_and_record_payment(
    data: PaymentVerify,
    order_id: UUID = Query(..., description="Internal order ID"),
    amount: Decimal = Query(..., gt=Decimal("0"), description="Expected amount in INR"),
    payment_type: PaymentType = Query(
        default=PaymentType.ADVANCE, description="Type of payment"
    ),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Verify Razorpay payment signature and record the payment.

    SECURITY: The `amount` parameter is the EXPECTED amount only.
    The actual recorded amount comes from Razorpay API verification.
    If Razorpay's amount doesn't match, the request is rejected.
    """
    logger.info(
        "Verifying payment",
        order_id=str(order_id),
        expected_amount=float(amount),
        razorpay_order_id=data.razorpay_order_id,
        agent=current_agent.name,
    )

    service = PaymentService(db)

    try:
        payment = await service.record_payment(
            order_id=order_id,
            amount=amount,
            payment_type=payment_type,
            razorpay_payment_id=data.razorpay_payment_id,
            razorpay_order_id=data.razorpay_order_id,
            razorpay_signature=data.razorpay_signature,
        )
        return PaymentResponse.model_validate(payment)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/generate-link")
async def generate_payment_link(
    order_id: UUID = Query(..., description="Internal order ID"),
    amount: Decimal = Query(..., gt=Decimal("0"), description="Amount in INR"),
    description: Optional[str] = Query(
        default="CarbonCraft Metal Card Payment", max_length=200
    ),
    expire_minutes: int = Query(default=60, ge=15, le=1440),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Generate a Razorpay payment link for sharing via WhatsApp.
    Returns the link and a pre-formatted WhatsApp message.
    """
    logger.info(
        "Generating payment link",
        order_id=str(order_id),
        amount=float(amount),
    )

    service = PaymentService(db)

    try:
        result = await service.generate_payment_link(
            order_id=order_id,
            amount=amount,
            description=description,
            expire_minutes=expire_minutes,
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("Payment link generation failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Razorpay error: {str(e)}",
        )


@router.get("/order/{order_id}", response_model=List[PaymentResponse])
async def get_order_payments(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get all payments for an order."""
    service = PaymentService(db)
    payments = await service.get_order_payments(order_id)
    return [PaymentResponse.model_validate(p) for p in payments]


@router.get("/{payment_id}", response_model=PaymentResponse)
async def get_payment(
    payment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get a specific payment by ID."""
    service = PaymentService(db)
    payment = await service.get_payment(payment_id)

    if not payment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )

    return PaymentResponse.model_validate(payment)


@router.post("/cod", response_model=PaymentResponse)
async def record_cod_payment(
    order_id: UUID = Query(..., description="Internal order ID"),
    amount: Decimal = Query(..., gt=Decimal("0"), description="Amount in INR"),
    notes: Optional[str] = Query(default=None, max_length=500),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Record a Cash on Delivery payment.
    Use this when order is delivered and COD payment is collected.
    """
    logger.info(
        "Recording COD payment",
        order_id=str(order_id),
        amount=float(amount),
    )

    service = PaymentService(db)

    try:
        payment = await service.record_cod_payment(
            order_id=order_id,
            amount=amount,
            notes=notes,
        )
        return PaymentResponse.model_validate(payment)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/bank-transfer", response_model=PaymentResponse)
async def record_bank_transfer(
    order_id: UUID = Query(..., description="Internal order ID"),
    amount: Decimal = Query(..., gt=Decimal("0"), description="Amount in INR"),
    payment_type: PaymentType = Query(
        default=PaymentType.ADVANCE, description="Type of payment"
    ),
    bank_reference: str = Query(..., max_length=100, description="Bank reference number"),
    upi_id: Optional[str] = Query(default=None, max_length=100),
    notes: Optional[str] = Query(default=None, max_length=500),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Record a manual bank transfer payment.
    Use this for UPI/NEFT/IMPS transfers received directly.
    """
    logger.info(
        "Recording bank transfer",
        order_id=str(order_id),
        amount=float(amount),
        bank_reference=bank_reference,
    )

    service = PaymentService(db)

    try:
        payment = await service.record_bank_transfer(
            order_id=order_id,
            amount=amount,
            payment_type=payment_type,
            bank_reference=bank_reference,
            upi_id=upi_id,
            notes=notes,
        )
        return PaymentResponse.model_validate(payment)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{payment_id}/refund", response_model=PaymentResponse)
async def process_refund(
    payment_id: UUID,
    amount: Optional[Decimal] = Query(
        default=None, gt=Decimal("0"), description="Refund amount (defaults to full)"
    ),
    reason: str = Query(default="Customer request", max_length=500),
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """
    Process a refund for a payment (admin only).
    Only works for Razorpay payments.
    """
    logger.info(
        "Processing refund",
        payment_id=str(payment_id),
        amount=float(amount) if amount else "full",
        reason=reason,
    )

    service = PaymentService(db)

    try:
        refund = await service.process_refund(
            payment_id=payment_id,
            amount=amount,
            reason=reason,
        )
        return PaymentResponse.model_validate(refund)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("Refund processing failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Refund error: {str(e)}",
        )
