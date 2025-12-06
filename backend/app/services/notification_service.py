"""
CarbonCraft AI System - Notification Service

Handles sending WhatsApp notifications for order events.
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional

import structlog

from app.integrations.whatsapp_client import WhatsAppClient, WhatsAppAPIError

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

    async def send_order_confirmation(
        self,
        phone: str,
        customer_name: str,
        order_number: str,
        product_name: str,
        amount: Decimal,
        payment_type: str,  # "full", "advance", "cod"
        estimated_delivery: Optional[str] = None,
    ) -> bool:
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

        Returns:
            True if message sent successfully, False otherwise
        """
        # Format the message based on payment type
        if payment_type == "full":
            payment_msg = f"✅ Full payment of ₹{amount:,.0f} received"
            next_step = "We'll start working on your custom metal card right away!"
        elif payment_type == "cod":
            payment_msg = f"💰 Cash on Delivery selected\n   Advance: ₹{amount:,.0f} received"
            next_step = "Remaining amount to be paid at delivery."
        else:  # advance/installment
            payment_msg = f"💰 Advance payment of ₹{amount:,.0f} received"
            next_step = "We'll contact you once design is ready for approval."

        # Build delivery info
        delivery_info = ""
        if estimated_delivery:
            delivery_info = f"\n📅 *Estimated Delivery:* {estimated_delivery}"

        message = f"""🎉 *Order Confirmed!*

Hi {customer_name}! Thank you for ordering from CarbonCraft.

📦 *Order Details:*
• Order Number: *{order_number}*
• Product: {product_name}
{payment_msg}{delivery_info}

*What's Next?*
{next_step}

📱 *Track your order:*
https://carboncraft.in/track?order={order_number}

Questions? Just reply to this message!

_CarbonCraft - Premium Metal Cards_ ✨"""

        try:
            # Try sending template message first (for messages outside 24-hour window)
            try:
                await self._send_order_confirmation_template(
                    phone=phone,
                    customer_name=customer_name,
                    order_number=order_number,
                    amount=amount,
                )
                logger.info(
                    "Order confirmation template sent",
                    order_number=order_number,
                    phone=phone[-4:],
                )
                return True
            except WhatsAppAPIError as e:
                # Template not approved or error - fall back to text message
                if e.error_code == 132001:  # Template not found/approved
                    logger.warning(
                        "Order confirmation template not approved, sending text",
                        order_number=order_number,
                    )
                else:
                    logger.warning(
                        "Template failed, falling back to text",
                        error_code=e.error_code,
                        error=str(e),
                    )

            # Send as regular text message (works if customer messaged within 24 hours)
            await self.whatsapp.send_text_message(
                to=phone,
                message=message,
                preview_url=True,
            )

            logger.info(
                "Order confirmation message sent",
                order_number=order_number,
                phone=phone[-4:],
            )
            return True

        except WhatsAppAPIError as e:
            logger.error(
                "Failed to send order confirmation",
                order_number=order_number,
                phone=phone[-4:],
                error=str(e),
                error_code=e.error_code,
            )
            return False
        except Exception as e:
            logger.error(
                "Unexpected error sending order confirmation",
                order_number=order_number,
                error=str(e),
            )
            return False

    async def _send_order_confirmation_template(
        self,
        phone: str,
        customer_name: str,
        order_number: str,
        amount: Decimal,
    ) -> dict:
        """
        Send order confirmation using WhatsApp template.

        Template name: order_confirmation
        Variables:
        - {{1}}: Customer name
        - {{2}}: Order number
        - {{3}}: Amount paid

        Button: Track Order (dynamic URL)
        """
        components = [
            {
                "type": "body",
                "parameters": [
                    {"type": "text", "text": customer_name},
                    {"type": "text", "text": order_number},
                    {"type": "text", "text": f"₹{amount:,.0f}"},
                ]
            },
            {
                "type": "button",
                "sub_type": "url",
                "index": "0",
                "parameters": [
                    {"type": "text", "text": order_number}
                ]
            }
        ]

        return await self.whatsapp.send_template_message(
            to=phone,
            template_name="order_confirmation",
            language_code="en",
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
            await self.whatsapp.send_text_message(
                to=phone,
                message=message,
                preview_url=True,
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
    ) -> bool:
        """
        Send shipping notification with tracking details.

        Args:
            phone: Customer phone number
            customer_name: Customer's name
            order_number: Order number
            tracking_number: Courier tracking number
            courier: Courier name (default: Delhivery)

        Returns:
            True if sent successfully
        """
        tracking_url = f"https://shiprocket.co/tracking/{tracking_number}"

        try:
            # Try template message first
            try:
                await self.whatsapp.send_tracking_notification(
                    to=phone,
                    customer_name=customer_name,
                    order_number=order_number,
                    tracking_number=tracking_number,
                    tracking_url="https://shiprocket.co/tracking",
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

            await self.whatsapp.send_text_message(
                to=phone,
                message=message,
                preview_url=True,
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
    ) -> bool:
        """
        Send order status update notification.

        Args:
            phone: Customer phone number
            customer_name: Customer's name
            order_number: Order number
            status: New status (e.g., "in_production", "quality_check")
            status_message: Optional custom message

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
            await self.whatsapp.send_text_message(
                to=phone,
                message=message,
                preview_url=True,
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
