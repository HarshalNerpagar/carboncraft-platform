"""
CarbonCraft AI System - WhatsApp Razorpay Payment Service

Handles sending payment requests via WhatsApp Cloud API using Razorpay Gateway.
"""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, Optional

import httpx
import structlog
from sqlalchemy import select, text, or_
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.models.customer import Customer, CustomerSource
from app.models.order import CardType, Order, OrderCreatedByType, OrderSource, OrderStatus, PaymentStatus, ServiceType
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.models.conversation import Conversation, ConversationChannel, ConversationStatus
from app.models.message import Message, MessageType, SenderType
from app.models.brand import Brand
from app.models.channel import Channel
from app.integrations.whatsapp_client import whatsapp_client_for
from app.utils.phone import normalize_phone_for_db, to_wa_send_number
from app.services.order_service import OrderService

logger = structlog.get_logger(__name__)

# Meta WhatsApp Cloud API
WHATSAPP_API_BASE = "https://graph.facebook.com/v21.0"


class WhatsAppPaymentError(Exception):
    """Custom exception for WhatsApp payment errors."""

    def __init__(self, message: str, error_code: Optional[int] = None, details: Optional[dict] = None):
        self.message = message
        self.error_code = error_code
        self.details = details or {}
        super().__init__(self.message)


# Product type mapping
# Prices aligned with Claude prompt (CLAUDE.md) - the AI's source of truth
PRODUCT_CATALOG = {
    "matte_black_metal": {
        "id": "MATTE_BLACK_001",
        "name": "Matte Black Metal Card",
        "base_price": 2999,
        "min_price": 2499,  # Max Rs.500 discount
        "card_type": CardType.MATTE_BLACK,
    },
    "glossy_metal": {
        "id": "GLOSSY_001",
        "name": "Glossy Finish Metal Card",
        "base_price": 2999,
        "min_price": 2499,
        "card_type": CardType.GLOSSY,
    },
    "gold_metal": {
        "id": "GOLD_001",
        "name": "Gold Metal Card",
        "base_price": 4999,
        "min_price": 4499,
        "card_type": CardType.GOLD,
    },
    "rose_gold_metal": {
        "id": "ROSE_GOLD_001",
        "name": "Rose Gold Metal Card",
        "base_price": 4999,
        "min_price": 4499,
        "card_type": CardType.ROSE_GOLD,
    },
    "custom_design": {
        "id": "CUSTOM_001",
        "name": "Custom Design Card",
        "base_price": 3499,  # Fixed: was 3999, now matches CLAUDE.md
        "min_price": 3499,   # NO discount allowed on custom
        "card_type": CardType.CUSTOM,
    },
    "nfc_card": {
        "id": "NFC_001",
        "name": "NFC Metal Card",
        "base_price": 6999,
        "min_price": 6499,  # Max Rs.500 discount
        "card_type": CardType.NFC,
    },
}

EXPIRY_OPTIONS = [
    {"value": 30, "label": "30 Minutes"},
    {"value": 60, "label": "1 Hour"},
    {"value": 120, "label": "2 Hours"},
    {"value": 1440, "label": "24 Hours"},
]


def generate_reference_id() -> str:
    """Generate unique reference ID for payment tracking."""
    timestamp = int(datetime.utcnow().timestamp() * 1000)
    random_part = uuid.uuid4().hex[:8].upper()
    return f"CC-REF-{timestamp}-{random_part}"


def amount_to_paise(amount: Decimal) -> int:
    """Convert amount to paise (smallest currency unit)."""
    return int(amount * 100)


def format_phone_number(phone: str) -> str:
    """Format phone number for WhatsApp API (without + prefix)."""
    return to_wa_send_number(normalize_phone_for_db(phone))


def get_expiry_timestamp(minutes: int) -> str:
    """Get Unix timestamp for expiry time.

    WhatsApp requires expiration to be at least 300 seconds (5 minutes) from now.
    We add a small buffer to account for processing time.
    """
    import time
    # Use time.time() for accurate Unix timestamp
    # Ensure minimum 6 minutes even if user requests less
    effective_minutes = max(minutes, 6)
    expiry_seconds = int(time.time()) + (effective_minutes * 60)
    return str(expiry_seconds)


class WhatsAppPaymentService:
    """Service for managing WhatsApp Razorpay payments."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.access_token = settings.whatsapp_token
        self.phone_number_id = settings.whatsapp_phone_number_id
        self.payment_config_name = settings.whatsapp_payment_config_name
        self.base_url = f"{WHATSAPP_API_BASE}/{self.phone_number_id}"

    def _get_headers(self) -> Dict[str, str]:
        """Get authorization headers for API requests."""
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    async def _handle_response(self, response: httpx.Response) -> Dict[str, Any]:
        """Handle API response and raise appropriate errors."""
        try:
            data = response.json()
        except Exception:
            data = {"raw_text": response.text}

        if response.status_code >= 400:
            error_info = data.get("error", {})
            error_message = error_info.get("message", f"HTTP {response.status_code}")
            error_code = error_info.get("code")

            logger.error(
                "WhatsApp Payment API error",
                status_code=response.status_code,
                error_code=error_code,
                error_message=error_message,
                details=error_info,
            )

            raise WhatsAppPaymentError(
                message=error_message,
                error_code=error_code,
                details=error_info,
            )

        return data

    async def _save_outbound_message(
        self,
        customer_phone: str,
        content: str,
        whatsapp_message_id: Optional[str] = None,
        brand_id=None,
    ) -> Optional[Message]:
        """
        Save an outbound payment message to the database for inbox visibility.

        Args:
            customer_phone: Customer phone number
            content: Message content to save
            whatsapp_message_id: WhatsApp message ID from send response

        Returns:
            Message if saved, None if customer/conversation not found
        """
        try:
            # Delegate to the robust shared logger (find-or-create a valid brand-tagged
            # conversation). commit=False: this runs inside the payment flow's
            # transaction, which commits later.
            from app.services.whatsapp_service import WhatsAppService

            return await WhatsAppService().log_outbound_message(
                self.db,
                content=content,
                phone=customer_phone,
                whatsapp_message_id=whatsapp_message_id,
                brand_id=brand_id,
                commit=False,
            )
        except Exception as e:
            logger.error(
                "Failed to save payment message to inbox",
                phone=customer_phone[-4:],
                error=str(e),
            )
            return None

    def _build_order_details_payload(
        self,
        customer_phone: str,
        customer_name: str,
        amount: Decimal,
        product_key: str,
        reference_id: str,
        expiry_minutes: int,
        description: Optional[str] = None,
        order_number: Optional[str] = None,
        total_amount: Optional[Decimal] = None,
        advance_received: Optional[Decimal] = None,
        product_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build the order_details interactive message payload for Razorpay Gateway."""
        product = PRODUCT_CATALOG.get(product_key, PRODUCT_CATALOG["matte_black_metal"])
        amount_paise = amount_to_paise(amount)
        expiry_timestamp = get_expiry_timestamp(expiry_minutes)
        formatted_phone = format_phone_number(customer_phone)

        # Always use generic product name for customers (they don't need to know internal card types)
        display_product_name = "CarbonCraft - Customized Metal Card"

        # Build appropriate message based on payment type
        if total_amount and advance_received and advance_received > 0:
            # Balance payment after advance has been paid
            body_text = f"""🎉 CarbonCraft Balance Payment

Hi {customer_name}!

Order: {order_number or 'New Order'}
Product: {display_product_name}

Order Total: ₹{total_amount:,.0f}
Advance Paid: ₹{advance_received:,.0f}
Balance Due: ₹{amount:,.0f}

Your order is ready! Please pay the balance to proceed with shipping."""
        elif total_amount and amount < total_amount:
            # Advance payment request (first payment)
            balance_remaining = total_amount - amount
            body_text = f"""🎉 CarbonCraft Advance Payment

Hi {customer_name}!

Order: {order_number or 'New Order'}
Product: {display_product_name}

Order Total: ₹{total_amount:,.0f}
Advance Payment: ₹{amount:,.0f}
Balance (after production): ₹{balance_remaining:,.0f}

Please pay the advance to confirm your order. Balance will be collected once your card is ready."""
        elif total_amount:
            # Full payment
            body_text = f"""🎉 CarbonCraft Order Payment

Hi {customer_name}!

Order: {order_number or 'New Order'}
Product: {display_product_name}

Order Total: ₹{total_amount:,.0f}

Please click "Review and Pay" to complete your order."""
        else:
            # Legacy/simple payment
            body_text = f"""🎉 Your CarbonCraft Premium Metal Card Order

Thank you for choosing CarbonCraft, {customer_name}!

Product: {display_product_name}
Amount: ₹{amount:,.0f}

{description or ''}

Please click "Review and Pay" to complete your order.""".strip()

        # Build interactive content
        interactive_content: Dict[str, Any] = {
            "type": "order_details",
            "body": {"text": body_text},
            "footer": {"text": "CarbonCraft - Premium Metal Cards | Free Delivery"},
        }

        # Only include image header if a valid, externally accessible URL is configured
        # Note: CarbonCraft website blocks external requests (403), so we skip image for now
        # To enable image: set WHATSAPP_PAYMENT_IMAGE_URL to a publicly accessible URL
        # (e.g., hosted on S3, Cloudinary, or any CDN that doesn't block Meta servers)
        image_url = settings.whatsapp_payment_image_url
        if image_url and "carboncraft.in" not in image_url:
            interactive_content["header"] = {
                "type": "image",
                "image": {"link": image_url},
            }

        return {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": formatted_phone,
            "type": "interactive",
            "interactive": {
                **interactive_content,
                "action": {
                    "name": "review_and_pay",
                    "parameters": {
                        "reference_id": reference_id,
                        "type": "digital-goods",
                        "payment_type": "payment_gateway:razorpay",
                        "payment_configuration": self.payment_config_name,
                        "currency": "INR",
                        "total_amount": {
                            "value": amount_paise,
                            "offset": 100,
                        },
                        "order": {
                            "status": "pending",
                            "expiration": {
                                "timestamp": expiry_timestamp,
                                "description": f"Payment link expires in {expiry_minutes} minutes",
                            },
                            "items": [
                                {
                                    "retailer_id": product["id"],
                                    "name": display_product_name,
                                    "amount": {
                                        "value": amount_paise,
                                        "offset": 100,
                                    },
                                    "quantity": 1,
                                    "country_of_origin": "IN",
                                    "importer_name": "CarbonCraft India",
                                }
                            ],
                            "subtotal": {
                                "value": amount_paise,
                                "offset": 100,
                            },
                            "tax": {
                                "value": 0,
                                "offset": 100,
                                "description": "Inclusive of all taxes",
                            },
                            "shipping": {
                                "value": 0,
                                "offset": 100,
                                "description": "Free Delivery via Delhivery",
                            },
                            "discount": {
                                "value": 0,
                                "offset": 100,
                                "description": "No discount",
                                "discount_program_name": "standard",
                            },
                        },
                    },
                },
            },
        }

    def _build_order_status_payload(
        self,
        customer_phone: str,
        reference_id: str,
        status: str,
        message: str,
    ) -> Dict[str, Any]:
        """Build the order_status interactive message payload."""
        formatted_phone = format_phone_number(customer_phone)

        return {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": formatted_phone,
            "type": "interactive",
            "interactive": {
                "type": "order_status",
                "body": {"text": message},
                "action": {
                    "name": "review_order",
                    "parameters": {
                        "reference_id": reference_id,
                        "order": {
                            "status": status,
                            "description": message[:120],
                        },
                    },
                },
            },
        }

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def _send_whatsapp_message(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Send message via WhatsApp Cloud API."""
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        return await self._handle_response(response)

    async def _get_or_create_customer(
        self,
        phone: str,
        name: Optional[str] = None,
    ) -> Customer:
        """Get existing customer or create new one."""
        # Use 10-digit normalized format for database consistency
        # Human input is normalized once; stored identities retain their country.
        normalized_phone = normalize_phone_for_db(phone)

        result = await self.db.execute(
            select(Customer).where(Customer.phone == normalized_phone)
        )
        customer = result.scalar_one_or_none()

        if not customer:
            customer = Customer(
                phone=normalized_phone,
                name=name or "Customer",
                source=CustomerSource.DASHBOARD,
            )
            self.db.add(customer)
            await self.db.flush()

        return customer

    async def _resolve_customer_brand_id(self, customer_id: uuid.UUID):
        """Best-effort brand for a customer = brand of their most recent conversation."""
        from app.models.conversation import Conversation

        row = (
            await self.db.execute(
                select(Conversation.brand_id)
                .where(Conversation.customer_id == customer_id, Conversation.brand_id.isnot(None))
                .order_by(Conversation.started_at.desc())
                .limit(1)
            )
        ).first()
        return row[0] if row else None

    async def create_payment_order(
        self,
        customer_phone: str,
        customer_name: str,
        amount: Decimal,
        product_type: str,
        description: Optional[str] = None,
        expiry_minutes: int = 60,
        agent_id: Optional[uuid.UUID] = None,
        discount_code: Optional[str] = None,
        discount_reason: Optional[str] = None,
        quote_verified: bool = False,
    ) -> Dict[str, Any]:
        """
        Create a payment order and send WhatsApp payment message.

        Args:
            customer_phone: Customer's phone number
            customer_name: Customer's name
            amount: Order amount in INR
            product_type: Product type key from PRODUCT_CATALOG
            description: Optional order description
            expiry_minutes: Payment link expiry time in minutes
            agent_id: Optional agent UUID who created the order
            discount_code: Optional discount/coupon code applied
            discount_reason: Optional reason for discount (e.g., "price_objection", "loyalty")
            quote_verified: Whether agent verified conversation history before agreeing to price

        Returns:
            Order details including reference_id, whatsapp_message_id, etc.
        """
        # Validate product type
        if product_type not in PRODUCT_CATALOG:
            raise ValueError(f"Invalid product type: {product_type}")

        product = PRODUCT_CATALOG[product_type]

        # Validate amount (minimum ₹1 for testing)
        if amount < 1 or amount > 10000:
            raise ValueError("Amount must be between ₹1 and ₹10,000")

        # Generate IDs
        reference_id = generate_reference_id()
        order_service = OrderService(self.db)
        order_number = await order_service.generate_order_number()

        # Get or create customer
        customer = await self._get_or_create_customer(customer_phone, customer_name)

        # Update customer name if provided
        if customer_name and customer.name != customer_name:
            customer.name = customer_name

        # Calculate expiry
        expires_at = datetime.utcnow() + timedelta(minutes=expiry_minutes)

        # Calculate discount details for audit trail
        catalog_price = Decimal(str(product["base_price"]))
        discount_amount = catalog_price - amount if amount < catalog_price else Decimal("0.00")

        # Resolve the customer's brand from their most recent conversation so
        # revenue/conversion can be sliced by brand (CarbonCraft vs MetalExpress).
        brand_id = await self._resolve_customer_brand_id(customer.id)

        # Create order with discount tracking + agent attribution (for KPIs/incentives)
        order = Order(
            order_number=order_number,
            customer_id=customer.id,
            card_type=product["card_type"],
            card_design=product["name"],
            service_type=ServiceType.DIY,
            design_description=description,
            amount=amount,
            subtotal=amount,
            advance_amount=amount,  # Full payment expected
            original_price=catalog_price,
            discount=discount_amount,
            discount_code=discount_code,
            discount_reason=discount_reason,
            quote_verified=quote_verified,
            status=OrderStatus.PENDING,
            payment_status=PaymentStatus.PENDING,
            source=OrderSource.DASHBOARD,
            brand_id=brand_id,
            agent_id=agent_id,
            created_by_agent_id=agent_id,
            created_by_type=OrderCreatedByType.AGENT if agent_id else OrderCreatedByType.SYSTEM,
        )

        self.db.add(order)
        await self.db.flush()

        # Create pending payment record
        payment = Payment(
            order_id=order.id,
            amount=amount,
            payment_type=PaymentType.FULL,
            status=TransactionStatus.PENDING,
            method=PaymentMethod.UPI,
            bank_reference=reference_id,
            notes=f"WhatsApp UPI payment, expires {expires_at.isoformat()}",
        )

        self.db.add(payment)

        # Build and send WhatsApp payment message
        payload = self._build_order_details_payload(
            customer_phone=customer_phone,
            customer_name=customer_name,
            amount=amount,
            product_key=product_type,
            reference_id=reference_id,
            expiry_minutes=expiry_minutes,
            description=description,
        )

        try:
            result = await self._send_whatsapp_message(payload)
            whatsapp_message_id = result.get("messages", [{}])[0].get("id")

            logger.info(
                "WhatsApp payment message sent",
                order_id=str(order.id),
                order_number=order_number,
                reference_id=reference_id,
                whatsapp_message_id=whatsapp_message_id,
                amount=float(amount),
                customer_phone=customer_phone,
            )
        except WhatsAppPaymentError as e:
            logger.error(
                "Failed to send WhatsApp payment message",
                order_id=str(order.id),
                error=e.message,
                error_code=e.error_code,
            )
            # Still save the order but mark the payment as failed
            payment.status = TransactionStatus.FAILED
            payment.error_code = str(e.error_code)
            payment.error_description = e.message
            await self.db.commit()

            raise WhatsAppPaymentError(
                message=f"Failed to send payment message: {e.message}",
                error_code=e.error_code,
                details=e.details,
            )

        await self.db.commit()

        return {
            "success": True,
            "order_id": str(order.id),
            "order_number": order_number,
            "reference_id": reference_id,
            "whatsapp_message_id": whatsapp_message_id,
            "status": "pending",
            "amount": float(amount),
            "currency": "INR",
            "product": product["name"],
            "customer_phone": normalize_phone_for_db(customer_phone),
            "customer_name": customer_name,
            "expires_at": expires_at.isoformat(),
            "payment_id": str(payment.id),
        }

    async def resend_payment_message(
        self,
        order_id: uuid.UUID,
        expiry_minutes: int = 60,
    ) -> Dict[str, Any]:
        """
        Resend payment message for a pending order.

        Args:
            order_id: Order UUID
            expiry_minutes: New expiry time in minutes

        Returns:
            Updated order details
        """
        result = await self.db.execute(
            select(Order)
            .where(Order.id == order_id)
            .options()
        )
        order = result.scalar_one_or_none()

        if not order:
            raise ValueError(f"Order {order_id} not found")

        if order.payment_status != PaymentStatus.PENDING:
            raise ValueError("Can only resend for pending payments")

        # Get customer
        result = await self.db.execute(
            select(Customer).where(Customer.id == order.customer_id)
        )
        customer = result.scalar_one_or_none()

        if not customer:
            raise ValueError("Customer not found")

        # Get payment record
        result = await self.db.execute(
            select(Payment)
            .where(Payment.order_id == order_id)
            .order_by(Payment.created_at.desc())
        )
        payment = result.scalars().first()

        # Generate new reference ID
        reference_id = generate_reference_id()

        # Determine product key from card type
        product_key = "matte_black_metal"
        for key, product in PRODUCT_CATALOG.items():
            if product["card_type"] == order.card_type:
                product_key = key
                break

        # Build and send new payment message
        payload = self._build_order_details_payload(
            customer_phone=customer.phone,
            customer_name=customer.name or "Customer",
            amount=order.amount,
            product_key=product_key,
            reference_id=reference_id,
            expiry_minutes=expiry_minutes,
            description=order.design_description,
        )

        result = await self._send_whatsapp_message(payload)
        whatsapp_message_id = result.get("messages", [{}])[0].get("id")

        # Update payment record
        if payment:
            payment.bank_reference = reference_id
            payment.notes = f"Resent: WhatsApp UPI payment, expires {(datetime.utcnow() + timedelta(minutes=expiry_minutes)).isoformat()}"

        await self.db.commit()

        logger.info(
            "Payment message resent",
            order_id=str(order.id),
            reference_id=reference_id,
            whatsapp_message_id=whatsapp_message_id,
        )

        return {
            "success": True,
            "order_id": str(order.id),
            "order_number": order.order_number,
            "reference_id": reference_id,
            "whatsapp_message_id": whatsapp_message_id,
            "status": "pending",
        }

    async def cancel_payment_order(
        self,
        order_id: uuid.UUID,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Cancel a pending payment order.

        Args:
            order_id: Order UUID
            reason: Optional cancellation reason

        Returns:
            Updated order details
        """
        result = await self.db.execute(
            select(Order).where(Order.id == order_id)
        )
        order = result.scalar_one_or_none()

        if not order:
            raise ValueError(f"Order {order_id} not found")

        if order.payment_status not in [PaymentStatus.PENDING]:
            raise ValueError("Can only cancel pending orders")

        # Get customer
        result = await self.db.execute(
            select(Customer).where(Customer.id == order.customer_id)
        )
        customer = result.scalar_one_or_none()

        # Get payment to find reference_id
        result = await self.db.execute(
            select(Payment)
            .where(Payment.order_id == order_id)
            .order_by(Payment.created_at.desc())
        )
        payment = result.scalars().first()

        # Update order status
        order.status = OrderStatus.CANCELLED
        order.payment_status = PaymentStatus.PENDING  # Keep as pending, not paid
        order.internal_notes = f"Cancelled: {reason or 'No reason provided'}"

        # Update payment status
        if payment:
            payment.status = TransactionStatus.FAILED
            payment.error_description = f"Cancelled: {reason or 'No reason provided'}"

            # Send cancellation status update via WhatsApp
            if customer and payment.bank_reference:
                try:
                    cancel_message = f"""❌ Order Cancelled

Your CarbonCraft order {order.order_number} has been cancelled.

{f'Reason: {reason}' if reason else ''}

If you have any questions, please contact us. We're here to help!"""

                    status_payload = self._build_order_status_payload(
                        customer_phone=customer.phone,
                        reference_id=payment.bank_reference,
                        status="canceled",
                        message=cancel_message,
                    )
                    result = await self._send_whatsapp_message(status_payload)
                    whatsapp_msg_id = result.get("messages", [{}])[0].get("id")

                    # Save to inbox
                    await self._save_outbound_message(
                        customer_phone=customer.phone,
                        content=f"{cancel_message}\n\n[Template: order_cancelled]",
                        whatsapp_message_id=whatsapp_msg_id,
                    )
                except Exception as e:
                    logger.warning(
                        "Failed to send cancellation notification",
                        order_id=str(order_id),
                        error=str(e),
                    )

        await self.db.commit()

        logger.info(
            "Order cancelled",
            order_id=str(order.id),
            order_number=order.order_number,
            reason=reason,
        )

        return {
            "success": True,
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": "cancelled",
        }

    async def process_payment_webhook(
        self,
        reference_id: str,
        transaction_id: str,
        status: str,
        amount_paise: int,
        currency: Optional[str] = None,
        amount_offset: int = 100,
        phone_number_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Reconcile a signed native receipt once, then notify once.

        Order -> Payment locks serialize receipts for one order. A transaction
        advisory lock prevents reuse across native references concurrently.
        Accounting commits before notification; ambiguous sends are not retried.
        """
        matches = (await self.db.execute(
            select(Payment.id, Payment.order_id).where(Payment.bank_reference == reference_id)
        )).all()
        if len(matches) != 1:
            return {"success": False, "error": "Payment reference missing or ambiguous"}
        payment_id, order_id = matches[0]
        status = str(status or "unknown").lower()
        status = {"completed": "success", "declined": "failed"}.get(status, status)
        transaction_id = str(transaction_id or "").strip()
        if transaction_id:
            await self.db.execute(text(
                "SELECT pg_advisory_xact_lock(hashtextextended(:receipt_key, 0))"
            ), {"receipt_key": "whatsapp-native-receipt:" + transaction_id})
        order = await self.db.scalar(
            select(Order).where(Order.id == order_id).with_for_update().execution_options(populate_existing=True)
        )
        payment = await self.db.scalar(
            select(Payment).where(Payment.id == payment_id).with_for_update().execution_options(populate_existing=True)
        )
        if not order or not payment:
            return {"success": False, "error": "Payment order not found"}

        def result(**extra):
            return {"success": True, "order_id": str(order.id), "order_number": order.order_number,
                    "payment_status": payment.status.value, "order_status": order.status.value, **extra}

        metadata = dict(payment.gateway_response or {})
        binding = metadata.get("pilot") or {}
        event = {"transaction_id": transaction_id, "status": status, "amount_paise": amount_paise,
                 "currency": currency, "offset": amount_offset}

        async def reconciliation(reason):
            # Preserve operations holds, quote and original successful receipt.
            order.flagged_for_review = True
            note = "Native payment review: " + reason
            if note not in (order.flag_reason or ""):
                order.flag_reason = (((order.flag_reason + "\n") if order.flag_reason else "") + note)[:500]
            payment.error_code = "receipt_reconciliation"
            payment.error_description = reason
            payment.gateway_response = {**metadata, "reconciliation": {"reason": reason, "event": event}}
            await self.db.commit()
            return result(success=False, reconciliation_required=True, error=reason)

        channel = None
        if phone_number_id:
            channel = await self.db.scalar(select(Channel).where(Channel.phone_number_id == phone_number_id))
            if (not channel or channel.channel_type != ConversationChannel.WHATSAPP
                    or (order.brand_id and channel.brand_id != order.brand_id)):
                return await reconciliation("Receipt sender channel does not match order")
        if binding:
            conversation = await self.db.get(Conversation, order.conversation_id) if order.conversation_id else None
            if (not channel or not conversation or str(channel.id) != binding.get("channel_id")
                    or str(order.customer_id) != binding.get("customer_id")
                    or str(conversation.id) != binding.get("conversation_id")
                    or conversation.customer_id != order.customer_id
                    or conversation.brand_id != order.brand_id or conversation.channel_id != channel.id):
                return await reconciliation("Pilot receipt identity binding does not match")

        # Preserve trusted receipts against late failures or unknown events. A
        # second successful transaction on a settled reference needs review.
        if payment.status in (TransactionStatus.SUCCESS, TransactionStatus.REFUNDED):
            if status == "success":
                if transaction_id != payment.upi_id:
                    return await reconciliation("Additional transaction for settled reference")
                if (type(amount_paise) is not int or Decimal(amount_paise) / 100 != payment.amount
                        or amount_offset != 100 or (currency is not None and str(currency).upper() != payment.currency)):
                    return await reconciliation("Conflicting receipt for settled reference")
            await self.db.commit()
            if payment.status == TransactionStatus.SUCCESS and (binding.get('production_order') or binding.get('receipt_probe')):
                from app.services.customer_pilot_receipt_notification import notify_verified_payment
                await notify_verified_payment(self.db, payment.id)
            return result(duplicate=True, ignored=True)
        if status not in ("success", "failed"):
            await self.db.commit()
            return result(ignored=True)
        if status == "failed":
            payment.status = TransactionStatus.FAILED
            payment.error_code = "provider_failed"
            payment.error_description = "Provider reported payment failed"
            payment.gateway_response = {**metadata, "last_failure": event}
            await self.db.commit()
            return result()

        if metadata.get('manual_receipt_recorded'):
            return await reconciliation('Manual QR receipt already recorded; review this later native payment before crediting it')

        if not transaction_id or len(transaction_id) > 100:
            return await reconciliation("Missing or invalid transaction identity")
        if (type(amount_paise) is not int or amount_paise <= 0 or type(amount_offset) is not int
                or amount_offset != 100):
            return await reconciliation("Invalid amount or currency offset")
        amount = Decimal(amount_paise) / Decimal(100)
        if payment.amount is None or payment.amount <= 0 or amount != payment.amount:
            return await reconciliation("Received amount differs from expected payment")
        expected_currency = str(payment.currency or "").upper()
        if (expected_currency != "INR" or expected_currency != str(order.currency or "").upper()
                or (currency is not None and str(currency).upper() != expected_currency)
                or (binding and currency is None)):
            return await reconciliation("Receipt currency does not match payment and order")
        if payment.brand_id is not None and payment.brand_id != order.brand_id:
            return await reconciliation("Payment brand does not match order")
        if payment.payment_type not in (PaymentType.ADVANCE, PaymentType.FULL, PaymentType.BALANCE):
            return await reconciliation("Receipt is not a supported collection purpose")
        if order.status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED):
            return await reconciliation("Receipt received for cancelled or refunded order")

        other_receipt = await self.db.scalar(select(Payment.id).where(
            Payment.id != payment.id, or_(Payment.upi_id == transaction_id, Payment.razorpay_payment_id == transaction_id),
            Payment.status.in_([TransactionStatus.SUCCESS, TransactionStatus.REFUNDED]),
        ).limit(1))
        if other_receipt:
            return await reconciliation("Transaction already credited to another payment")
        total_before = (order.advance_paid or Decimal(0)) + (order.balance_paid or Decimal(0))
        if total_before + amount > order.amount:
            return await reconciliation("Receipt exceeds remaining order amount")

        payment.status = TransactionStatus.SUCCESS
        payment.upi_id = transaction_id
        payment.verified_amount = amount
        payment.verified_at = datetime.utcnow()
        payment.error_code = None
        payment.error_description = None
        if payment.payment_type == PaymentType.BALANCE:
            order.balance_paid = (order.balance_paid or Decimal(0)) + amount
        else:
            order.advance_paid = (order.advance_paid or Decimal(0)) + amount
            # Payment never establishes artwork approval, QA or dispatch.
            if order.status == OrderStatus.PENDING and not binding.get("fulfilment_hold") and not binding.get('production_order'):
                order.status = OrderStatus.CONFIRMED
                order.confirmed_at = datetime.utcnow()
        total_paid = order.advance_paid + order.balance_paid
        order.payment_status = PaymentStatus.FULLY_PAID if total_paid == order.amount else PaymentStatus.ADVANCE_PAID

        if binding.get('production_order') or binding.get('receipt_probe'):
            # New scoped native orders share the durable acknowledgement and
            # secure-details workflow. Keep historical native orders unchanged.
            payment.gateway_response = {**metadata, 'receipt': event, 'address_collection': 'pending'}
            from app.services.customer_pilot_payments import apply_verified_order_workflow
            await apply_verified_order_workflow(self.db, payment, order, conversation)
            response = result()
            await self.db.commit()
            from app.services.customer_pilot_receipt_notification import notify_verified_payment
            await notify_verified_payment(self.db, payment.id)
            return response

        customer = await self.db.get(Customer, order.customer_id)
        if channel is None:
            channel = await self.db.scalar(select(Channel).where(Channel.phone_number_id == self.phone_number_id))
        can_notify = bool(customer and channel and channel.is_active
                          and (not order.brand_id or channel.brand_id == order.brand_id))
        # Claim one attempt durably before leaving the accounting transaction.
        # A crash after commit needs manual reconciliation, never a blind retry.
        payment.gateway_response = {**metadata, "receipt": event,
                                    "receipt_notification": {"status": "attempted" if can_notify else "not_sent"}}
        payment_id, order_number, brand_id = payment.id, order.order_number, order.brand_id
        response = result()
        remaining = order.amount - total_paid
        await self.db.commit()

        if can_notify:
            text_body = (f"✅ *Payment received*\n\nOrder: {order_number}\n"
                         f"Received: ₹{amount:,.2f}\nRemaining: ₹{remaining:,.2f}")
            if binding.get("fulfilment_hold"):
                text_body += "\n\nThis is a real payment in the founder pilot. Fulfilment remains on hold for your team's review."
            elif remaining == 0:
                text_body += "\n\nYour payment is complete. Dispatch updates will follow when your order is ready."
            else:
                text_body += "\n\nThank you. The remaining balance is shown above."
            message_id = None
            notification_status = "unknown"
            try:
                client = whatsapp_client_for(channel)
                async with httpx.AsyncClient(timeout=20.0) as http:
                    base_url = client.base_url.replace("/v18.0/", "/v21.0/")
                    sent = await http.post(f"{base_url}/messages", headers=client._get_headers(), json={
                        "messaging_product": "whatsapp", "recipient_type": "individual",
                        "to": format_phone_number(customer.phone), "type": "text", "text": {"body": text_body},
                    })
                sent_data = await self._handle_response(sent)
                message_id = (sent_data.get("messages") or [{}])[0].get("id")
                notification_status = "accepted" if message_id else "unknown"
            except WhatsAppPaymentError:
                notification_status = "rejected"
                logger.warning("Native receipt confirmation rejected", payment_id=str(payment_id))
            except Exception:
                logger.warning("Native receipt confirmation needs review", payment_id=str(payment_id))
            # Merge under the same locks to preserve concurrent review evidence.
            order = await self.db.scalar(select(Order).where(Order.id == order_id).with_for_update()
                                         .execution_options(populate_existing=True))
            if notification_status != "accepted":
                order.flagged_for_review = True
                note = "Payment verified; receipt confirmation " + notification_status + ". Review before resend."
                if note not in (order.flag_reason or ""):
                    order.flag_reason = (((order.flag_reason + "\n") if order.flag_reason else "") + note)[:500]
            payment = await self.db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update()
                                           .execution_options(populate_existing=True))
            payment.gateway_response = {**(payment.gateway_response or {}), "receipt_notification": {
                "status": notification_status, "whatsapp_message_id": message_id,
            }}
            await self.db.commit()
            if message_id:
                if binding:
                    self.db.add(Message(conversation_id=order.conversation_id, sender_type=SenderType.AGENT,
                                        message_type=MessageType.TEXT, content=text_body,
                                        whatsapp_message_id=message_id))
                else:
                    await self._save_outbound_message(customer_phone=customer.phone, content=text_body,
                                                      whatsapp_message_id=message_id, brand_id=brand_id)
                await self.db.commit()
        return response

    async def get_payment_orders(
        self,
        page: int = 1,
        per_page: int = 20,
        status: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Get list of payment orders.

        Args:
            page: Page number (1-indexed)
            per_page: Items per page
            status: Filter by payment status

        Returns:
            Paginated list of orders
        """
        from sqlalchemy import func
        from sqlalchemy.orm import selectinload

        query = (
            select(Order)
            .options(selectinload(Order.customer), selectinload(Order.payments))
            .where(Order.source == OrderSource.DASHBOARD)
            .order_by(Order.created_at.desc())
        )

        if status:
            status_map = {
                "pending": PaymentStatus.PENDING,
                "paid": PaymentStatus.FULLY_PAID,
                "advance_paid": PaymentStatus.ADVANCE_PAID,
            }
            if status in status_map:
                query = query.where(Order.payment_status == status_map[status])

        # Count total
        count_query = select(func.count()).select_from(
            query.subquery()
        )
        total_result = await self.db.execute(count_query)
        total = total_result.scalar() or 0

        # Apply pagination
        query = query.offset((page - 1) * per_page).limit(per_page)
        result = await self.db.execute(query)
        orders = result.scalars().all()

        return {
            "orders": [
                {
                    "id": str(o.id),
                    "order_number": o.order_number,
                    "customer_name": o.customer.name if o.customer else "Unknown",
                    "customer_phone": o.customer.phone if o.customer else "",
                    "amount": float(o.amount),
                    "product": o.card_design,
                    "status": o.status.value,
                    "payment_status": o.payment_status.value,
                    "created_at": o.created_at.isoformat(),
                    "reference_id": o.payments[0].bank_reference if o.payments else None,
                }
                for o in orders
            ],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page if total > 0 else 1,
        }

    async def send_payment_for_order(
        self,
        order_id: uuid.UUID,
        amount: float,
        product_type: str = "matte_black_metal",
        expiry_minutes: int = 1440,
        description: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send WhatsApp payment request for an existing order.

        This is used after order creation to send payment link to customer.

        Args:
            order_id: Existing order UUID
            amount: Payment amount in INR (balance due)
            product_type: Product type key from catalog
            expiry_minutes: Payment link expiry (default 24 hours)
            description: Optional payment description

        Returns:
            Payment request details
        """
        from sqlalchemy.orm import selectinload

        # Get order with customer
        result = await self.db.execute(
            select(Order)
            .where(Order.id == order_id)
            .options(selectinload(Order.customer))
        )
        order = result.scalar_one_or_none()

        if not order:
            raise WhatsAppPaymentError(f"Order {order_id} not found")

        if (getattr(order, "currency", None) or "INR") != "INR":
            raise WhatsAppPaymentError("Use the international Razorpay balance link for this order; in-chat INR payments are unavailable.")

        if not order.customer:
            raise WhatsAppPaymentError("Order has no customer")

        customer = order.customer

        # Validate product type
        product = PRODUCT_CATALOG.get(product_type)
        if not product:
            product = PRODUCT_CATALOG["matte_black_metal"]

        # Generate reference ID
        reference_id = generate_reference_id()

        # Determine payment type based on whether advance was already paid
        advance_already_paid = order.advance_paid or Decimal("0")
        payment_type = PaymentType.BALANCE if advance_already_paid > 0 else PaymentType.ADVANCE

        # Create payment record
        payment = Payment(
            order_id=order.id,
            amount=Decimal(str(amount)),
            payment_type=payment_type,
            status=TransactionStatus.PENDING,
            method=PaymentMethod.UPI,
            bank_reference=reference_id,
            notes=f"WhatsApp Razorpay payment for order {order.order_number}",
        )
        self.db.add(payment)

        # Get display name for product (use card_design if set, otherwise from catalog)
        display_product_name = order.card_design or product["name"]

        # Build WhatsApp payment message with full order context
        payload = self._build_order_details_payload(
            customer_phone=customer.phone,
            customer_name=customer.name or "Customer",
            amount=Decimal(str(amount)),
            product_key=product_type,
            reference_id=reference_id,
            expiry_minutes=expiry_minutes,
            description=description or order.design_description,
            order_number=order.order_number,
            total_amount=order.amount,
            advance_received=advance_already_paid,
            product_name=display_product_name,
        )

        # Send via WhatsApp
        try:
            result = await self._send_whatsapp_message(payload)
            whatsapp_message_id = result.get("messages", [{}])[0].get("id")

            await self.db.commit()

            logger.info(
                "WhatsApp payment request sent for order",
                order_id=str(order.id),
                order_number=order.order_number,
                reference_id=reference_id,
                amount=amount,
                whatsapp_message_id=whatsapp_message_id,
            )

            return {
                "success": True,
                "order_id": str(order.id),
                "order_number": order.order_number,
                "reference_id": reference_id,
                "whatsapp_message_id": whatsapp_message_id,
                "amount": amount,
                "payment_id": str(payment.id),
            }

        except Exception as e:
            # Mark payment as failed but don't rollback - order exists
            payment.status = TransactionStatus.FAILED
            payment.error_description = str(e)
            await self.db.commit()

            logger.error(
                "Failed to send WhatsApp payment for order",
                order_id=str(order.id),
                error=str(e),
            )
            raise WhatsAppPaymentError(
                message=f"Failed to send WhatsApp payment: {str(e)}",
                error_code=500,
            )

    async def send_advance_payment_request(
        self,
        order_id: uuid.UUID,
        advance_amount: float,
        product_type: str = "matte_black_metal",
        expiry_minutes: int = 1440,
    ) -> Dict[str, Any]:
        """
        Send WhatsApp advance payment request for a new order.

        This is used when creating an order to collect the advance payment first.
        The balance will be collected later when the order is ready.

        Args:
            order_id: Order UUID
            advance_amount: Advance payment amount to collect
            product_type: Product type key from catalog
            expiry_minutes: Payment link expiry (default 24 hours)

        Returns:
            Payment request details
        """
        from sqlalchemy.orm import selectinload

        # Get order with customer
        result = await self.db.execute(
            select(Order)
            .where(Order.id == order_id)
            .options(selectinload(Order.customer))
        )
        order = result.scalar_one_or_none()

        if not order:
            raise WhatsAppPaymentError(f"Order {order_id} not found")

        if (getattr(order, "currency", None) or "INR") != "INR":
            raise WhatsAppPaymentError("Use the international Razorpay balance link for this order; in-chat INR payments are unavailable.")

        if not order.customer:
            raise WhatsAppPaymentError("Order has no customer")

        customer = order.customer

        # Validate product type
        product = PRODUCT_CATALOG.get(product_type)
        if not product:
            product = PRODUCT_CATALOG["matte_black_metal"]

        # Generate reference ID
        reference_id = generate_reference_id()

        # Create advance payment record
        payment = Payment(
            order_id=order.id,
            amount=Decimal(str(advance_amount)),
            payment_type=PaymentType.ADVANCE,
            status=TransactionStatus.PENDING,
            method=PaymentMethod.UPI,
            bank_reference=reference_id,
            notes=f"WhatsApp advance payment for order {order.order_number}",
        )
        self.db.add(payment)

        # Get display name for product
        display_product_name = order.card_design or product["name"]

        # Build WhatsApp payment message for advance payment
        payload = self._build_order_details_payload(
            customer_phone=customer.phone,
            customer_name=customer.name or "Customer",
            amount=Decimal(str(advance_amount)),
            product_key=product_type,
            reference_id=reference_id,
            expiry_minutes=expiry_minutes,
            order_number=order.order_number,
            total_amount=order.amount,
            advance_received=Decimal("0"),  # No advance received yet
            product_name=display_product_name,
        )

        # Send via WhatsApp
        try:
            result = await self._send_whatsapp_message(payload)
            whatsapp_message_id = result.get("messages", [{}])[0].get("id")

            # Save message to inbox
            inbox_content = f"""💳 *Advance Payment Request*

Order: #{order.order_number}
Product: {display_product_name}
Advance Amount: ₹{advance_amount:,.0f}
Total Order: ₹{float(order.amount):,.0f}

Payment link sent via WhatsApp.

[Template: payment_request]"""
            await self._save_outbound_message(
                customer_phone=customer.phone,
                content=inbox_content,
                whatsapp_message_id=whatsapp_message_id,
            )

            await self.db.commit()

            logger.info(
                "WhatsApp advance payment request sent",
                order_id=str(order.id),
                order_number=order.order_number,
                reference_id=reference_id,
                advance_amount=advance_amount,
                total_amount=float(order.amount),
                whatsapp_message_id=whatsapp_message_id,
            )

            return {
                "success": True,
                "order_id": str(order.id),
                "order_number": order.order_number,
                "reference_id": reference_id,
                "whatsapp_message_id": whatsapp_message_id,
                "advance_amount": advance_amount,
                "total_amount": float(order.amount),
                "payment_id": str(payment.id),
            }

        except Exception as e:
            # Mark payment as failed but don't rollback - order exists
            payment.status = TransactionStatus.FAILED
            payment.error_description = str(e)
            await self.db.commit()

            logger.error(
                "Failed to send WhatsApp advance payment request",
                order_id=str(order.id),
                error=str(e),
            )
            raise WhatsAppPaymentError(
                message=f"Failed to send WhatsApp advance payment: {str(e)}",
                error_code=500,
            )

    async def send_balance_payment_request(
        self,
        order_id: uuid.UUID,
        expiry_minutes: int = 1440,
    ) -> Dict[str, Any]:
        """
        Send WhatsApp balance payment request after production is complete.

        This is used when the order is ready and remaining balance needs to be collected.

        Args:
            order_id: Order UUID
            expiry_minutes: Payment link expiry (default 24 hours)

        Returns:
            Payment request details
        """
        from sqlalchemy.orm import selectinload

        # Get order with customer
        result = await self.db.execute(
            select(Order)
            .where(Order.id == order_id)
            .options(selectinload(Order.customer))
        )
        order = result.scalar_one_or_none()

        if not order:
            raise WhatsAppPaymentError(f"Order {order_id} not found")

        if (getattr(order, "currency", None) or "INR") != "INR":
            raise WhatsAppPaymentError("Use the international Razorpay balance link for this order; in-chat INR payments are unavailable.")

        if not order.customer:
            raise WhatsAppPaymentError("Order has no customer")

        # Calculate balance due
        advance_paid = order.advance_paid or Decimal("0")
        balance_paid = order.balance_paid or Decimal("0")
        total_paid = advance_paid + balance_paid
        balance_due = order.amount - total_paid

        if balance_due <= 0:
            raise WhatsAppPaymentError("No balance due - order is fully paid")

        customer = order.customer

        # Resolve the order's brand + its active WhatsApp channel so the request
        # goes out from the BRAND's own number (never a hardcoded one).
        brand = None
        channel = None
        if order.brand_id:
            brand = (
                await self.db.execute(select(Brand).where(Brand.id == order.brand_id))
            ).scalar_one_or_none()
            channel = (
                await self.db.execute(
                    select(Channel)
                    .where(
                        Channel.brand_id == order.brand_id,
                        Channel.channel_type == ConversationChannel.WHATSAPP,
                        Channel.is_active == True,  # noqa: E712
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
        brand_name = brand.name if brand else "CarbonCraft"

        reference_id = generate_reference_id()
        display_product_name = order.card_design or "Metal Card"

        # CarbonCraft keeps the in-chat Razorpay WhatsApp-Pay gateway (its number is
        # onboarded for it). Every other brand (MetalExpress, …) gets a Razorpay
        # payment LINK sent as text from its OWN number — works on the shared
        # Razorpay account with no WhatsApp-Pay onboarding, and is auto-reconciled
        # by the Razorpay webhook.
        use_whatsapp_pay = (
            bool(self.payment_config_name)
            and channel is not None
            and channel.phone_number_id == self.phone_number_id
        )

        # Create balance payment record (PENDING until paid)
        payment = Payment(
            order_id=order.id,
            brand_id=order.brand_id,
            amount=balance_due,
            payment_type=PaymentType.BALANCE,
            status=TransactionStatus.PENDING,
            method=PaymentMethod.UPI,
            bank_reference=reference_id,
            notes=f"{brand_name} balance payment for order {order.order_number}",
        )
        self.db.add(payment)

        try:
            if use_whatsapp_pay:
                # --- CarbonCraft: in-chat WhatsApp Pay gateway (unchanged) ---
                product_type_map = {
                    CardType.MATTE_BLACK: "matte_black_metal",
                    CardType.GLOSSY: "glossy_metal",
                    CardType.GOLD: "gold_metal",
                    CardType.ROSE_GOLD: "rose_gold_metal",
                    CardType.CUSTOM: "custom_design",
                }
                product_type = product_type_map.get(order.card_type, "matte_black_metal")
                payload = self._build_order_details_payload(
                    customer_phone=customer.phone,
                    customer_name=customer.name or "Customer",
                    amount=balance_due,
                    product_key=product_type,
                    reference_id=reference_id,
                    expiry_minutes=expiry_minutes,
                    order_number=order.order_number,
                    total_amount=order.amount,
                    advance_received=advance_paid,
                    product_name=display_product_name,
                )
                result = await self._send_whatsapp_message(payload)
                whatsapp_message_id = result.get("messages", [{}])[0].get("id")
            else:
                # --- MetalExpress / other brands: Razorpay payment link from the
                #     brand's own WhatsApp number ---
                if channel is None:
                    raise WhatsAppPaymentError(
                        f"No active WhatsApp channel for the brand of order {order.order_number}"
                    )
                from app.services.payment_service import PaymentService

                link_info = await PaymentService(self.db).generate_payment_link(
                    order_id=order.id,
                    amount=balance_due,
                    description=f"{brand_name} - Order {order.order_number} balance",
                    expire_minutes=min(expiry_minutes, 1440),
                )
                short_url = link_info["payment_link"]
                payment.payment_link = short_url
                payment.payment_link_id = link_info.get("payment_link_id")

                message = (
                    f"Hi {customer.name or 'there'}! 🎉\n\n"
                    f"Your *{brand_name}* order *{order.order_number}* is ready to ship.\n\n"
                    f"Order Total: ₹{float(order.amount):,.0f}\n"
                    f"Advance Paid: ₹{float(advance_paid):,.0f}\n"
                    f"*Balance Due: ₹{float(balance_due):,.0f}*\n\n"
                    f"Pay securely to dispatch your order:\n{short_url}\n\n"
                    f"✅ UPI · Cards · Net Banking"
                )
                client = whatsapp_client_for(channel)
                result = await client.send_text_message(
                    format_phone_number(customer.phone), message
                )
                whatsapp_message_id = (
                    result.get("messages", [{}])[0].get("id")
                    if isinstance(result, dict)
                    else None
                )

            # Save a copy to the inbox (brand-tagged) for dashboard visibility.
            inbox_content = f"""💳 *Balance Payment Request*

Order: #{order.order_number}
Product: {display_product_name}

Order Total: ₹{float(order.amount):,.0f}
Advance Paid: ₹{float(advance_paid):,.0f}
Balance Due: ₹{float(balance_due):,.0f}

Payment request sent via WhatsApp.

[Template: balance_payment_request]"""
            await self._save_outbound_message(
                customer_phone=customer.phone,
                content=inbox_content,
                whatsapp_message_id=whatsapp_message_id,
                brand_id=order.brand_id,
            )

            await self.db.commit()

            logger.info(
                "Balance payment request sent",
                order_id=str(order.id),
                order_number=order.order_number,
                brand=brand_name,
                mechanism="whatsapp_pay" if use_whatsapp_pay else "payment_link",
                reference_id=reference_id,
                balance_amount=float(balance_due),
                advance_paid=float(advance_paid),
                whatsapp_message_id=whatsapp_message_id,
            )

            return {
                "success": True,
                "order_id": str(order.id),
                "order_number": order.order_number,
                "reference_id": reference_id,
                "whatsapp_message_id": whatsapp_message_id,
                "balance_amount": float(balance_due),
                "advance_paid": float(advance_paid),
                "payment_id": str(payment.id),
            }

        except Exception as e:
            payment.status = TransactionStatus.FAILED
            payment.error_description = str(e)
            await self.db.commit()

            logger.error(
                "Failed to send balance payment request",
                order_id=str(order.id),
                error=str(e),
            )
            raise WhatsAppPaymentError(
                message=f"Failed to send balance payment: {str(e)}",
                error_code=500,
            )


# Export product catalog for frontend
def get_product_catalog() -> Dict[str, Any]:
    """Get product catalog for frontend."""
    return {
        "products": [
            {
                "key": key,
                "id": product["id"],
                "name": product["name"],
                "base_price": product["base_price"],
            }
            for key, product in PRODUCT_CATALOG.items()
        ],
        "expiry_options": EXPIRY_OPTIONS,
    }
