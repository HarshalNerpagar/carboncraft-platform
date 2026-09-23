"""
CarbonCraft AI System - Notification Service

Handles sending WhatsApp notifications for order events.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import RetryError

from app.integrations.whatsapp_client import WhatsAppClient, WhatsAppAPIError
from app.models.customer import Customer
from app.models.conversation import Conversation, ConversationStatus, ConversationChannel
from app.models.message import Message, MessageType, SenderType
from app.utils.phone import normalize_phone_for_db, to_wa_send_number

logger = structlog.get_logger(__name__)


class NotificationService:
    """
    Service for sending order-related notifications via WhatsApp.

    Handles:
    - Order confirmation messages
    - Payment confirmation messages
    - Shipping/tracking notifications
    - Order status updates
    """

    def __init__(self):
        """Initialize with WhatsApp client."""
        self.whatsapp = WhatsAppClient()

    async def _save_outbound_message(
        self,
        db: AsyncSession,
        phone: str,
        content: str,
        whatsapp_message_id: Optional[str] = None,
        brand_id=None,
    ) -> Optional[Message]:
        """
        Save an outbound notification message to the conversation so it's visible in
        the dashboard. Delegates to the robust shared logger (finds or creates a
        valid brand-tagged conversation; never drops the message).
        """
        try:
            from app.services.whatsapp_service import WhatsAppService

            return await WhatsAppService().log_outbound_message(
                db,
                content=content,
                phone=normalize_phone_for_db(phone),
                whatsapp_message_id=whatsapp_message_id,
                brand_id=brand_id,
            )
        except Exception as e:
            logger.error("Failed to save notification message", phone=phone[-4:], error=str(e))
            return None

    async def send_order_confirmation(
        self,
        phone: str,
        customer_name: str,
        order_number: str,
        product_name: str,
        amount: Decimal,
        payment_type: str,  # "full", "advance", "cod"
        estimated_delivery: Optional[str] = None,
        db: Optional[AsyncSession] = None,
        brand_name: str = "CarbonCraft",
        track_url: Optional[str] = None,
        client: Optional[WhatsAppClient] = None,
        brand_id=None,
        brand_slug: str = "carboncraft",
        confirmation_payment_id: Optional[str] = None,
        card_link_token: Optional[str] = None,
        currency: str = "INR",
    ) -> Optional[bool]:
        """
        Send order confirmation message to customer via WhatsApp.

        Args:
            phone: Customer phone number (with country code)
            customer_name: Customer's name
            order_number: Order number (CC-YYMM-NNNN format)
            product_name: Name of the product ordered
            amount: Amount paid now
            payment_type: Type of payment (full/advance/cod)
            estimated_delivery: Estimated delivery date string
            db: Optional database session to save message to inbox

        Returns:
            True if WhatsApp accepts the template (delivery is asynchronous),
            False if it is rejected or no message id is returned; None if the
            transport outcome is uncertain (retain the send claim to avoid duplicates).
        """
        # A checkout does not open WhatsApp's 24-hour service window. Send only
        # the approved template, and return failure if Meta does not accept it.
        # payment_type / estimated_delivery / track_url remain accepted for
        # callers, but cannot add fields absent from the approved template.
        phone = normalize_phone_for_db(phone)
        customer_name = self._confirmation_name(customer_name)
        product_name = (product_name or "").strip() or "Metal Card"
        wa = client or self.whatsapp

        if brand_slug == "carboncraft" and not (card_link_token or "").strip():
            logger.error("Combined confirmation requires the order's card-details token",
                         order_number=order_number, brand=brand_slug)
            return False

        # Summary of the actual template fields; the delivery webhook determines
        # whether the customer received it after Meta accepts the request.
        formatted_amount = f"₹{amount:,.0f}" if currency == "INR" else f"{currency} {amount:,.2f}"
        template_content = f"""🎉 Order confirmed

Customer: {customer_name}
Order: {order_number}
Design: {product_name}
Amount paid: {formatted_amount}

[Template: order_confirm]"""
        if brand_slug == "carboncraft":
            from app.services.order_message_templates import combined_order_summary

            template_content = combined_order_summary(
                customer_name, order_number, product_name, (f"₹{amount:,.0f}" if currency == "INR" else f"{currency} {amount:,.2f}"),
            )

        try:
            result = await self._send_order_confirmation_template(
                phone=phone,
                customer_name=customer_name,
                order_number=order_number,
                amount=amount,
                product_name=product_name,
                brand_slug=brand_slug,
                client=wa,
                card_link_token=card_link_token,
                currency=currency,
            )
            messages = result.get("messages") if isinstance(result, dict) else None
            whatsapp_msg_id = messages[0].get("id") if messages else None
            if not whatsapp_msg_id:
                logger.error(
                    "Order confirmation template was not accepted: missing message id",
                    order_number=order_number,
                    brand=brand_slug,
                    phone=phone[-4:],
                )
                return False

            if confirmation_payment_id:
                from app.services.order_confirmation_delivery import register_confirmation_message

                await register_confirmation_message(confirmation_payment_id, whatsapp_msg_id)

            if db is not None:
                await self._save_outbound_message(
                    db=db,
                    phone=phone,
                    content=template_content,
                    whatsapp_message_id=whatsapp_msg_id,
                    brand_id=brand_id,
                )
            logger.info(
                "Order confirmation template accepted by WhatsApp",
                order_number=order_number,
                brand=brand_slug,
                phone=phone[-4:],
                whatsapp_message_id=whatsapp_msg_id,
            )
            return True
        except WhatsAppAPIError as e:
            logger.error(
                "Failed to send order confirmation template",
                order_number=order_number,
                brand=brand_slug,
                phone=phone[-4:],
                error=str(e),
                error_code=e.error_code,
            )
            return False
        except Exception as e:
            # Tenacity can wrap the final transport/API exception. A response lost
            # after Meta accepted the request must not free the send claim. This
            # blocks caller-level resends; the client retains its existing internal
            # transport retry policy, so this is not an exactly-once guarantee.
            cause = e.last_attempt.exception() if isinstance(e, RetryError) else e
            if isinstance(cause, WhatsAppAPIError):
                logger.error("Order confirmation template rejected after retries",
                             order_number=order_number, error_code=cause.error_code)
                return False
            logger.error(
                "Order confirmation outcome uncertain; send claim retained for review",
                order_number=order_number,
                error=str(e),
            )
            return None

    @staticmethod
    def _confirmation_name(customer_name: str) -> str:
        """Avoid addressing payment-first buyers as the placeholder 'Customer'."""
        name = (customer_name or "").strip()
        return "there" if not name or name.casefold() == "customer" else name

    async def _send_order_confirmation_template(
        self,
        phone: str,
        customer_name: str,
        order_number: str,
        amount: Decimal,
        product_name: str = "",
        brand_slug: str = "carboncraft",
        client: Optional[WhatsAppClient] = None,
        card_link_token: Optional[str] = None,
        currency: str = "INR",
    ) -> dict:
        """CarbonCraft combines confirmation + details; other brands retain their template."""
        from app.services.order_message_templates import (
            ORDER_CONFIRM_DETAILS_TEMPLATE_NAME, ORDER_CONFIRM_DETAILS_TEMPLATE_LANGUAGE,
        )

        combined = brand_slug == "carboncraft"
        if combined and not (card_link_token or "").strip():
            raise ValueError("Combined confirmation requires a card-details token")
        wa = client or self.whatsapp
        components = [{
            "type": "body",
            "parameters": [
                {"type": "text", "text": self._confirmation_name(customer_name)},
                {"type": "text", "text": order_number},
                {"type": "text", "text": (product_name or "").strip() or "Metal Card"},
                {"type": "text", "text": (f"₹{amount:,.0f}" if currency == "INR" else f"{currency} {amount:,.2f}")},
            ],
        }]
        if combined:
            components.append({
                "type": "button", "sub_type": "url", "index": "0",
                "parameters": [{"type": "text", "text": card_link_token}],
            })
        return await wa.send_template_message(
            to=to_wa_send_number(normalize_phone_for_db(phone)),
            template_name=ORDER_CONFIRM_DETAILS_TEMPLATE_NAME if combined else "order_confirm",
            language_code=(ORDER_CONFIRM_DETAILS_TEMPLATE_LANGUAGE if combined else
                           "en" if brand_slug == "metalexpress" else "en_US"),
            components=components,
        )

    async def send_payment_confirmation(
        self,
        phone: str,
        customer_name: str,
        order_number: str,
        amount: Decimal,
        payment_type: str,  # "advance", "balance", "full"
        razorpay_payment_id: Optional[str] = None,
        db: Optional[AsyncSession] = None,
    ) -> bool:
        """
        Send payment confirmation message.

        Args:
            phone: Customer phone number
            customer_name: Customer's name
            order_number: Order number
            amount: Amount received
            payment_type: Type of payment
            razorpay_payment_id: Razorpay payment ID for reference
            db: Optional database session to save message to inbox

        Returns:
            True if sent successfully
        """
        payment_ref = f"\n🔗 Payment ID: {razorpay_payment_id}" if razorpay_payment_id else ""

        if payment_type == "advance":
            message = f"""✅ *Advance Payment Received!*

Hi {customer_name}!

We've received your advance payment of *₹{amount:,.0f}* for order *{order_number}*.{payment_ref}

*Next Steps:*
1. Our team will create your custom design
2. You'll receive design preview for approval
3. Once approved, we'll start production

Thank you for choosing CarbonCraft! 🙏"""

        elif payment_type == "balance":
            message = f"""✅ *Balance Payment Received!*

Hi {customer_name}!

We've received your balance payment of *₹{amount:,.0f}* for order *{order_number}*.{payment_ref}

Your order is now *fully paid* and will be shipped soon! 🚀

Thank you for completing your payment! 🙏"""

        else:  # full payment
            message = f"""✅ *Payment Successful!*

Hi {customer_name}!

We've received your payment of *₹{amount:,.0f}* for order *{order_number}*.{payment_ref}

Your order is confirmed and we'll start working on it right away! 🎉

Track your order: carboncraft.in/track?order={order_number}"""

        try:
            result = await self.whatsapp.send_text_message(
                to=to_wa_send_number(normalize_phone_for_db(phone)),
                message=message,
                preview_url=True,
            )

            # Save message to inbox
            if db:
                whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                await self._save_outbound_message(
                    db=db,
                    phone=phone,
                    content=message,
                    whatsapp_message_id=whatsapp_msg_id,
                )

            logger.info(
                "Payment confirmation sent",
                order_number=order_number,
                payment_type=payment_type,
                amount=float(amount),
            )
            return True
        except Exception as e:
            logger.error(
                "Failed to send payment confirmation",
                order_number=order_number,
                error=str(e),
            )
            return False

    async def send_shipping_notification(
        self,
        phone: str,
        customer_name: str,
        order_number: str,
        tracking_number: str,
        courier: str = "Delhivery",
        db: Optional[AsyncSession] = None,
    ) -> bool:
        """
        Send shipping notification with tracking details.

        Args:
            phone: Customer phone number
            customer_name: Customer's name
            order_number: Order number
            tracking_number: Courier tracking number
            courier: Courier name (default: Delhivery)
            db: Optional database session to save message to inbox

        Returns:
            True if sent successfully
        """
        tracking_url = f"https://shiprocket.co/tracking/{tracking_number}"

        # Message for inbox display (used for both template and text)
        message = f"""🚚 *Your Order Has Shipped!*

Hi {customer_name}!

Great news! Your order *{order_number}* is on its way! 🎉

📦 *Tracking Details:*
• Courier: {courier}
• Tracking #: {tracking_number}

🔗 *Track your package:*
{tracking_url}

You'll receive delivery updates automatically.

_CarbonCraft - Premium Metal Cards_ ✨"""

        try:
            # Try template message first
            try:
                result = await self.whatsapp.send_tracking_notification(
                    to=to_wa_send_number(normalize_phone_for_db(phone)),
                    customer_name=customer_name,
                    order_number=order_number,
                    tracking_number=tracking_number,
                    tracking_url="https://shiprocket.co/tracking",
                )

                # Save template message to inbox
                if db:
                    whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                    template_content = f"""🚚 Your Order Has Shipped!

Hi {customer_name}!

Your order {order_number} is on its way!

Tracking #: {tracking_number}

[Template: tracking]"""
                    await self._save_outbound_message(
                        db=db,
                        phone=phone,
                        content=template_content,
                        whatsapp_message_id=whatsapp_msg_id,
                    )

                logger.info(
                    "Shipping template notification sent",
                    order_number=order_number,
                )
                return True
            except WhatsAppAPIError as e:
                if e.error_code == 132001:
                    logger.warning("Tracking template not approved, sending text")
                else:
                    logger.warning(f"Template failed: {e.error_code}")

            # Fallback to text message
            result = await self.whatsapp.send_text_message(
                to=to_wa_send_number(normalize_phone_for_db(phone)),
                message=message,
                preview_url=True,
            )

            # Save message to inbox
            if db:
                whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                await self._save_outbound_message(
                    db=db,
                    phone=phone,
                    content=message,
                    whatsapp_message_id=whatsapp_msg_id,
                )

            logger.info(
                "Shipping notification sent",
                order_number=order_number,
                tracking_number=tracking_number,
            )
            return True

        except Exception as e:
            logger.error(
                "Failed to send shipping notification",
                order_number=order_number,
                error=str(e),
            )
            return False

    async def send_status_update(
        self,
        phone: str,
        customer_name: str,
        order_number: str,
        status: str,
        status_message: Optional[str] = None,
        db: Optional[AsyncSession] = None,
    ) -> bool:
        """
        Send order status update notification.

        Args:
            phone: Customer phone number
            customer_name: Customer's name
            order_number: Order number
            status: New status (e.g., "in_production", "quality_check")
            status_message: Optional custom message
            db: Optional database session to save message to inbox

        Returns:
            True if sent successfully
        """
        # Status-specific messages
        status_messages = {
            "confirmed": ("✅ Order Confirmed", "Your order has been confirmed and is in our queue!"),
            "design_pending": ("🎨 Design Review", "We're working on your custom design. You'll receive a preview soon!"),
            "design_approved": ("✅ Design Approved", "Your design has been approved! Moving to production now."),
            "in_production": ("🔧 In Production", "Your premium metal card is being crafted by our artisans!"),
            "quality_check": ("🔍 Quality Check", "Your card is undergoing our rigorous quality inspection."),
            "ready_to_ship": ("📦 Ready to Ship", "Your order is packed and ready for dispatch!"),
            "delivered": ("🎉 Delivered", "Your CarbonCraft metal card has been delivered! Enjoy your premium card."),
        }

        status_lower = status.lower().replace(" ", "_")
        emoji, default_msg = status_messages.get(status_lower, ("📢", f"Status updated to: {status}"))

        message_body = status_message or default_msg

        message = f"""{emoji} *Order Update*

Hi {customer_name}!

Your order *{order_number}* status:

{message_body}

Track anytime: carboncraft.in/track?order={order_number}"""

        try:
            result = await self.whatsapp.send_text_message(
                to=to_wa_send_number(normalize_phone_for_db(phone)),
                message=message,
                preview_url=True,
            )

            # Save message to inbox
            if db:
                whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                await self._save_outbound_message(
                    db=db,
                    phone=phone,
                    content=message,
                    whatsapp_message_id=whatsapp_msg_id,
                )

            logger.info(
                "Status update notification sent",
                order_number=order_number,
                status=status,
            )
            return True
        except Exception as e:
            logger.error(
                "Failed to send status update",
                order_number=order_number,
                status=status,
                error=str(e),
            )
            return False


# Singleton instance
notification_service = NotificationService()
