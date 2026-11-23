"""
CarbonCraft AI System - Orders API Endpoints

Full order management API for the admin dashboard.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import inspect as sa_inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.crypto import decrypt_field
from app.core.database import get_db
from app.models.order import (
    CardType,
    Order,
    OrderCreatedByType,
    OrderStatus,
    PaymentStatus,
    ServiceType,
)
from app.models.order_audit_log import OrderAuditAction

# Brands whose website hosts the self-serve "complete your order" intake page, so a
# QR order on that brand can auto-send the customer the WhatsApp link. Both brands
# now have the page (carboncraft.in/card-details/... and metalexpress.in/...). The
# send still requires that brand's approved `card_details_request` WhatsApp template;
# until it exists the send fails gracefully (logged, order still created).
INTAKE_LINK_BRANDS = {"metalexpress", "carboncraft"}
from app.models.agent import Agent, AgentRole
from app.models.customer import Customer
from app.models.conversation import Conversation, ConversationChannel
from app.models.message import Message, MessageType, SenderType
from app.api.deps import get_current_agent
from app.schemas.order import (
    AgentBasic,
    BrandBasic,
    CustomerBasic,
    OrderCreate,
    OrderListResponse,
    OrderResponse,
    OrderStats,
    OrderStatusUpdate,
    OrderTrackingUpdate,
    OrderUpdate,
)
from app.schemas.shipment import ShipmentSummary
from app.services.order_payment_continuation import summary as payment_followup_summary
from app.services.order_service import OrderService
from app.services.order_validation_service import (
    OrderValidationError,
    order_validation_service,
)
from app.services.order_audit_service import order_audit_service

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Orders"])


class QrOrderCreate(BaseModel):
    """Agent records an order paid by UPI/QR in chat (the advance is held for
    supervisor verification; the customer fills the rest via the intake link)."""

    conversation_id: UUID
    card_type: CardType
    card_design: Optional[str] = Field(None, max_length=200)
    service_type: ServiceType = ServiceType.DIY
    total_amount: Decimal = Field(..., gt=Decimal("0"), description="Negotiated total price")
    advance_amount: Decimal = Field(
        default=Decimal("1000"), ge=Decimal("0"), description="Advance paid via QR (default ₹1000)"
    )
    upi_ref: Optional[str] = Field(None, max_length=100, description="UPI ref / UTR (optional)")


async def _save_outbound_message(
    db: AsyncSession,
    customer_id: UUID,
    content: str,
    whatsapp_message_id: Optional[str] = None,
    brand_id=None,
) -> Optional[Message]:
    """
    Save an outbound order notification to the conversation thread so it's visible
    in the dashboard. Delegates to the robust shared logger (finds or creates a
    valid brand-tagged conversation; never drops the message).
    """
    try:
        from app.services.whatsapp_service import WhatsAppService

        return await WhatsAppService().log_outbound_message(
            db,
            content=content,
            customer_id=customer_id,
            whatsapp_message_id=whatsapp_message_id,
            brand_id=brand_id,
        )
    except Exception as e:
        logger.error("Failed to save outbound message", customer_id=str(customer_id), error=str(e))
        return None


def _loaded_brand(order) -> Optional[BrandBasic]:
    """
    Return the order's brand as a schema, but ONLY if the relationship is already
    eager-loaded. Accessing an unloaded relationship in this sync helper would
    trigger a lazy load in an async context (MissingGreenlet). Endpoints that want
    the brand must selectinload(Order.brand); the rest safely get None.
    """
    try:
        if "brand" in sa_inspect(order).unloaded:
            return None
        brand = order.brand
    except Exception:
        return None
    if not brand:
        return None
    return BrandBasic(id=brand.id, slug=brand.slug, name=brand.name, color=brand.color)


def _loaded_shipment(order) -> Optional[ShipmentSummary]:
    """
    Return the order's consolidated shipment as a compact schema, but ONLY if the
    relationship is eager-loaded (avoids a lazy load in this sync helper / async
    context). Endpoints that want it must selectinload(Order.shipment).
    """
    try:
        if "shipment" in sa_inspect(order).unloaded:
            return None
        shipment = order.shipment
    except Exception:
        return None
    if not shipment:
        return None
    try:
        order_count = (
            len(shipment.orders) if "orders" not in sa_inspect(shipment).unloaded else 1
        )
    except Exception:
        order_count = 1
    return ShipmentSummary(
        provider=shipment.provider,
        id=shipment.id,
        shipment_number=shipment.shipment_number,
        status=shipment.status,
        payment_method=shipment.payment_method,
        awb_code=shipment.awb_code,
        courier_name=shipment.courier_name,
        label_url=shipment.label_url,
        manifest_url=shipment.manifest_url,
        invoice_url=shipment.invoice_url,
        sr_status_label=shipment.sr_status_label,
        edd=shipment.edd,
        pickup_token_number=shipment.pickup_token_number,
        pickup_scheduled_date=shipment.pickup_scheduled_date,
        last_error=shipment.last_error,
        order_count=order_count or 1,
    )


def _latest_payment_proof(order):
    try:
        if "attachments" in sa_inspect(order).unloaded:return None
        proofs=[a for a in (order.attachments or []) if a.is_payment_proof]
        pending=[a for a in proofs if a.storage_provider=='mira_payment_proof' and not a.payment_proof_reviewed_at and (a.receipt_metadata or {}).get('payment_state')!='failed']
        return max(pending or proofs,key=lambda a:(a.uploaded_at.isoformat() if a.uploaded_at else '',str(a.id))) if proofs else None
    except Exception:return None


def _payment_proof_url(order) -> Optional[str]:
    proof=_latest_payment_proof(order)
    if not proof:return None
    from app.services.file_service import FileService
    if proof.storage_provider=='mira_payment_proof':return f'/admin/files/{proof.id}/download'
    path=proof.public_url or proof.file_path or ''
    if path.startswith('uploads/'):return '/'+path
    return path if path.startswith(('/', 'http')) else '/'+path


def _order_to_response(order) -> OrderResponse:
    """Convert Order model to OrderResponse schema."""
    # Derive card_design from card_type if not explicitly set
    card_design = order.card_design or order.card_type.value

    # Build created_by_agent if available
    created_by_agent = None
    if order.created_by_agent:
        created_by_agent = AgentBasic(
            id=order.created_by_agent.id,
            name=order.created_by_agent.name,
        )

    # Agent QR/UPI order whose advance still needs supervisor verification.
    needs_payment_verification = bool(order.awaiting_payment_verification) and order.status not in (
        OrderStatus.CANCELLED,
        OrderStatus.REFUNDED,
    )

    return OrderResponse(
        id=order.id,
        order_number=order.order_number,
        status=order.status,
        service_type=order.service_type,
        payment_status=order.payment_status,
        customer=CustomerBasic(
            id=order.customer.id,
            name=order.customer.name,
            phone=order.customer.phone,
            email=order.customer.email,
        ),
        customer_id=order.customer_id,
        card_type=order.card_type,
        card_design=card_design,
        design_description=order.design_description,
        customization_notes=order.customization_notes,
        name_on_card=order.name_on_card,
        name_position=order.name_position,
        has_card_details=order.card_details_submitted_at is not None,
        card_engraving_note=order.card_engraving_note,
        card_member_since=order.card_member_since,
        card_details_submitted_at=order.card_details_submitted_at,
        payment_proof_url=_payment_proof_url(order),
        needs_payment_verification=needs_payment_verification,
        has_payment_proof=bool(order.has_payment_proof),
        payment_screenshot_verification_needed=bool(order.payment_screenshot_verification_needed) and order.status not in (OrderStatus.CANCELLED,OrderStatus.REFUNDED),
        payment_proof_attachment_id=getattr(_latest_payment_proof(order), 'id', None),
        payment_proof_received_at=getattr(_latest_payment_proof(order), 'uploaded_at', None),
        post_payment_followup=payment_followup_summary(
            order.__dict__.get('payments', [])),
        subtotal=order.subtotal,
        discount=order.discount,
        amount=order.amount,
        currency=order.currency, market=order.market, shipping_country=order.shipping_country,
        advance_amount=order.advance_amount,
        advance_paid=order.advance_paid,
        balance_paid=order.balance_paid,
        shipping_name=order.shipping_name,
        shipping_phone=order.shipping_phone,
        shipping_landmark=order.shipping_landmark,
        shipping_address=order.shipping_address,
        shipping_city=order.shipping_city,
        shipping_state=order.shipping_state,
        shipping_pincode=order.shipping_pincode,
        tracking_number=order.tracking_number,
        courier=order.courier,
        estimated_delivery=order.estimated_delivery,
        shipment_id=order.shipment_id,
        shipment=_loaded_shipment(order),
        razorpay_order_id=order.razorpay_order_id,
        razorpay_payment_id=order.razorpay_payment_id,
        created_at=order.created_at,
        updated_at=order.updated_at,
        confirmed_at=order.confirmed_at,
        shipped_at=order.shipped_at,
        delivered_at=order.delivered_at,
        source=order.source,
        conversation_id=order.conversation_id,
        agent_id=order.agent_id,
        is_priority=order.is_priority,
        flagged_for_review=order.flagged_for_review,
        flag_reason=order.flag_reason,
        created_by_type=order.created_by_type,
        created_by_agent=created_by_agent,
        brand=_loaded_brand(order),
    )


@router.get("", response_model=OrderListResponse)
async def list_orders(
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    status: Optional[OrderStatus] = Query(default=None),
    payment_status: Optional[PaymentStatus] = Query(default=None),
    search: Optional[str] = Query(default=None, description="Search by order number, name, phone"),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    source: Optional[str] = Query(default=None),
    needs_verification: Optional[bool] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get paginated list of orders with filters.

    - **page**: Page number (1-indexed)
    - **per_page**: Number of items per page (max 100)
    - **status**: Filter by order status
    - **payment_status**: Filter by payment status
    - **search**: Search by order number, customer name, or phone
    - **date_from**: Filter orders from this date
    - **date_to**: Filter orders until this date
    - **source**: Filter by source (website, whatsapp, instagram, dashboard)
    - **needs_verification**: Only agent QR orders awaiting supervisor payment verification
    """
    service = OrderService(db)
    orders, total = await service.list_orders(
        page=page,
        per_page=per_page,
        status=status,
        payment_status=payment_status,
        search=search,
        date_from=date_from,
        date_to=date_to,
        source=source,
        needs_verification=needs_verification,
    )

    total_pages = (total + per_page - 1) // per_page if total > 0 else 1

    return OrderListResponse(
        orders=[_order_to_response(o) for o in orders],
        total=total,
        page=page,
        per_page=per_page,
        total_pages=total_pages,
    )


@router.get("/stats", response_model=OrderStats)
async def get_order_stats(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get order statistics for dashboard."""
    service = OrderService(db)
    return await service.get_order_stats()


# ============== Agent Performance/Conversion Endpoints ==============
# NOTE: These MUST be defined BEFORE /{order_id} to avoid route conflicts

@router.get("/my-conversions", response_model=List[OrderResponse])
async def get_my_conversions(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
    days: int = Query(default=30, ge=1, le=365, description="Number of days to look back"),
):
    """
    Get orders created by the current agent (their conversions).

    This shows orders where the agent was the one who created the order,
    used for incentive tracking.
    """
    from datetime import timedelta

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    result = await db.execute(
        select(Order)
        .options(selectinload(Order.customer))
        .where(
            Order.created_by_agent_id == current_agent.id,
            Order.created_at >= cutoff,
        )
        .order_by(Order.created_at.desc())
    )
    orders = result.scalars().all()

    return [_order_to_response(o) for o in orders]


@router.get("/my-performance")
async def get_my_performance(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
    days: int = Query(default=30, ge=1, le=365, description="Number of days to look back"),
):
    """
    Get performance metrics for the current agent.

    Returns conversion counts, revenue generated, and other metrics
    for incentive calculation.
    """
    from datetime import timedelta
    from sqlalchemy import func
    from decimal import Decimal

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Get order stats for this agent
    result = await db.execute(
        select(
            func.count(Order.id).label("total_orders"),
            func.count(Order.id).filter(
                Order.payment_status.in_([PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID])
            ).label("paid_orders"),
            func.count(Order.id).filter(
                Order.status.in_([OrderStatus.CANCELLED, OrderStatus.REFUNDED])
            ).label("cancelled_orders"),
            func.coalesce(func.sum(Order.amount).filter(Order.currency == "INR"), Decimal("0")).label("total_revenue"),
            func.coalesce(
                func.sum(Order.amount).filter(
                    Order.currency == "INR",
                    Order.payment_status.in_([PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID])
                ),
                Decimal("0")
            ).label("paid_revenue"),
            func.count(Order.id).filter(Order.flagged_for_review == True).label("flagged_orders"),
        )
        .where(
            Order.created_by_agent_id == current_agent.id,
            Order.created_at >= cutoff,
        )
    )
    row = result.one()

    # Calculate conversion rate
    total = row.total_orders or 0
    paid = row.paid_orders or 0
    conversion_rate = (paid / total * 100) if total > 0 else 0

    # Calculate cancellation rate
    cancelled = row.cancelled_orders or 0
    cancellation_rate = (cancelled / total * 100) if total > 0 else 0

    return {
        "agent_id": str(current_agent.id),
        "agent_name": current_agent.name,
        "period_days": days,
        "metrics": {
            "total_orders_created": total,
            "paid_orders": paid,
            "cancelled_orders": cancelled,
            "flagged_orders": row.flagged_orders or 0,
            "conversion_rate": round(conversion_rate, 2),
            "cancellation_rate": round(cancellation_rate, 2),
            "total_revenue": float(row.total_revenue or 0),
            "paid_revenue": float(row.paid_revenue or 0),
        },
    }


@router.get("/flagged", response_model=List[OrderResponse])
async def get_flagged_orders(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
    limit: int = Query(default=50, le=200),
):
    """
    Get orders flagged for admin review.

    Only admins can view flagged orders.
    """
    if current_agent.role != AgentRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins can view flagged orders",
        )

    result = await db.execute(
        select(Order)
        .options(selectinload(Order.customer))
        .where(Order.flagged_for_review == True)
        .order_by(Order.created_at.desc())
        .limit(limit)
    )
    orders = result.scalars().all()

    return [_order_to_response(o) for o in orders]


@router.get("/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get a specific order by ID."""
    service = OrderService(db)
    order = await service.get_order(order_id)

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    return _order_to_response(order)


@router.get("/number/{order_number}", response_model=OrderResponse)
async def get_order_by_number(
    order_number: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get order by order number (e.g., CC-2512-0001)."""
    service = OrderService(db)
    order = await service.get_order_by_number(order_number)

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    return _order_to_response(order)


@router.get("/{order_id}/conversation")
async def get_order_conversation(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Find the customer's existing, correctly routed chat for this order."""
    from app.services.customer_order_context import order_conversation_context

    result = await db.execute(select(
        Order.id, Order.customer_id, Order.brand_id, Order.conversation_id,
    ).where(Order.id == order_id))
    order = result.one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return await order_conversation_context(db, order)


@router.get("/{order_id}/card-details")
async def get_order_card_details(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Reveal the decrypted card-engraving details for an order (agent action)."""
    order = await OrderService(db).get_order(order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return {
        "name_on_card": order.name_on_card,
        "card_number": decrypt_field(order.card_number_enc),
        "expiry": decrypt_field(order.card_expiry_enc),
        "cvv": decrypt_field(order.card_cvv_enc),
        "front_code": decrypt_field(order.card_front_code_enc),
        "member_since": order.card_member_since,
        "note": order.card_engraving_note,
        "submitted_at": order.card_details_submitted_at,
    }


@router.delete("/{order_id}/card-details")
async def delete_order_card_details(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Permanently delete the stored card-engraving details for an order (manual purge)."""
    order = await OrderService(db).get_order(order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    order.card_number_enc = None
    order.card_expiry_enc = None
    order.card_cvv_enc = None
    order.card_front_code_enc = None
    order.card_member_since = None
    order.card_engraving_note = None
    order.card_details_submitted_at = None
    order.updated_at = datetime.utcnow()
    await db.commit()
    logger.info(
        "Card engraving details deleted",
        order_id=str(order_id),
        agent=str(current_agent.id),
    )
    return {"success": True, "message": "Card details deleted"}


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order(
    data: OrderCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Create a new order.

    Agents (non-admin) can only create orders for conversations they are assigned to.
    Admins can create orders for any customer.

    Either provide `customer_id` for existing customer, or provide
    `customer_name` and `customer_phone` to create/lookup customer.

    If `send_whatsapp_payment` is True, sends a WhatsApp payment request
    to the customer with Razorpay payment link (24 hour expiry).
    """
    from app.services.whatsapp_payment_service import WhatsAppPaymentService, WhatsAppPaymentError

    # Get client IP for audit logging
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    # Capture the agent id into a plain local up front. In the IntegrityError retry
    # path below we call db.rollback(), which expires the ORM-bound current_agent;
    # touching any of its attributes afterwards lazy-loads in an async context and
    # raises MissingGreenlet (the cause of the 500s on order create). Use this local
    # after any rollback instead of current_agent.id.
    agent_id = current_agent.id

    logger.info(
        "Creating order",
        agent_id=str(current_agent.id),
        agent_role=current_agent.role.value,
        card_design=data.card_design,
        service_type=data.service_type,
        source=data.source,
        conversation_id=str(data.conversation_id) if data.conversation_id else None,
        send_whatsapp_payment=data.send_whatsapp_payment,
    )

    # Validation for order creation
    validation_warnings = []

    # For non-admin agents with conversation_id, validate the assignment
    if current_agent.role != AgentRole.ADMIN and data.conversation_id and data.customer_id:
        try:
            _, validation_warnings = await order_validation_service.validate_agent_order_creation(
                db=db,
                agent=current_agent,
                conversation_id=data.conversation_id,
                customer_id=data.customer_id,
            )
            logger.info(
                "Order validation passed",
                agent_id=str(current_agent.id),
                warnings=validation_warnings,
            )
        except OrderValidationError as e:
            logger.warning(
                "Order validation failed",
                agent_id=str(current_agent.id),
                error_code=e.code,
                error_message=e.message,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=e.message,
            )
    elif current_agent.role != AgentRole.ADMIN and not data.conversation_id:
        # Non-admin agent creating order without conversation - flag for review
        validation_warnings.append("NO_CONVERSATION_LINKED")
        logger.info(
            "Agent creating order without conversation - will be flagged",
            agent_id=str(current_agent.id),
        )

    service = OrderService(db)

    try:
        order = await service.create_order(data)

        # Set the agent tracking fields on the order
        # Determine created_by_type based on source
        if data.source == "website":
            order.created_by_type = OrderCreatedByType.WEBSITE
        elif data.source == "dashboard":
            order.created_by_type = OrderCreatedByType.AGENT
            order.created_by_agent_id = current_agent.id
        else:
            order.created_by_type = OrderCreatedByType.SYSTEM

        # Also set agent_id as the assigned agent
        order.agent_id = current_agent.id
        order.creation_ip_address = client_ip

        # Check if order should be flagged based on validation warnings
        if validation_warnings:
            should_flag, flag_reason = order_validation_service.should_flag_order(validation_warnings)
            if should_flag:
                order.flagged_for_review = True
                order.flag_reason = flag_reason
                logger.warning(
                    "Order flagged for review",
                    order_id=str(order.id),
                    reason=flag_reason,
                )

        await db.commit()

        # Reload order with customer relationship to avoid lazy load issues
        order_with_customer = await db.execute(
            select(Order)
            .options(selectinload(Order.customer))
            .where(Order.id == order.id)
        )
        order = order_with_customer.scalar_one()

        # Create audit log for order creation
        await order_audit_service.log_order_created(
            db=db,
            order_id=order.id,
            agent_id=current_agent.id,
            order_data={
                "order_number": order.order_number,
                "customer_id": str(order.customer_id),
                "conversation_id": str(order.conversation_id) if order.conversation_id else None,
                "amount": float(order.amount) if order.amount else 0,
                "card_type": order.card_type.value if order.card_type else None,
                "source": data.source,
                "created_by_type": order.created_by_type.value,
                "validation_warnings": validation_warnings,
            },
            ip_address=client_ip,
            user_agent=user_agent,
        )
        await db.commit()

        # Send WhatsApp payment request if requested
        if data.send_whatsapp_payment and order.customer:
            try:
                # Send advance payment request (not balance - balance is collected later)
                advance_amount = float(order.advance_amount or 0)
                total_amount = float(order.amount or 0)

                # Payment amount is the advance amount (first payment to collect)
                payment_amount = advance_amount if advance_amount > 0 else total_amount

                if payment_amount > 0:
                    whatsapp_service = WhatsAppPaymentService(db)

                    # Map card_type to product_type for WhatsApp payment
                    product_type_map = {
                        "matte_black": "matte_black_metal",
                        "glossy": "glossy_metal",
                        "gold": "gold_metal",
                        "rose_gold": "rose_gold_metal",
                        "custom": "custom_design",
                    }
                    product_type = product_type_map.get(
                        order.card_type.value if order.card_type else "matte_black",
                        "matte_black_metal"
                    )

                    # Send WhatsApp advance payment request with 24 hour expiry
                    await whatsapp_service.send_advance_payment_request(
                        order_id=order.id,
                        advance_amount=payment_amount,
                        product_type=product_type,
                        expiry_minutes=1440,  # 24 hours (maximum)
                    )

                    logger.info(
                        "WhatsApp advance payment request sent",
                        order_id=str(order.id),
                        order_number=order.order_number,
                        advance_amount=payment_amount,
                        total_amount=total_amount,
                    )
                else:
                    logger.info(
                        "Skipping WhatsApp payment - no amount to collect",
                        order_id=str(order.id),
                        total_amount=total_amount,
                    )

            except WhatsAppPaymentError as e:
                # Log error but don't fail the order creation
                logger.error(
                    "Failed to send WhatsApp payment request",
                    order_id=str(order.id),
                    error=e.message,
                    error_code=e.error_code,
                )
            except Exception as e:
                logger.error(
                    "Unexpected error sending WhatsApp payment",
                    order_id=str(order.id),
                    error=str(e),
                )

        return _order_to_response(order)
    except IntegrityError as e:
        await db.rollback()
        # Check if it's a duplicate order number error
        if "ix_orders_order_number" in str(e) or "order_number" in str(e).lower():
            logger.warning(
                "Order number collision detected, retrying with new number",
                agent_id=str(agent_id),
                error=str(e),
            )
            # Retry once with a fresh order number
            try:
                service = OrderService(db)
                order = await service.create_order(data)

                # Re-apply agent tracking fields
                if data.source == "website":
                    order.created_by_type = OrderCreatedByType.WEBSITE
                elif data.source == "dashboard":
                    order.created_by_type = OrderCreatedByType.AGENT
                    order.created_by_agent_id = agent_id
                else:
                    order.created_by_type = OrderCreatedByType.SYSTEM

                order.agent_id = agent_id
                order.creation_ip_address = client_ip

                if validation_warnings:
                    should_flag, flag_reason = order_validation_service.should_flag_order(validation_warnings)
                    if should_flag:
                        order.flagged_for_review = True
                        order.flag_reason = flag_reason

                await db.commit()

                # Reload with customer
                order_with_customer = await db.execute(
                    select(Order)
                    .options(selectinload(Order.customer))
                    .where(Order.id == order.id)
                )
                order = order_with_customer.scalar_one()

                return _order_to_response(order)
            except IntegrityError:
                await db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Failed to create order due to concurrent order creation. Please try again.",
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Database constraint violation: {str(e)}",
            )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post("/record-qr-order", status_code=status.HTTP_201_CREATED)
async def record_qr_order(
    data: QrOrderCreate,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    One-tap intake for an order paid by UPI/QR in a WhatsApp chat (the ~70-80% that
    never reached the dashboard). The agent enters only what they know — product,
    negotiated total, advance (default ₹1,000), service type — and this:

    1. Creates the Order (status=PENDING, source=DASHBOARD, created_by=AGENT, brand
       derived from the conversation), linked to the customer + conversation.
    2. Records the advance as a PENDING Payment ledger row — UNVERIFIED, so it sits
       in the "Needs verification" queue until a supervisor confirms the screenshot.
    3. Auto-sends the customer the self-serve "complete your order" WhatsApp link
       (brands with an intake page only — MetalExpress for now).

    The customer then fills shipping + engraving + uploads the payment screenshot;
    a supervisor verifies it to make the order live.
    """
    from app.models.brand import Brand
    from app.models.payment import PaymentMethod
    from app.services.payment_service import PaymentService
    from app.api.website.orders import send_card_details_link, _make_card_link_token

    conv = (
        await db.execute(select(Conversation).where(Conversation.id == data.conversation_id))
    ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if conv.brand_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conversation has no brand — cannot record a tracked order",
        )

    order_data = OrderCreate(
        customer_id=conv.customer_id,
        conversation_id=conv.id,
        brand_id=conv.brand_id,
        card_type=data.card_type,
        service_type=data.service_type,
        card_design=data.card_design,
        subtotal=data.total_amount,
        payment_option="advance",
        advance_payment=data.advance_amount,
        source="dashboard",
    )

    service = OrderService(db)
    try:
        try:
            order = await service.create_order(order_data, agent_id=current_agent.id)
        except IntegrityError:
            # Order-number collision (MAX+1 race) — retry once with a fresh number.
            await db.rollback()
            order = await service.create_order(order_data, agent_id=current_agent.id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # Agent-creation tracking (create_order doesn't set these).
    order.created_by_type = OrderCreatedByType.AGENT
    order.created_by_agent_id = current_agent.id
    order.agent_id = current_agent.id
    await db.commit()
    order_id = order.id  # plain value — survives the expire_all() before the reload

    # Advance held UNVERIFIED until a supervisor confirms the payment screenshot.
    if data.advance_amount and data.advance_amount > 0:
        try:
            await PaymentService(db).record_pending_advance(
                order.id,
                data.advance_amount,
                method=PaymentMethod.UPI,
                upi_id=data.upi_ref,
                notes="QR/UPI advance in chat — awaiting verification",
            )
            order.awaiting_payment_verification = True
            await db.commit()
        except ValueError as e:
            logger.warning("QR advance record failed", order=order.order_number, error=str(e))

    # Auto-send the intake link (brands with an intake page only).
    token = _make_card_link_token(order.id)
    link_sent = False
    brand = (
        await db.execute(select(Brand).where(Brand.id == order.brand_id))
    ).scalar_one_or_none()
    if brand and brand.slug in INTAKE_LINK_BRANDS:
        try:
            link_sent = await send_card_details_link(db, order)
        except Exception as e:
            logger.warning("QR order intake-link send failed", order=order.order_number, error=str(e))

    logger.info(
        "QR order recorded",
        order_number=order.order_number,
        agent_id=str(current_agent.id),
        brand=brand.slug if brand else None,
        link_sent=link_sent,
    )

    # Expire the identity map so the reload reflects the just-added pending payment
    # (the cached order's payments collection is otherwise stale under expire_on_commit=False).
    db.expire_all()
    order = await service.get_order(order_id)
    return {
        "success": True,
        "order": _order_to_response(order),
        "card_link_token": token,
        "link_sent": link_sent,
    }


@router.patch("/{order_id}", response_model=OrderResponse)
async def update_order(
    order_id: UUID,
    data: OrderUpdate,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Update order fields."""
    logger.info(
        "Updating order",
        order_id=str(order_id),
        updates=data.model_dump(exclude_unset=True),
    )

    service = OrderService(db)

    try:
        order = await service.update_order(order_id, data)
        return _order_to_response(order)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.patch("/{order_id}/status", response_model=OrderResponse)
async def update_order_status(
    order_id: UUID,
    data: OrderStatusUpdate,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Update order status.

    Also sets appropriate timestamps (confirmed_at, shipped_at, etc.)
    When status is 'shipped' and tracking_number is provided, sends WhatsApp notification.
    """
    from app.integrations.whatsapp_client import WhatsAppClient, WhatsAppAPIError

    logger.info(
        "Updating order status",
        order_id=str(order_id),
        new_status=data.status.value,
        tracking_number=data.tracking_number,
    )

    service = OrderService(db)

    # Get the order to check payment status before shipping
    order = await service.get_order(order_id)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    # Block shipping if balance is not paid (COD collects on delivery, so it ships unpaid).
    if data.status == OrderStatus.SHIPPED and not order.is_fully_paid and not order.is_cod:
        balance_due = order.balance_due
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot ship order - balance due: {order.currency} {balance_due:,.2f}. Please collect remaining payment first.",
        )

    try:
        # If shipping with tracking number, use the add_tracking method
        if data.status.value == "shipped" and data.tracking_number:
            order = await service.add_tracking(
                order_id=order_id,
                tracking_number=data.tracking_number,
                courier="Delhivery",  # Default courier
                agent_id=current_agent.id,
            )

            # Send WhatsApp tracking notification to customer
            try:
                whatsapp = WhatsAppClient()
                customer_phone = order.customer.phone
                customer_name = order.customer.name or "Customer"
                tracking_message = (
                    f"🚚 *Your Order Has Shipped!*\n\n"
                    f"Hi {customer_name}!\n\n"
                    f"Great news! Your order *{order.order_number}* is on its way! 🎉\n\n"
                    f"📦 *Tracking Details:*\n"
                    f"• Tracking #: {data.tracking_number}\n\n"
                    f"🔗 *Track your package:*\n"
                    f"https://shiprocket.co/tracking/{data.tracking_number}\n\n"
                    f"_CarbonCraft - Premium Metal Cards_ ✨"
                )

                try:
                    # Try to send template message first
                    result = await whatsapp.send_tracking_notification(
                        to=customer_phone,
                        customer_name=customer_name,
                        order_number=order.order_number,
                        tracking_number=data.tracking_number,
                    )

                    # Save to inbox
                    whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                    await _save_outbound_message(
                        db=db,
                        customer_id=order.customer.id,
                        content=f"{tracking_message}\n\n[Template: tracking]",
                        whatsapp_message_id=whatsapp_msg_id,
                        brand_id=order.brand_id,
                    )

                    logger.info(
                        "Tracking template notification sent successfully",
                        order_id=str(order_id),
                        customer_phone=customer_phone,
                    )
                except WhatsAppAPIError as template_error:
                    # If template fails (not approved yet), send regular text message
                    if template_error.error_code == 132001:
                        logger.warning(
                            "Template not approved, sending text message instead",
                            order_id=str(order_id),
                        )
                        result = await whatsapp.send_text_message(
                            to=customer_phone,
                            message=tracking_message,
                        )

                        # Save to inbox
                        whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                        await _save_outbound_message(
                            db=db,
                            customer_id=order.customer.id,
                            content=tracking_message,
                            whatsapp_message_id=whatsapp_msg_id,
                            brand_id=order.brand_id,
                        )

                        logger.info(
                            "Tracking text notification sent successfully",
                            order_id=str(order_id),
                            customer_phone=customer_phone,
                        )
                    else:
                        raise  # Re-raise if it's a different error

            except WhatsAppAPIError as e:
                logger.error(
                    "Failed to send tracking notification",
                    order_id=str(order_id),
                    error=e.message,
                    error_code=e.error_code,
                )
            except Exception as e:
                logger.error(
                    "Unexpected error sending tracking notification",
                    order_id=str(order_id),
                    error=str(e),
                )
        else:
            # Regular status update
            order = await service.update_status(
                order_id=order_id,
                status=data.status,
                notes=data.notes,
                agent_id=current_agent.id,
            )

        return _order_to_response(order)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.patch("/{order_id}/tracking", response_model=OrderResponse)
async def add_order_tracking(
    order_id: UUID,
    data: OrderTrackingUpdate,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Add tracking information and mark order as shipped.

    Also sends WhatsApp tracking notification to the customer using
    the 'tracking' template with order details and tracking link.
    """
    from app.integrations.whatsapp_client import WhatsAppClient, WhatsAppAPIError

    logger.info(
        "Adding tracking to order",
        order_id=str(order_id),
        tracking_number=data.tracking_number,
        courier=data.courier,
    )

    service = OrderService(db)

    # Get the order to check payment status before shipping
    order = await service.get_order(order_id)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    # Block shipping if balance is not paid (COD collects on delivery, so it ships unpaid).
    if not order.is_fully_paid and not order.is_cod:
        balance_due = order.balance_due
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot ship order - balance due: {order.currency} {balance_due:,.2f}. Please collect remaining payment first.",
        )

    try:
        order = await service.add_tracking(
            order_id=order_id,
            tracking_number=data.tracking_number,
            courier=data.courier,
            agent_id=current_agent.id,
        )

        # Send WhatsApp tracking notification to customer
        try:
            whatsapp = WhatsAppClient()
            customer_phone = order.customer.phone
            customer_name = order.customer.name or "Customer"
            tracking_message = (
                f"🚚 *Your Order Has Shipped!*\n\n"
                f"Hi {customer_name}!\n\n"
                f"Great news! Your order *{order.order_number}* is on its way! 🎉\n\n"
                f"📦 *Tracking Details:*\n"
                f"• Courier: {data.courier or 'Delhivery'}\n"
                f"• Tracking #: {data.tracking_number}\n\n"
                f"🔗 *Track your package:*\n"
                f"https://shiprocket.co/tracking/{data.tracking_number}\n\n"
                f"_CarbonCraft - Premium Metal Cards_ ✨"
            )

            try:
                # Try to send template message first
                result = await whatsapp.send_tracking_notification(
                    to=customer_phone,
                    customer_name=customer_name,
                    order_number=order.order_number,
                    tracking_number=data.tracking_number,
                )

                # Save to inbox
                whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                await _save_outbound_message(
                    db=db,
                    customer_id=order.customer.id,
                    content=f"{tracking_message}\n\n[Template: tracking]",
                    whatsapp_message_id=whatsapp_msg_id,
                    brand_id=order.brand_id,
                )

                logger.info(
                    "Tracking template notification sent successfully",
                    order_id=str(order_id),
                    customer_phone=customer_phone,
                )
            except WhatsAppAPIError as template_error:
                # If template fails (not approved yet), send regular text message
                if template_error.error_code == 132001:
                    logger.warning(
                        "Template not approved, sending text message instead",
                        order_id=str(order_id),
                    )
                    result = await whatsapp.send_text_message(
                        to=customer_phone,
                        message=tracking_message,
                    )

                    # Save to inbox
                    whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                    await _save_outbound_message(
                        db=db,
                        customer_id=order.customer.id,
                        content=tracking_message,
                        whatsapp_message_id=whatsapp_msg_id,
                        brand_id=order.brand_id,
                    )

                    logger.info(
                        "Tracking text notification sent successfully",
                        order_id=str(order_id),
                        customer_phone=customer_phone,
                    )
                else:
                    raise  # Re-raise if it's a different error

        except WhatsAppAPIError as e:
            # Log error but don't fail the request - tracking was still added
            logger.error(
                "Failed to send tracking notification",
                order_id=str(order_id),
                error=e.message,
                error_code=e.error_code,
            )
        except Exception as e:
            logger.error(
                "Unexpected error sending tracking notification",
                order_id=str(order_id),
                error=str(e),
            )

        return _order_to_response(order)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.get("/customer/{customer_id}", response_model=List[OrderResponse])
async def get_customer_orders(
    customer_id: UUID,
    brand_id: Optional[UUID] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get all orders for a specific customer, optionally scoped to one brand."""
    from app.services.customer_order_context import list_customer_orders
    orders = await list_customer_orders(db, customer_id, brand_id)
    return [_order_to_response(o) for o in orders]


@router.get("/conversation/{conversation_id}", response_model=Optional[OrderResponse])
async def get_conversation_order(
    conversation_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get order linked to a conversation (if any)."""
    service = OrderService(db)
    order = await service.get_order_for_conversation(conversation_id)

    if order:
        return _order_to_response(order)
    return None


@router.get("/agent/{agent_id}/performance")
async def get_agent_performance(
    agent_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
    days: int = Query(default=30, ge=1, le=365, description="Number of days to look back"),
):
    """
    Get performance metrics for a specific agent.

    Only admins can view other agents' performance.
    Agents can only view their own performance (use /my-performance).
    """
    # Check permissions
    if current_agent.role != AgentRole.ADMIN and current_agent.id != agent_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only view your own performance. Use /my-performance instead.",
        )

    from datetime import timedelta
    from sqlalchemy import func
    from decimal import Decimal

    # Get the target agent
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    target_agent = result.scalar_one_or_none()

    if not target_agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        )

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Get order stats
    result = await db.execute(
        select(
            func.count(Order.id).label("total_orders"),
            func.count(Order.id).filter(
                Order.payment_status.in_([PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID])
            ).label("paid_orders"),
            func.count(Order.id).filter(
                Order.status.in_([OrderStatus.CANCELLED, OrderStatus.REFUNDED])
            ).label("cancelled_orders"),
            func.coalesce(func.sum(Order.amount).filter(Order.currency == "INR"), Decimal("0")).label("total_revenue"),
            func.coalesce(
                func.sum(Order.amount).filter(
                    Order.currency == "INR",
                    Order.payment_status.in_([PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID])
                ),
                Decimal("0")
            ).label("paid_revenue"),
            func.count(Order.id).filter(Order.flagged_for_review == True).label("flagged_orders"),
        )
        .where(
            Order.created_by_agent_id == agent_id,
            Order.created_at >= cutoff,
        )
    )
    row = result.one()

    total = row.total_orders or 0
    paid = row.paid_orders or 0
    cancelled = row.cancelled_orders or 0
    conversion_rate = (paid / total * 100) if total > 0 else 0
    cancellation_rate = (cancelled / total * 100) if total > 0 else 0

    return {
        "agent_id": str(target_agent.id),
        "agent_name": target_agent.name,
        "agent_email": target_agent.email,
        "agent_role": target_agent.role.value,
        "period_days": days,
        "metrics": {
            "total_orders_created": total,
            "paid_orders": paid,
            "cancelled_orders": cancelled,
            "flagged_orders": row.flagged_orders or 0,
            "conversion_rate": round(conversion_rate, 2),
            "cancellation_rate": round(cancellation_rate, 2),
            "total_revenue": float(row.total_revenue or 0),
            "paid_revenue": float(row.paid_revenue or 0),
        },
    }


@router.post("/{order_id}/send-balance-payment")
async def send_balance_payment_request(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Send WhatsApp balance payment request to customer.

    Sends an interactive payment message via WhatsApp for the remaining
    balance amount using Razorpay integration.
    """
    from app.services.whatsapp_payment_service import WhatsAppPaymentService, WhatsAppPaymentError

    # Get order with customer
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.customer))
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    if not order.customer:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order has no customer associated",
        )

    # Check if there's a balance to collect
    balance_due = order.balance_due
    if balance_due <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order is already fully paid",
        )

    try:
        whatsapp_service = WhatsAppPaymentService(db)
        result = await whatsapp_service.send_balance_payment_request(
            order_id=order_id,
            expiry_minutes=1440,  # 24 hours
        )

        logger.info(
            "WhatsApp balance payment request sent",
            order_id=str(order_id),
            order_number=order.order_number,
            balance_due=float(balance_due),
            agent_id=str(current_agent.id),
        )

        return {
            "status": "success",
            "message": f"Balance payment request sent for {order.currency} {balance_due:,.2f}",
            "order_id": str(order_id),
            "balance_due": float(balance_due),
        }

    except WhatsAppPaymentError as e:
        logger.error(
            "Failed to send balance payment request",
            order_id=str(order_id),
            error=e.message,
            error_code=e.error_code,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to send payment request: {e.message}",
        )
    except Exception as e:
        logger.error(
            "Unexpected error sending balance payment request",
            order_id=str(order_id),
            error=str(e),
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to send payment request. Please try again.",
        )


@router.post("/{order_id}/clear-flag")
async def clear_order_flag(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Clear the review flag on an order after admin review.

    Only admins can clear flags.
    """
    if current_agent.role != AgentRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins can clear order flags",
        )

    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    old_flag_reason = order.flag_reason
    order.flagged_for_review = False
    order.flag_reason = None
    order.verified_by_agent_id = current_agent.id

    # Log the action
    await order_audit_service.log_action(
        db=db,
        order_id=order_id,
        action=OrderAuditAction.FLAG_CLEARED,
        agent_id=current_agent.id,
        description=f"Flag cleared by admin. Previous reason: {old_flag_reason}",
        old_value={"flagged": True, "reason": old_flag_reason},
        new_value={"flagged": False, "verified_by": str(current_agent.id)},
    )

    await db.commit()

    return {
        "status": "success",
        "message": "Order flag cleared",
        "order_id": str(order_id),
        "verified_by": current_agent.name,
    }


class PaymentProofVerification(BaseModel):
    proof_attachment_id: Optional[UUID] = None


@router.post("/{order_id}/verify-payment", response_model=OrderResponse)
async def verify_order_payment(
    order_id: UUID,
    evidence: Optional[PaymentProofVerification] = None,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Supervisor verifies a QR/UPI advance after reviewing the customer's payment
    screenshot. Flips the pending advance to verified, marks the order paid, and
    moves it out of the "Needs verification" queue into the live pipeline.

    Admin-only — this is the fraud gate against faked screenshots.
    """
    from app.models.payment import PaymentType, TransactionStatus
    from app.services.payment_service import PaymentService

    if current_agent.role != AgentRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only supervisors (admins) can verify payments",
        )

    service = OrderService(db)
    order = await service.get_order(order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    pending = next(
        (
            p
            for p in (order.payments or [])
            if p.status == TransactionStatus.PENDING and p.payment_type != PaymentType.REFUND
        ),
        None,
    )
    if pending is None:
        proof_id = evidence.proof_attachment_id if evidence else None
        if proof_id:
            from app.models.order_attachment import OrderAttachment
            proof = await db.get(OrderAttachment, proof_id)
            if (proof and proof.order_id == order.id and proof.is_payment_proof
                and proof.payment_proof_reviewed_at
                and any((p.gateway_response or {}).get('post_payment_followup') for p in (order.payments or []))):
                return _order_to_response(order)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No pending payment to verify for this order",
        )

    from app.models.order_attachment import OrderAttachment
    selected_id=evidence.proof_attachment_id if evidence else getattr(_latest_payment_proof(order),'id',None)
    if selected_id:
        selected=await db.get(OrderAttachment,selected_id)
        if not selected or selected.order_id!=order.id or not selected.is_payment_proof:
            raise HTTPException(409,'Select a payment screenshot belonging to this order')
    await PaymentService(db).verify_payment(pending.id, current_agent.id, proof_attachment_id=selected_id)
    # Wake the durable event after accounting commits. Recovery also polls it.
    try:
        from app.queue.client import enqueue
        await enqueue("continue_verified_payment_task", str(pending.id))
    except Exception:
        logger.warning("Verified-payment continuation will use durable recovery", order_id=str(order_id))
    if selected_id:
        from app.services.order_payment_proofs import mark_reviewed
        await mark_reviewed(db,order_id,attachment_id=selected_id)
        await db.commit()

    # Best-effort audit trail (skip cleanly if the enum value isn't defined).
    try:
        action = getattr(OrderAuditAction, "PAYMENT_VERIFIED", None)
        if action is not None:
            await order_audit_service.log_action(
                db=db,
                order_id=order_id,
                action=action,
                agent_id=current_agent.id,
                description=f"QR/UPI advance ₹{pending.amount:,.0f} verified by supervisor",
            )
            await db.commit()
    except Exception:
        pass

    logger.info(
        "QR order payment verified",
        order_id=str(order_id),
        order_number=order.order_number,
        agent_id=str(current_agent.id),
    )

    await db.refresh(order)
    order = await service.get_order(order_id)
    return _order_to_response(order)


@router.post("/{order_id}/payment-proofs/{attachment_id}/review", response_model=OrderResponse)
async def review_recorded_payment_proof(order_id: UUID, attachment_id: UUID, db=Depends(get_db), current_agent=Depends(get_current_agent)):
    from app.models.order_attachment import OrderAttachment
    from app.services.order_payment_proofs import mark_reviewed
    if current_agent.role != AgentRole.ADMIN:raise HTTPException(403,'Only supervisors can review payment screenshots')
    service=OrderService(db);order=await service.get_order(order_id)
    if not order:raise HTTPException(404,'Order not found')
    att=await db.get(OrderAttachment,attachment_id)
    if not att or att.order_id!=order.id or not att.is_payment_proof:raise HTTPException(404,'Payment screenshot not found')
    if order.awaiting_payment_verification or not order.is_fully_paid:raise HTTPException(409,'Verify or record the actual received payment before marking this screenshot reviewed')
    await mark_reviewed(db,order.id,attachment_id=att.id)
    await order_audit_service.log_action(db,order.id,OrderAuditAction.DETAILS_UPDATED,current_agent.id,
        'Payment screenshot reviewed against the recorded paid order; no additional funds recorded.',new_value={'attachment_id':str(att.id)})
    await db.commit()
    await db.refresh(order)
    return _order_to_response(await service.get_order(order_id))
