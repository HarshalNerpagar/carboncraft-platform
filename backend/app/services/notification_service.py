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

from app.integrations.whatsapp_client import WhatsAppClient, WhatsAppAPIError
from app.models.customer import Customer
from app.models.conversation import Conversation, ConversationStatus, ConversationChannel
from app.models.message import Message, MessageType, SenderType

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
    ) -> Optional[Message]:
        """
        Save an outbound notification message to the database.

        This ensures notification messages appear in the conversation inbox.

        Args:
            db: Database session
            phone: Customer phone number
            content: Message content
            whatsapp_message_id: WhatsApp message ID from send response

        Returns:
            Message if saved, None if customer/conversation not found
        """
        try:
            # Normalize phone number (remove + and spaces)
            clean_phone = phone.replace("+", "").replace(" ", "").replace("-", "")
            # Also try without country code
            phone_without_code = clean_phone[-10:] if len(clean_phone) > 10 else clean_phone

            # Find customer by phone (get most recent if multiple exist)
            result = await db.execute(
                select(Customer).where(
                    (Customer.phone == clean_phone) |
                    (Customer.phone == phone_without_code) |
                    (Customer.phone == f"91{phone_without_code}")
                ).order_by(Customer.created_at.desc()).limit(1)
            )
            customer = result.scalar_one_or_none()

            if not customer:
                logger.warning(
                    "Customer not found for notification message",
                    phone=phone[-4:],
                )
                return None

            # Find or create conversation
            conv_result = await db.execute(
                select(Conversation).where(
                    Conversation.customer_id == customer.id,
                    Conversation.channel == ConversationChannel.WHATSAPP,
                ).order_by(Conversation.started_at.desc()).limit(1)
            )
            conversation = conv_result.scalar_one_or_none()

            if not conversation:
                # Create new conversation
                conversation = Conversation(
                    customer_id=customer.id,
                    channel=ConversationChannel.WHATSAPP,
                    status=ConversationStatus.ACTIVE,
                    ai_handled=True,
                    started_at=datetime.now(timezone.utc),
                )
                db.add(conversation)
                await db.flush()
                logger.info(
                    "Created new conversation for notification",
                    customer_id=str(customer.id),
                )

            # Save the message
            message = Message(
                conversation_id=conversation.id,
                content=content,
                sender_type=SenderType.AGENT,  # System notifications as agent
                message_type=MessageType.TEXT,
                whatsapp_message_id=whatsapp_message_id,
            )
            db.add(message)

            # Update conversation timestamps
            conversation.last_agent_reply_at = datetime.now(timezone.utc)

            await db.commit()

            logger.info(
                "Saved notification message to inbox",
                message_id=str(message.id),
                conversation_id=str(conversation.id),
            )
            return message

        except Exception as e:
            logger.error(
                "Failed to save notification message",
                phone=phone[-4:],
                error=str(e),
            )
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
            db: Optional database session to save message to inbox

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

        # Brand-aware send identity + tracking URL (multi-brand).
        wa = client or self.whatsapp
        track_line = f"\n📱 *Track your order:*\n{track_url}\n" if track_url else ""

        message = f"""🎉 *Order Confirmed!*

Hi {customer_name}! Thank you for ordering from {brand_name}.

📦 *Order Details:*
• Order Number: *{order_number}*
• Product: {product_name}
{payment_msg}{delivery_info}

*What's Next?*
{next_step}
{track_line}
Questions? Just reply to this message!

_{brand_name}_ ✨"""

        # Template message content for inbox display
        template_content = f"""🎉 Order Confirmed!

Hi {customer_name}!

Thank you for your purchase! Your order number is #{order_number}.

We will let you know when your order ships.

[Template: order_confirm]"""

        try:
            # The approved WhatsApp template ("order_confirm") is registered on the
            # CarbonCraft WABA only, so it's used only on the default (CarbonCraft)
            # path. Brand-scoped sends (client passed) go straight to branded text.
            if client is None:
                try:
                    result = await self._send_order_confirmation_template(
                        phone=phone,
                        customer_name=customer_name,
                        order_number=order_number,
                        amount=amount,
                    )
                    # Save template message to inbox if db session provided
                    if db:
                        whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                        await self._save_outbound_message(
                            db=db,
                            phone=phone,
                            content=template_content,
                            whatsapp_message_id=whatsapp_msg_id,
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
            result = await wa.send_text_message(
                to=phone,
                message=message,
                preview_url=True,
            )

            # Save message to inbox if db session provided
            if db:
                whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                await self._save_outbound_message(
                    db=db,
                    phone=phone,
                    content=message,
                    whatsapp_message_id=whatsapp_msg_id,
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

        Template name: order_confirm
        Variables:
        - {{1}}: Customer name (e.g., "Harshal")
        - {{2}}: Order number (e.g., "12345")
        - {{3}}: Additional info or amount

        Button: View order details (dynamic URL)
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
            template_name="order_confirm",
            language_code="en_US",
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
                to=phone,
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
                    to=phone,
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
                to=phone,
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
                to=phone,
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
