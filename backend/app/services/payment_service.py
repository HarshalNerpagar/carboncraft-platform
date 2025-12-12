"""
CarbonCraft AI System - Payment Service with Razorpay Integration

Handles payment creation, verification, and tracking.
"""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

import razorpay
import structlog
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.services.lead_scoring_service import score_order_event

logger = structlog.get_logger(__name__)


class PaymentService:
    """Service for managing payments with Razorpay integration."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self._razorpay_client = None

    @property
    def razorpay_client(self) -> razorpay.Client:
        """Lazy initialization of Razorpay client."""
        if self._razorpay_client is None:
            if not settings.razorpay_key_id or not settings.razorpay_key_secret:
                raise ValueError("Razorpay credentials not configured")
            self._razorpay_client = razorpay.Client(
                auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
            )
        return self._razorpay_client

    async def create_razorpay_order(
        self,
        amount: Decimal,
        order_id: uuid.UUID,
        notes: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """
        Create a Razorpay order for payment.
        Amount should be in rupees (will be converted to paise).
        """
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # Amount in paise (Razorpay uses smallest currency unit)
        amount_paise = int(amount * 100)

        # Create Razorpay order
        razorpay_order = self.razorpay_client.order.create(
            {
                "amount": amount_paise,
                "currency": "INR",
                "receipt": order.order_number,
                "notes": notes
                or {
                    "order_id": str(order_id),
                    "order_number": order.order_number,
                    "customer_name": order.shipping_name or "",
                    "customer_phone": order.shipping_phone or "",
                },
            }
        )

        logger.info(
            "Created Razorpay order",
            razorpay_order_id=razorpay_order["id"],
            order_id=str(order_id),
            amount=float(amount),
        )

        # Update order with Razorpay order ID
        order.razorpay_order_id = razorpay_order["id"]
        await self.db.commit()

        return {
            "razorpay_order_id": razorpay_order["id"],
            "razorpay_key_id": settings.razorpay_key_id,
            "amount": amount_paise,
            "currency": "INR",
            "order_number": order.order_number,
            "prefill": {"name": order.shipping_name, "contact": order.shipping_phone},
        }

    def verify_payment_signature(
        self,
        razorpay_order_id: str,
        razorpay_payment_id: str,
        razorpay_signature: str,
    ) -> bool:
        """
        Verify Razorpay payment signature.
        Returns True if signature is valid.
        """
        try:
            self.razorpay_client.utility.verify_payment_signature(
                {
                    "razorpay_order_id": razorpay_order_id,
                    "razorpay_payment_id": razorpay_payment_id,
                    "razorpay_signature": razorpay_signature,
                }
            )
            return True
        except razorpay.errors.SignatureVerificationError:
            logger.warning(
                "Invalid payment signature",
                razorpay_order_id=razorpay_order_id,
                razorpay_payment_id=razorpay_payment_id,
            )
            return False

    async def record_payment(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        payment_type: PaymentType,
        razorpay_payment_id: str,
        razorpay_order_id: str,
        razorpay_signature: str,
        method: str = "upi",
    ) -> Payment:
        """
        Record a successful payment after verification.
        """
        # Verify signature first
        if not self.verify_payment_signature(
            razorpay_order_id, razorpay_payment_id, razorpay_signature
        ):
            raise ValueError("Invalid payment signature")

        # Get order
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # Fetch payment details from Razorpay
        payment_method = PaymentMethod.UPI
        try:
            razorpay_payment = self.razorpay_client.payment.fetch(razorpay_payment_id)
            method_str = razorpay_payment.get("method", method)
            method_map = {
                "upi": PaymentMethod.UPI,
                "card": PaymentMethod.CARD,
                "netbanking": PaymentMethod.NETBANKING,
                "wallet": PaymentMethod.WALLET,
            }
            payment_method = method_map.get(method_str, PaymentMethod.UPI)
        except Exception as e:
            logger.warning(
                "Failed to fetch payment details from Razorpay",
                error=str(e),
                razorpay_payment_id=razorpay_payment_id,
            )

        # Create payment record
        payment = Payment(
            order_id=order_id,
            amount=amount,
            payment_type=payment_type,
            razorpay_payment_id=razorpay_payment_id,
            razorpay_order_id=razorpay_order_id,
            razorpay_signature=razorpay_signature,
            status=TransactionStatus.SUCCESS,
            method=payment_method,
            verified_at=datetime.utcnow(),
        )

        self.db.add(payment)

        # Update order payment status
        order.razorpay_payment_id = razorpay_payment_id

        if payment_type == PaymentType.FULL:
            order.payment_status = PaymentStatus.FULLY_PAID
            order.advance_paid = amount
        elif payment_type == PaymentType.ADVANCE:
            order.payment_status = PaymentStatus.ADVANCE_PAID
            order.advance_paid = amount
        elif payment_type == PaymentType.BALANCE:
            # Check if fully paid now
            total_paid = await self._get_total_paid(order_id) + amount
            if total_paid >= order.amount:
                order.payment_status = PaymentStatus.FULLY_PAID
            order.balance_paid += amount  # Add to existing balance, don't overwrite

        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "Payment recorded",
            payment_id=str(payment.id),
            order_id=str(order_id),
            amount=float(amount),
            payment_type=payment_type.value,
        )

        # Update lead score for payment received
        try:
            await score_order_event(
                db=self.db,
                customer_id=order.customer_id,
                event_type="payment_received",
                order_value=amount,
            )
        except Exception as e:
            logger.warning("Lead scoring failed for payment", error=str(e))

        return payment

    async def record_website_payment(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        payment_type: PaymentType,
        razorpay_payment_id: str,
        razorpay_order_id: str,
        method: str = "upi",
    ) -> Payment:
        """
        Record a payment from website checkout.
        Skips signature verification since it was already verified by the frontend.
        """
        # Get order
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # Fetch payment details from Razorpay to get payment method
        payment_method = PaymentMethod.UPI
        try:
            razorpay_payment = self.razorpay_client.payment.fetch(razorpay_payment_id)
            method_str = razorpay_payment.get("method", method)
            method_map = {
                "upi": PaymentMethod.UPI,
                "card": PaymentMethod.CARD,
                "netbanking": PaymentMethod.NETBANKING,
                "wallet": PaymentMethod.WALLET,
            }
            payment_method = method_map.get(method_str, PaymentMethod.UPI)
        except Exception as e:
            logger.warning(
                "Failed to fetch payment details from Razorpay",
                error=str(e),
                razorpay_payment_id=razorpay_payment_id,
            )

        # Create payment record
        payment = Payment(
            order_id=order_id,
            amount=amount,
            payment_type=payment_type,
            razorpay_payment_id=razorpay_payment_id,
            razorpay_order_id=razorpay_order_id,
            status=TransactionStatus.SUCCESS,
            method=payment_method,
            verified_at=datetime.utcnow(),
            notes="Website checkout payment",
        )

        self.db.add(payment)

        # Update order payment status
        order.razorpay_payment_id = razorpay_payment_id
        order.razorpay_order_id = razorpay_order_id

        if payment_type == PaymentType.FULL:
            order.payment_status = PaymentStatus.FULLY_PAID
            order.advance_paid = amount
        elif payment_type == PaymentType.ADVANCE:
            order.payment_status = PaymentStatus.ADVANCE_PAID
            order.advance_paid = amount
        elif payment_type == PaymentType.BALANCE:
            total_paid = await self._get_total_paid(order_id) + amount
            if total_paid >= order.amount:
                order.payment_status = PaymentStatus.FULLY_PAID
            order.balance_paid += amount  # Add to existing balance, don't overwrite

        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "Website payment recorded",
            payment_id=str(payment.id),
            order_id=str(order_id),
            amount=float(amount),
            payment_type=payment_type.value,
            razorpay_payment_id=razorpay_payment_id,
        )

        # Update lead score for payment received
        try:
            await score_order_event(
                db=self.db,
                customer_id=order.customer_id,
                event_type="payment_received",
                order_value=amount,
            )
        except Exception as e:
            logger.warning("Lead scoring failed for payment", error=str(e))

        return payment

    async def generate_payment_link(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        description: str = "CarbonCraft Metal Card Payment",
        expire_minutes: int = 60,
    ) -> Dict[str, Any]:
        """
        Generate a Razorpay payment link for sharing via WhatsApp.
        """
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        amount_paise = int(amount * 100)
        expire_by = int(
            (datetime.utcnow() + timedelta(minutes=expire_minutes)).timestamp()
        )

        payment_link = self.razorpay_client.payment_link.create(
            {
                "amount": amount_paise,
                "currency": "INR",
                "accept_partial": False,
                "description": description,
                "customer": {
                    "name": order.shipping_name or "Customer",
                    "contact": order.shipping_phone or "",
                },
                "notify": {"sms": True, "email": False},
                "reminder_enable": True,
                "notes": {"order_id": str(order_id), "order_number": order.order_number},
                "expire_by": expire_by,
                "reference_id": order.order_number,
            }
        )

        logger.info(
            "Payment link generated",
            payment_link_id=payment_link["id"],
            order_id=str(order_id),
            amount=float(amount),
        )

        return {
            "payment_link": payment_link["short_url"],
            "payment_link_id": payment_link["id"],
            "amount": amount,
            "expires_at": datetime.fromtimestamp(expire_by),
            "order_number": order.order_number,
            "whatsapp_message": self._format_whatsapp_payment_message(
                payment_link["short_url"], amount, order.order_number
            ),
        }

    def _format_whatsapp_payment_message(
        self, payment_link: str, amount: Decimal, order_number: str
    ) -> str:
        """Format a WhatsApp-friendly payment message."""
        return f"""🎴 *CarbonCraft Payment Link*

Order: *{order_number}*
Amount: *₹{amount:,.0f}*

Pay securely here:
{payment_link}

✅ UPI, Cards, Net Banking accepted
⏰ Link expires in 1 hour

Thank you for choosing CarbonCraft! 🙏"""

    async def list_all_payments(
        self,
        search: Optional[str] = None,
        status: Optional[str] = None,
        page: int = 1,
        per_page: int = 50,
    ) -> List[Payment]:
        """List all payments with filters."""
        from sqlalchemy.orm import selectinload

        query = select(Payment).options(selectinload(Payment.order))

        filters = []

        if status:
            status_map = {
                "completed": TransactionStatus.SUCCESS,
                "success": TransactionStatus.SUCCESS,
                "pending": TransactionStatus.PENDING,
                "failed": TransactionStatus.FAILED,
                "refunded": TransactionStatus.REFUNDED,
            }
            if status.lower() in status_map:
                filters.append(Payment.status == status_map[status.lower()])

        if search:
            # Join with Order to search by order number
            query = query.join(Order)
            filters.append(Order.order_number.ilike(f"%{search}%"))

        if filters:
            query = query.where(and_(*filters))

        query = query.order_by(Payment.created_at.desc())
        query = query.offset((page - 1) * per_page).limit(per_page)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_order_payments(self, order_id: uuid.UUID) -> List[Payment]:
        """Get all payments for an order."""
        result = await self.db.execute(
            select(Payment)
            .where(Payment.order_id == order_id)
            .order_by(Payment.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_payment(self, payment_id: uuid.UUID) -> Optional[Payment]:
        """Get payment by ID."""
        result = await self.db.execute(
            select(Payment).where(Payment.id == payment_id)
        )
        return result.scalar_one_or_none()

    async def record_cod_payment(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        notes: Optional[str] = None,
    ) -> Payment:
        """Record a COD (Cash on Delivery) payment."""
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        payment = Payment(
            order_id=order_id,
            amount=amount,
            payment_type=PaymentType.FULL,
            status=TransactionStatus.SUCCESS,
            method=PaymentMethod.COD,
            notes=notes or "Cash on Delivery",
            verified_at=datetime.utcnow(),
        )

        self.db.add(payment)

        order.payment_status = PaymentStatus.FULLY_PAID
        order.advance_paid = amount
        order.balance_paid = Decimal("0")

        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "COD payment recorded",
            payment_id=str(payment.id),
            order_id=str(order_id),
            amount=float(amount),
        )

        return payment

    async def record_bank_transfer(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        payment_type: PaymentType,
        bank_reference: str,
        upi_id: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> Payment:
        """Record a manual bank transfer payment."""
        order = await self._get_order(order_id)
        if not order:
            raise ValueError(f"Order {order_id} not found")

        payment = Payment(
            order_id=order_id,
            amount=amount,
            payment_type=payment_type,
            status=TransactionStatus.SUCCESS,
            method=PaymentMethod.BANK_TRANSFER,
            bank_reference=bank_reference,
            upi_id=upi_id,
            notes=notes or f"Bank transfer: {bank_reference}",
            verified_at=datetime.utcnow(),
        )

        self.db.add(payment)

        # Update order payment status
        if payment_type == PaymentType.FULL:
            order.payment_status = PaymentStatus.FULLY_PAID
            order.advance_paid = amount
        elif payment_type == PaymentType.ADVANCE:
            order.payment_status = PaymentStatus.ADVANCE_PAID
            order.advance_paid = amount
        elif payment_type == PaymentType.BALANCE:
            total_paid = await self._get_total_paid(order_id) + amount
            if total_paid >= order.amount:
                order.payment_status = PaymentStatus.FULLY_PAID
            order.balance_paid += amount  # Add to existing balance, don't overwrite

        await self.db.commit()
        await self.db.refresh(payment)

        logger.info(
            "Bank transfer recorded",
            payment_id=str(payment.id),
            order_id=str(order_id),
            amount=float(amount),
            bank_reference=bank_reference,
        )

        return payment

    async def process_refund(
        self,
        payment_id: uuid.UUID,
        amount: Optional[Decimal] = None,
        reason: str = "Customer request",
    ) -> Payment:
        """Process a refund for a payment."""
        payment = await self.get_payment(payment_id)
        if not payment:
            raise ValueError(f"Payment {payment_id} not found")

        if not payment.razorpay_payment_id:
            raise ValueError("Cannot refund non-Razorpay payment via API")

        refund_amount = amount or payment.amount
        refund_amount_paise = int(refund_amount * 100)

        # Create refund on Razorpay
        refund = self.razorpay_client.payment.refund(
            payment.razorpay_payment_id, {"amount": refund_amount_paise, "notes": {"reason": reason}}
        )

        # Create refund record
        refund_payment = Payment(
            order_id=payment.order_id,
            amount=-refund_amount,  # Negative amount for refund
            payment_type=PaymentType.REFUND,
            razorpay_payment_id=refund["id"],
            status=TransactionStatus.SUCCESS,
            method=payment.method,
            notes=reason,
            verified_at=datetime.utcnow(),
            refunded_at=datetime.utcnow(),
        )

        self.db.add(refund_payment)

        # Update original payment
        payment.refunded_at = datetime.utcnow()

        # Update order status
        order = await self._get_order(payment.order_id)
        if order:
            order.payment_status = PaymentStatus.REFUNDED

        await self.db.commit()
        await self.db.refresh(refund_payment)

        logger.info(
            "Refund processed",
            refund_payment_id=str(refund_payment.id),
            original_payment_id=str(payment_id),
            amount=float(refund_amount),
            reason=reason,
        )

        return refund_payment

    async def _get_order(self, order_id: uuid.UUID) -> Optional[Order]:
        """Get order by ID."""
        result = await self.db.execute(select(Order).where(Order.id == order_id))
        return result.scalar_one_or_none()

    async def _get_total_paid(self, order_id: uuid.UUID) -> Decimal:
        """Get total amount paid for an order."""
        result = await self.db.execute(
            select(Payment).where(
                and_(
                    Payment.order_id == order_id,
                    Payment.status == TransactionStatus.SUCCESS,
                    Payment.payment_type != PaymentType.REFUND,
                )
            )
        )
        payments = result.scalars().all()
        return sum((p.amount for p in payments), Decimal("0"))

    async def get_payment_stats(self) -> Dict[str, Any]:
        """Get payment statistics for dashboard."""
        from sqlalchemy import func as sql_func
        from datetime import date

        today = date.today()
        today_start = datetime.combine(today, datetime.min.time())
        today_end = datetime.combine(today, datetime.max.time())

        # Total revenue from successful payments (excluding refunds)
        total_result = await self.db.execute(
            select(sql_func.coalesce(sql_func.sum(Payment.amount), Decimal("0"))).where(
                and_(
                    Payment.status == TransactionStatus.SUCCESS,
                    Payment.payment_type != PaymentType.REFUND,
                )
            )
        )
        total_revenue = total_result.scalar() or Decimal("0")

        # Today's revenue from successful payments
        today_result = await self.db.execute(
            select(sql_func.coalesce(sql_func.sum(Payment.amount), Decimal("0"))).where(
                and_(
                    Payment.status == TransactionStatus.SUCCESS,
                    Payment.payment_type != PaymentType.REFUND,
                    Payment.created_at >= today_start,
                    Payment.created_at <= today_end,
                )
            )
        )
        today_revenue = today_result.scalar() or Decimal("0")

        # Pending balance - sum of (order.amount - total paid) for orders not fully paid
        # This requires joining with orders
        pending_result = await self.db.execute(
            select(
                sql_func.coalesce(
                    sql_func.sum(Order.amount - Order.advance_paid - Order.balance_paid),
                    Decimal("0"),
                )
            ).where(
                and_(
                    Order.payment_status.in_(
                        [PaymentStatus.PENDING, PaymentStatus.ADVANCE_PAID, PaymentStatus.COD]
                    ),
                    Order.status != OrderStatus.CANCELLED,
                )
            )
        )
        pending_amount = pending_result.scalar() or Decimal("0")

        # Total refunds
        refund_result = await self.db.execute(
            select(sql_func.coalesce(sql_func.sum(sql_func.abs(Payment.amount)), Decimal("0"))).where(
                Payment.payment_type == PaymentType.REFUND
            )
        )
        total_refunded = refund_result.scalar() or Decimal("0")

        # Success rate - successful payments / total payment attempts
        total_payments_result = await self.db.execute(
            select(sql_func.count(Payment.id)).where(
                Payment.payment_type != PaymentType.REFUND
            )
        )
        total_payments = total_payments_result.scalar() or 0

        success_payments_result = await self.db.execute(
            select(sql_func.count(Payment.id)).where(
                and_(
                    Payment.status == TransactionStatus.SUCCESS,
                    Payment.payment_type != PaymentType.REFUND,
                )
            )
        )
        success_payments = success_payments_result.scalar() or 0

        success_rate = (
            (success_payments / total_payments * 100) if total_payments > 0 else 100.0
        )

        return {
            "total_revenue": float(total_revenue),
            "today_revenue": float(today_revenue),
            "pending_amount": float(pending_amount),
            "total_refunded": float(total_refunded),
            "success_rate": round(success_rate, 1),
            "total_payments": total_payments,
            "success_payments": success_payments,
        }
