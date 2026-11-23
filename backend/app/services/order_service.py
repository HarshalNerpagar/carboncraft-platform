"""
CarbonCraft AI System - Order Management Service

Handles all order-related business logic including creation, updates,
status management, and statistics.
"""

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.brand import Brand
from app.models.customer import Customer
from app.models.shipment import Shipment
from app.models.order import (
    Order,
    OrderCreatedByType,
    OrderSource,
    OrderStatus,
    PaymentStatus,
    ServiceType,
)
from app.schemas.order import OrderCreate, OrderStats, OrderUpdate
from app.services.lead_scoring_service import score_order_event
from app.utils.phone import normalize_phone_for_db


class OrderService:
    """Service for managing orders."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def generate_order_number(self, brand_prefix: str = "CC") -> str:
        """
        Generate unique order number: <PREFIX>-YYMM-NNNN
        Example: CC-2512-0001 (CarbonCraft), ME-2512-0001 (MetalExpress)

        Numbering is per-brand-prefix (each brand has its own sequence).
        Uses MAX(order_number) to find the highest existing number,
        which is more reliable than COUNT for handling gaps and race conditions.
        """
        now = datetime.utcnow()
        prefix = f"{brand_prefix}-{now.strftime('%y%m')}-"
        # All creation paths share this transaction lock, including concurrent
        # storefront and conversational checkout. Keep it until INSERT commits.
        await self.db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                              {"key": "order-number:" + prefix})

        # Get the maximum order number for this month prefix
        # Extract the numeric part and find max
        result = await self.db.execute(
            select(func.max(Order.order_number))
            .where(Order.order_number.like(f"{prefix}%"))
        )
        max_order_number = result.scalar_one_or_none()

        if max_order_number:
            # Extract the numeric part (last 4 digits after the prefix)
            try:
                last_num = int(max_order_number.split('-')[-1])
                new_num = last_num + 1
            except (ValueError, IndexError):
                # Fallback to count-based if parsing fails
                count_result = await self.db.execute(
                    select(func.count(Order.id))
                    .where(Order.order_number.like(f"{prefix}%"))
                )
                new_num = (count_result.scalar_one() or 0) + 1
        else:
            new_num = 1

        return f"{prefix}{new_num:04d}"

    async def create_order(
        self,
        data: OrderCreate,
        agent_id: Optional[uuid.UUID] = None,
        enrich_if_exists: bool = True,
    ) -> Order:
        """
        Create a new order.

        Idempotent on razorpay_order_id: if an order already exists for that Razorpay
        order, this returns it instead of creating a duplicate (the website callback and
        the Razorpay webhook race on the same payment). `enrich_if_exists` controls what
        happens to that existing row: the website finalize passes True (it has the full
        cart, so it ENRICHES the webhook's "details pending" placeholder); the webhook
        passes False (it has only minimal data, so it must NEVER downgrade a real order).
        """

        # Get or create customer
        if data.customer_id:
            customer_id = data.customer_id
        else:
            # Normalize human input to explicit international format for exact lookup
            normalized_phone = normalize_phone_for_db(data.customer_phone) if data.customer_phone else None

            # Find existing customer by phone or create new. Only dedupe when we
            # actually have a phone — matching on NULL would collide with the many
            # phone-less (e.g. Instagram) customers and raise MultipleResultsFound.
            # Use first() (not scalar_one_or_none) so any legacy duplicate phones
            # can't crash order creation either.
            customer = None
            if normalized_phone:
                result = await self.db.execute(
                    select(Customer).where(Customer.phone == normalized_phone).limit(1)
                )
                customer = result.scalars().first()

            if not customer:
                customer = Customer(
                    phone=normalized_phone,
                    name=data.customer_name,
                    email=data.customer_email,
                )
                self.db.add(customer)
                await self.db.flush()
            else:
                # Fill in details the customer was missing (e.g. a webhook auto-capture
                # created them phone-only -> "Unknown"; the website finalize now supplies
                # the real name/email). Never overwrite an existing value.
                if data.customer_name and not customer.name:
                    customer.name = data.customer_name
                if data.customer_email and not customer.email:
                    customer.email = data.customer_email

            customer_id = customer.id

        # Calculate pricing - support both subtotal and unit_price * quantity
        discount = data.discount_amount if data.discount_amount is not None else data.discount
        if data.subtotal is not None:
            subtotal = data.subtotal
        elif data.unit_price is not None:
            subtotal = data.unit_price * data.quantity
        else:
            # Default pricing based on card type
            from app.schemas.order import get_card_price
            base_price = get_card_price(data.card_type)
            subtotal = base_price * data.quantity

        total = subtotal - discount

        # A supplied provider ID alone is not proof of payment for the new website.
        paid_on_create = bool(data.razorpay_payment_id) and not data.website_payment_unverified
        # Determine advance and balance based on payment option or explicit advance_payment
        if data.advance_payment is not None and data.advance_payment > 0:
            # Dashboard provides explicit advance payment amount (amount TO BE collected, not already paid)
            advance_amount = data.advance_payment
            advance_paid = Decimal("0")  # Not paid yet - will be collected via WhatsApp
            balance_amount = total - advance_amount
            payment_status = PaymentStatus.PENDING  # Waiting for advance payment
        elif data.payment_option == "full":
            advance_amount = total
            balance_amount = Decimal("0")
            advance_paid = total if paid_on_create else Decimal("0")
            payment_status = PaymentStatus.FULLY_PAID if paid_on_create else PaymentStatus.PENDING
        elif data.payment_option == "cod":
            # COD still takes a compulsory online advance (the website's tier deposit
            # when provided, legacy ₹1,000 otherwise); only the remaining (surcharged)
            # balance is collected in cash on delivery.
            advance_amount = data.website_advance_amount or Decimal("1000")
            balance_amount = total - advance_amount
            advance_paid = advance_amount if paid_on_create else Decimal("0")
            payment_status = PaymentStatus.COD
        else:  # advance
            advance_amount = data.website_advance_amount or Decimal("1000")
            balance_amount = total - advance_amount
            if paid_on_create:
                advance_paid = advance_amount
                payment_status = PaymentStatus.ADVANCE_PAID
            else:
                advance_paid = Decimal("0")
                payment_status = PaymentStatus.PENDING

        # Resolve the brand's order-number prefix (per-brand numbering)
        brand_prefix = "CC"
        if data.brand_id:
            brand_row = (
                await self.db.execute(select(Brand).where(Brand.id == data.brand_id))
            ).scalar_one_or_none()
            if brand_row:
                brand_prefix = brand_row.order_prefix

        # Calculate estimated delivery (5-7 working days)
        estimated_delivery = date.today() + timedelta(days=7)

        # Map source string to enum
        source_map = {
            "website": OrderSource.WEBSITE,
            "whatsapp": OrderSource.WHATSAPP,
            "instagram": OrderSource.INSTAGRAM,
            "dashboard": OrderSource.DASHBOARD,
        }
        source = source_map.get(data.source.lower(), OrderSource.DASHBOARD)

        # Every column we set on create. order_number/id/created_at/balance_paid are
        # handled separately so an ENRICH (see below) never rewrites an order's identity.
        field_values = dict(
            customer_id=customer_id,
            brand_id=data.brand_id,
            conversation_id=data.conversation_id,
            agent_id=agent_id,
            status=OrderStatus.CONFIRMED if paid_on_create else OrderStatus.PENDING,
            service_type=data.service_type,
            payment_status=payment_status,
            subtotal=subtotal,
            discount=discount,
            discount_code=data.discount_code if hasattr(data, "discount_code") else None,
            amount=total,
            currency=data.currency, market=data.market, shipping_country=data.shipping_country,
            advance_amount=advance_amount,
            advance_paid=advance_paid,
            product_id=data.product_id,
            card_type=data.card_type,
            card_quantity=None if data.source == "website" and data.card_design == "Details pending" else data.quantity,
            card_design=data.card_design,
            design_description=data.design_description,
            customization_notes=data.customization_notes or data.special_instructions,
            name_on_card=data.name_on_card,
            name_position=data.name_position,
            shipping_name=data.shipping_name,
            shipping_phone=data.shipping_phone,
            shipping_address=data.shipping_address,
            shipping_city=data.shipping_city,
            shipping_state=data.shipping_state,
            shipping_pincode=data.shipping_pincode,
            razorpay_order_id=data.razorpay_order_id,
            razorpay_payment_id=data.razorpay_payment_id,
            estimated_delivery=None if data.market == "AE" else estimated_delivery,
            source=source,
            pickup_requested=data.pickup_requested,
            acquisition=data.acquisition.attribution_dict() if data.acquisition else None,
            confirmed_at=datetime.utcnow() if paid_on_create else None,
        )

        # --- Idempotent upsert on razorpay_order_id ---------------------------------
        # The website browser success-callback AND the Razorpay webhook can both
        # finalize the SAME payment. Converge them onto ONE order: whoever arrives
        # first INSERTs; the other ENRICHES that same row (fills the real
        # product/price/customer, clears the webhook's "details pending" flag) instead
        # of creating a duplicate + a second confirmation. The unique partial index on
        # razorpay_order_id is the hard backstop for a true race (the losing INSERT
        # raises IntegrityError -> we re-fetch and enrich).
        existing = None
        if data.razorpay_order_id:
            existing = (
                await self.db.execute(
                    select(Order)
                    .where(Order.razorpay_order_id == data.razorpay_order_id)
                    .limit(1)
                )
            ).scalars().first()

        is_new_order = existing is None
        if existing is not None:
            self._check_existing_brand(existing, data.brand_id)
            # Converge onto the existing order rather than duplicate it. Enrich only
            # when the caller has richer data (website finalize); the webhook must not
            # downgrade a real order back to a placeholder.
            if enrich_if_exists:
                self._enrich_order(existing, field_values)
            order = existing
            await self.db.commit()
        else:
            order = Order(
                order_number=await self.generate_order_number(brand_prefix),
                balance_paid=Decimal("0"),
                **field_values,
            )
            self.db.add(order)
            try:
                await self.db.commit()
            except IntegrityError:
                # Lost the create race (unique razorpay_order_id) — the row exists now.
                await self.db.rollback()
                existing = None
                if data.razorpay_order_id:
                    existing = (
                        await self.db.execute(
                            select(Order)
                            .where(Order.razorpay_order_id == data.razorpay_order_id)
                            .limit(1)
                        )
                    ).scalars().first()
                if existing is None:
                    raise
                self._check_existing_brand(existing, data.brand_id)
                is_new_order = False
                if enrich_if_exists:
                    self._enrich_order(existing, field_values)
                order = existing
                await self.db.commit()

        await self.db.refresh(order)
        from app.services.order_pickup_workflow import sync_order
        await sync_order(self.db, order)
        await self.db.commit()
        # Transient (non-persisted) marker so callers can tell an INSERT from a
        # converge-onto-existing — the webhook uses it to avoid re-flagging /
        # re-notifying an order the website path already created.
        order._was_created = is_new_order

        # Load customer relationship
        await self.db.execute(
            select(Order)
            .options(selectinload(Order.customer))
            .where(Order.id == order.id)
        )

        # Update lead score for order creation (only for a genuinely new order — an
        # enrich is the same order finalized by the other path, not a new event).
        if is_new_order:
            try:
                await score_order_event(
                    db=self.db,
                    customer_id=customer_id,
                    event_type="order_created",
                    order_value=total,
                )
            except Exception:
                pass  # Don't fail order creation if scoring fails

        return order

    @staticmethod
    def _check_existing_brand(order: "Order", brand_id: Optional[uuid.UUID]) -> None:
        if order.brand_id != brand_id:
            raise ValueError("Payment order belongs to a different brand")

    def _enrich_order(self, order: "Order", field_values: dict) -> None:
        """
        Fill a placeholder order (created by the other finalize path — typically the
        webhook's "details pending" auto-capture) with the real order details, WITHOUT
        changing its identity (order_number / id / created_at) or rewinding fulfilment.

        Used by create_order's idempotent upsert so the website browser-callback and the
        Razorpay webhook converge onto a single order instead of duplicating it.
        """
        was_autocapture = bool(order.flag_reason and "Auto-captured" in order.flag_reason)
        # An order an agent has already advanced into fulfilment must never be rewound.
        rewindable = {
            OrderStatus.PENDING,
            OrderStatus.CONFIRMED,
            OrderStatus.ADVANCE_RECEIVED,
        }
        for key, value in field_values.items():
            if key == "card_quantity":
                # Finalizing a placeholder may establish a count. Repeated
                # provisional callbacks cannot erase or change a known count.
                if order.card_quantity is None and value is not None:
                    order.card_quantity = value
                continue
            if key == "pickup_requested":
                order.pickup_requested = bool(order.pickup_requested or value)
                continue
            if key == "status":
                if order.status in rewindable and value is not None and not (
                    value == OrderStatus.PENDING and order.status != OrderStatus.PENDING
                ):
                    order.status = value
                continue
            if key == "payment_status":
                # A repeated provisional website payload cannot un-pay an order.
                if (order.advance_paid or Decimal("0")) > 0 or (order.balance_paid or Decimal("0")) > 0:
                    continue
            if key == "acquisition":
                if not order.acquisition and value:
                    order.acquisition = value
                continue
            if key == "advance_paid":
                # Never reduce what's already recorded as paid.
                order.advance_paid = max(order.advance_paid or Decimal("0"), value or Decimal("0"))
                continue
            if key == "confirmed_at":
                order.confirmed_at = order.confirmed_at or value
                continue
            if key in ("customer_id", "brand_id") and value is None:
                continue
            setattr(order, key, value)
        # It's now a real, complete order — drop the auto-capture review flag.
        if was_autocapture:
            order.flagged_for_review = False
            order.flag_reason = None

    async def get_order(self, order_id: uuid.UUID) -> Optional[Order]:
        """Get order by ID with relationships."""
        result = await self.db.execute(
            select(Order)
            .options(
                selectinload(Order.customer),
                selectinload(Order.payments),
                selectinload(Order.attachments),
                selectinload(Order.brand),
                selectinload(Order.shipment).selectinload(Shipment.orders),
            )
            .where(Order.id == order_id)
        )
        return result.scalar_one_or_none()

    async def get_order_by_number(self, order_number: str) -> Optional[Order]:
        """Get order by order number."""
        result = await self.db.execute(
            select(Order)
            .options(selectinload(Order.customer))
            .where(Order.order_number == order_number)
        )
        return result.scalar_one_or_none()

    async def list_orders(
        self,
        page: int = 1,
        per_page: int = 20,
        status: Optional[OrderStatus] = None,
        payment_status: Optional[PaymentStatus] = None,
        customer_id: Optional[uuid.UUID] = None,
        search: Optional[str] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        source: Optional[str] = None,
        needs_verification: Optional[bool] = None,
    ) -> Tuple[List[Order], int]:
        """List orders with filters and pagination."""

        query = select(Order).options(
            selectinload(Order.customer),
            selectinload(Order.created_by_agent),
            selectinload(Order.brand),
            selectinload(Order.shipment),
        )

        # Apply filters
        filters = []

        if status:
            filters.append(Order.status == status)

        if needs_verification:
            # The "Needs verification" queue: agent QR/UPI orders awaiting a
            # supervisor's payment-screenshot verification.
            filters.append(or_(Order.awaiting_payment_verification.is_(True), Order.payment_screenshot_verification_needed.is_(True)))
            filters.append(Order.status.notin_([OrderStatus.CANCELLED, OrderStatus.REFUNDED]))

        if payment_status:
            filters.append(Order.payment_status == payment_status)

        if customer_id:
            filters.append(Order.customer_id == customer_id)

        if source:
            source_map = {
                "website": OrderSource.WEBSITE,
                "whatsapp": OrderSource.WHATSAPP,
                "instagram": OrderSource.INSTAGRAM,
                "dashboard": OrderSource.DASHBOARD,
            }
            if source.lower() in source_map:
                filters.append(Order.source == source_map[source.lower()])

        if date_from:
            filters.append(Order.created_at >= datetime.combine(date_from, datetime.min.time()))

        if date_to:
            filters.append(Order.created_at <= datetime.combine(date_to, datetime.max.time()))

        if search:
            like = f"%{search.strip()}%"
            search_terms = [
                Order.order_number.ilike(like),
                Order.shipping_name.ilike(like),
                Order.shipping_phone.ilike(like),
                Order.design_description.ilike(like),
            ]
            # Also match the LINKED customer's name/phone — website/UPI orders often have
            # blank shipping_* fields, so searching by the customer's identity must reach
            # the customers table. Done via a subquery so both the main and count queries
            # stay single-table (no join row-multiplication).
            cust_conds = [Customer.name.ilike(like)]
            digits = "".join(c for c in search if c.isdigit())
            if digits:
                # Search on trailing digits so
                # "+91…"/"91…"/"0…" inputs still find the customer.
                cust_conds.append(Customer.phone.ilike(f"%{digits[-10:]}%"))
            search_terms.append(
                Order.customer_id.in_(select(Customer.id).where(or_(*cust_conds)))
            )
            filters.append(or_(*search_terms))

        if filters:
            query = query.where(and_(*filters))

        # Get total count
        count_query = select(func.count()).select_from(Order)
        if filters:
            count_query = count_query.where(and_(*filters))
        total_result = await self.db.execute(count_query)
        total = total_result.scalar() or 0

        # Apply pagination and ordering
        query = query.order_by(Order.created_at.desc())
        query = query.offset((page - 1) * per_page).limit(per_page)

        result = await self.db.execute(query)
        orders = result.scalars().all()

        return list(orders), total

    async def update_order(self, order_id: uuid.UUID, data: OrderUpdate) -> Order:
        """Update order fields."""
        order = await self.get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(order, field, value)

        order.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(order)

        return order

    async def update_status(
        self,
        order_id: uuid.UUID,
        status: OrderStatus,
        notes: Optional[str] = None,
        agent_id: Optional[uuid.UUID] = None,
    ) -> Order:
        """Update order status with timestamp tracking (audited: order_audit_logs + ops_order_events)."""
        order = await self.get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        old_status = getattr(order.status, "value", order.status)
        order.status = status
        order.updated_at = datetime.utcnow()

        # Update specific timestamps based on status
        if status == OrderStatus.CONFIRMED:
            order.confirmed_at = datetime.utcnow()
        elif status == OrderStatus.IN_PRODUCTION:
            order.production_started_at = datetime.utcnow()
        elif status == OrderStatus.SHIPPED:
            order.shipped_at = datetime.utcnow()
        elif status == OrderStatus.DELIVERED:
            order.delivered_at = datetime.utcnow()

        if notes:
            existing_notes = order.internal_notes or ""
            timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
            new_note = f"[{timestamp}] Status → {status.value}: {notes}"
            order.internal_notes = f"{existing_notes}\n{new_note}".strip()

        from app.services.ops.engine import record_dashboard_status_change
        await record_dashboard_status_change(self.db, order, old_status, status.value, agent_id=agent_id, note=notes)
        await self.db.commit()
        await self.db.refresh(order)

        return order

    async def add_tracking(
        self,
        order_id: uuid.UUID,
        tracking_number: str,
        courier: str = "Delhivery",
        agent_id: Optional[uuid.UUID] = None,
    ) -> Order:
        """Add shipping tracking information."""
        order = await self.get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        old_status = getattr(order.status, "value", order.status)
        order.tracking_number = tracking_number
        order.courier = courier
        order.status = OrderStatus.SHIPPED
        order.shipped_at = datetime.utcnow()
        order.updated_at = datetime.utcnow()

        from app.services.ops.engine import record_dashboard_status_change
        await record_dashboard_status_change(self.db, order, old_status, OrderStatus.SHIPPED.value, agent_id=agent_id)
        await self.db.commit()
        await self.db.refresh(order)

        return order

    async def get_order_stats(self) -> OrderStats:
        """Get order statistics for dashboard."""
        today = date.today()
        today_start = datetime.combine(today, datetime.min.time())
        today_end = datetime.combine(today, datetime.max.time())

        # Total orders
        total_result = await self.db.execute(select(func.count(Order.id)))
        total_orders = total_result.scalar() or 0

        # Pending orders — exclude QR orders still awaiting payment verification
        # (they live in their own "Needs verification" queue).
        pending_result = await self.db.execute(
            select(func.count(Order.id)).where(
                Order.status.in_([OrderStatus.PENDING, OrderStatus.CONFIRMED]),
                Order.awaiting_payment_verification.is_(False),
            )
        )
        pending_orders = pending_result.scalar() or 0

        # Needs-verification queue count (agent QR orders awaiting supervisor verify).
        needs_verification_result = await self.db.execute(
            select(func.count(Order.id)).where(
                or_(Order.awaiting_payment_verification.is_(True), Order.payment_screenshot_verification_needed.is_(True)),
                Order.status.notin_([OrderStatus.CANCELLED, OrderStatus.REFUNDED]),
            )
        )
        needs_verification_count = needs_verification_result.scalar() or 0

        # In production
        production_result = await self.db.execute(
            select(func.count(Order.id)).where(
                Order.status.in_(
                    [
                        OrderStatus.DESIGN_APPROVED,
                        OrderStatus.IN_PRODUCTION,
                        OrderStatus.QUALITY_CHECK,
                    ]
                )
            )
        )
        in_production = production_result.scalar() or 0

        # Shipped today
        shipped_result = await self.db.execute(
            select(func.count(Order.id)).where(
                and_(Order.shipped_at >= today_start, Order.shipped_at <= today_end)
            )
        )
        shipped_today = shipped_result.scalar() or 0

        # Delivered today
        delivered_result = await self.db.execute(
            select(func.count(Order.id)).where(
                and_(Order.delivered_at >= today_start, Order.delivered_at <= today_end)
            )
        )
        delivered_today = delivered_result.scalar() or 0

        # Total revenue (from paid orders)
        total_revenue_result = await self.db.execute(
            select(func.sum(Order.amount)).where(
                Order.currency == "INR",
                Order.payment_status.in_([PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID])
            )
        )
        total_revenue = total_revenue_result.scalar() or Decimal("0")

        # Today's revenue
        today_revenue_result = await self.db.execute(
            select(func.sum(Order.amount)).where(
                Order.currency == "INR",
                and_(
                    Order.created_at >= today_start,
                    Order.created_at <= today_end,
                    Order.payment_status.in_(
                        [PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID]
                    ),
                )
            )
        )
        today_revenue = today_revenue_result.scalar() or Decimal("0")

        # Pending payments (balance due on advance-paid orders)
        pending_payments_result = await self.db.execute(
            select(func.sum(Order.amount - Order.advance_paid - Order.balance_paid)).where(
                Order.currency == "INR",
                Order.payment_status == PaymentStatus.ADVANCE_PAID
            )
        )
        pending_payments = pending_payments_result.scalar() or Decimal("0")

        return OrderStats(
            total_orders=total_orders,
            pending_orders=pending_orders,
            in_production=in_production,
            shipped_today=shipped_today,
            delivered_today=delivered_today,
            total_revenue=total_revenue,
            today_revenue=today_revenue,
            pending_payments=pending_payments,
            needs_verification_count=needs_verification_count,
            conversion_rate=0.0,  # Calculate from leads later
        )

    async def get_orders_for_customer(self, customer_id: uuid.UUID) -> List[Order]:
        """Get all orders for a customer."""
        result = await self.db.execute(
            select(Order)
            .options(selectinload(Order.customer))
            .where(Order.customer_id == customer_id)
            .order_by(Order.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_order_for_conversation(self, conversation_id: uuid.UUID) -> Optional[Order]:
        """Get order linked to a conversation."""
        result = await self.db.execute(
            select(Order)
            .options(selectinload(Order.customer))
            .where(Order.conversation_id == conversation_id)
            .order_by(Order.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def record_payment(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        payment_type: str,
        razorpay_payment_id: Optional[str] = None,
    ) -> Order:
        """Record a payment for an order and update payment status."""
        order = await self.get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        if payment_type == "advance":
            order.advance_paid = amount
            if order.payment_status == PaymentStatus.PENDING:
                order.payment_status = PaymentStatus.ADVANCE_PAID
                order.status = OrderStatus.CONFIRMED
                order.confirmed_at = datetime.utcnow()
        elif payment_type == "balance":
            order.balance_paid += amount  # Add to existing balance, don't overwrite
            total_paid = order.advance_paid + order.balance_paid
            if total_paid >= order.amount:
                order.payment_status = PaymentStatus.FULLY_PAID
        elif payment_type == "full":
            order.advance_paid = amount
            order.payment_status = PaymentStatus.FULLY_PAID
            order.status = OrderStatus.CONFIRMED
            order.confirmed_at = datetime.utcnow()

        if razorpay_payment_id:
            order.razorpay_payment_id = razorpay_payment_id

        order.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(order)

        return order
