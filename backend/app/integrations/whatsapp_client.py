"""
CarbonCraft AI System - WhatsApp Cloud API Client

Handles sending messages via Meta's WhatsApp Cloud API.
"""

from typing import Any, Dict, List, Optional

import httpx
from app.integrations.http_pool import pooled_client
import structlog
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings
from app.utils.phone import normalize_whatsapp_id

logger = structlog.get_logger(__name__)

# Meta WhatsApp Cloud API base URL
WHATSAPP_API_BASE = "https://graph.facebook.com/v18.0"


class WhatsAppAPIError(Exception):
    """Custom exception for WhatsApp API errors."""

    def __init__(self, message: str, error_code: Optional[int] = None, details: Optional[dict] = None):
        self.message = message
        self.error_code = error_code
        self.details = details or {}
        super().__init__(self.message)


class WhatsAppClient:
    """
    Client for WhatsApp Cloud API.

    Handles sending text messages, templates, images, and marking messages as read.
    Includes retry logic with exponential backoff for transient failures.
    """

    def __init__(
        self,
        phone_number_id: Optional[str] = None,
        access_token: Optional[str] = None,
    ):
        """
        Initialize a WhatsApp client bound to a specific sending identity.

        For multi-brand support, pass the connected account's phone_number_id and
        access_token (see whatsapp_client_for). When omitted, falls back to the
        shared settings values — preserving the single-number behaviour for callers
        that don't carry a brand/channel context (e.g. order notifications).
        """
        self.access_token = access_token or settings.whatsapp_token
        self.phone_number_id = phone_number_id or settings.whatsapp_phone_number_id
        self.base_url = f"{WHATSAPP_API_BASE}/{self.phone_number_id}"

        if not self.access_token:
            logger.warning("WhatsApp access token not configured")
        if not self.phone_number_id:
            logger.warning("WhatsApp phone number ID not configured")

    def _get_headers(self) -> Dict[str, str]:
        """Get authorization headers for API requests."""
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    async def _handle_response(self, response: httpx.Response) -> Dict[str, Any]:
        """
        Handle API response and raise appropriate errors.

        Args:
            response: httpx Response object

        Returns:
            Parsed JSON response

        Raises:
            WhatsAppAPIError: If the API returns an error
        """
        try:
            data = response.json()
        except Exception:
            data = {"raw_text": response.text}

        if response.status_code >= 400:
            error_info = data.get("error", {})
            error_message = error_info.get("message", f"HTTP {response.status_code}")
            error_code = error_info.get("code")

            logger.error(
                "WhatsApp API error",
                status_code=response.status_code,
                error_code=error_code,
                error_message=error_message,
                details=error_info,
            )

            raise WhatsAppAPIError(
                message=error_message,
                error_code=error_code,
                details=error_info,
            )

        return data

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        before_sleep=lambda retry_state: logger.warning(
            "Retrying WhatsApp API call",
            attempt=retry_state.attempt_number,
        ),
    )
    async def send_text_message(
        self,
        to: str,
        message: str,
        preview_url: bool = False,
        reply_to_whatsapp_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send a text message to a WhatsApp user.

        Args:
            to: Recipient phone number (with country code, no +)
            message: Text message to send
            preview_url: Whether to show URL previews
            reply_to_whatsapp_id: WhatsApp message ID to reply to (for threading)

        Returns:
            API response with message ID

        Raises:
            WhatsAppAPIError: If sending fails
        """
        # Ensure phone number format (remove + if present)
        to = normalize_whatsapp_id(to)[1:]

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {
                "preview_url": preview_url,
                "body": message,
            },
        }

        # Add context for reply-to-message threading
        if reply_to_whatsapp_id:
            payload["context"] = {
                "message_id": reply_to_whatsapp_id,
            }

        logger.info(
            "Sending WhatsApp text message",
            to=to,
            message_preview=message[:50] + "..." if len(message) > 50 else message,
            reply_to=reply_to_whatsapp_id,
        )

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)

        message_id = result.get("messages", [{}])[0].get("id")
        logger.info(
            "WhatsApp message sent successfully",
            to=to,
            message_id=message_id,
        )

        return result

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def send_template_message(
        self,
        to: str,
        template_name: str,
        language_code: str = "en",
        components: Optional[List[Dict]] = None,
    ) -> Dict[str, Any]:
        """
        Send a template message to a WhatsApp user.

        Template messages are pre-approved message formats required for
        initiating conversations outside the 24-hour window.

        Args:
            to: Recipient phone number
            template_name: Name of the approved template
            language_code: Template language code
            components: Template components (header, body, buttons)

        Returns:
            API response with message ID
        """
        to = normalize_whatsapp_id(to)[1:]

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
            },
        }

        if components:
            payload["template"]["components"] = components

        logger.info(
            "Sending WhatsApp template message",
            to=to,
            template=template_name,
        )

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)

        message_id = result.get("messages", [{}])[0].get("id")
        logger.info(
            "WhatsApp template message sent",
            to=to,
            template=template_name,
            message_id=message_id,
        )

        return result

    async def send_greeting_template(
        self,
        to: str,
    ) -> Dict[str, Any]:
        """
        Send greeting message to first-time customers.

        Uses regular message (image + caption) instead of template to reduce costs.
        Content:
        - Image: CarbonCraft gold card
        - Caption: Welcome message with trust signals and website link

        Args:
            to: Customer phone number

        Returns:
            API response with message ID
        """
        import os

        logger.info(
            "Sending greeting message to first-time customer",
            to=to,
        )

        # Paths to greeting assets
        assets_dir = os.path.join(
            os.path.dirname(__file__),
            "..",
            "assets",
            "templates"
        )
        image_path = os.path.join(assets_dir, "greeting_header.png")
        message_path = os.path.join(assets_dir, "greeting_message.txt")

        # Read greeting message text
        try:
            with open(message_path, "r", encoding="utf-8") as f:
                greeting_text = f.read().strip()
        except FileNotFoundError:
            logger.warning("Greeting message text not found, using default")
            greeting_text = (
                "🇮🇳 *India's #1 Metal Card Customization Brand*\n\n"
                "Namaste 🙏 Welcome to CarbonCraft\n\n"
                "_✅ Govt Registered & GST Verified_\n"
                "_✅ Uses Patented Technology & Premium Machinery_\n"
                "_✅ 100% Legal – We don't clone, we Customize!_\n"
                "_✅ Trusted by 6000+ Happy Clients Across India_\n\n"
                "*Checkout Designs ⬇️*\n"
                "https://carboncraft.in\n\n"
                "_🚚 Free Delivery Pan India_"
            )

        # Upload and send image with caption
        try:
            with open(image_path, "rb") as f:
                image_content = f.read()

            media_id = await self.upload_media(
                file_content=image_content,
                mime_type="image/png",
                filename="carboncraft_greeting.png"
            )

            if media_id:
                logger.info("Greeting image uploaded", media_id=media_id)
                result = await self.send_media_by_id(
                    to=to,
                    media_id=media_id,
                    media_type="image",
                    caption=greeting_text
                )
                logger.info(
                    "Greeting message sent successfully",
                    to=to,
                    message_id=result.get("messages", [{}])[0].get("id"),
                )
                return result
            else:
                logger.warning("Failed to upload greeting image, sending text only")
                return await self.send_text_message(to=to, message=greeting_text, preview_url=True)

        except FileNotFoundError:
            logger.warning("Greeting image not found, sending text only", path=image_path)
            return await self.send_text_message(to=to, message=greeting_text, preview_url=True)
        except Exception as e:
            logger.error("Error sending greeting message", error=str(e))
            # Fallback to text-only message
            return await self.send_text_message(to=to, message=greeting_text, preview_url=True)

    async def send_tracking_notification(
        self,
        to: str,
        customer_name: str,
        order_number: str,
        tracking_number: str,
        tracking_url: str = "https://shiprocket.co/tracking",
    ) -> Dict[str, Any]:
        """
        Send order tracking notification using the 'tracking' template.

        Template: tracking
        Variables:
        - {{1}}: Customer name
        - {{2}}: Order number
        - {{3}}: Tracking number
        - Button URL: tracking_url/{{1}} (dynamic tracking link)

        Args:
            to: Customer phone number
            customer_name: Customer's name for personalization
            order_number: Order ID (e.g., #CC-2512-0001)
            tracking_number: Courier tracking number
            tracking_url: Base tracking URL (default: shiprocket)

        Returns:
            API response with message ID
        """
        # Build template components
        components = [
            {
                "type": "body",
                "parameters": [
                    {"type": "text", "text": customer_name},
                    {"type": "text", "text": order_number},
                    {"type": "text", "text": tracking_number},
                ]
            },
            {
                "type": "button",
                "sub_type": "url",
                "index": "0",
                "parameters": [
                    {"type": "text", "text": tracking_number}
                ]
            }
        ]

        logger.info(
            "Sending tracking notification",
            to=to,
            order_number=order_number,
            tracking_number=tracking_number,
        )

        return await self.send_template_message(
            to=to,
            template_name="tracking",
            language_code="en",  # Template is in English (US) but API uses "en"
            components=components,
        )

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def send_image(
        self,
        to: str,
        image_url: str,
        caption: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send an image message to a WhatsApp user.

        Args:
            to: Recipient phone number
            image_url: Public URL of the image
            caption: Optional image caption

        Returns:
            API response with message ID
        """
        to = normalize_whatsapp_id(to)[1:]

        image_payload: Dict[str, Any] = {"link": image_url}
        if caption:
            image_payload["caption"] = caption

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "image",
            "image": image_payload,
        }

        logger.info(
            "Sending WhatsApp image",
            to=to,
            image_url=image_url[:50] + "..." if len(image_url) > 50 else image_url,
        )

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)

        message_id = result.get("messages", [{}])[0].get("id")
        logger.info(
            "WhatsApp image sent",
            to=to,
            message_id=message_id,
        )

        return result

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def send_document(
        self,
        to: str,
        document_url: str,
        filename: str,
        caption: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send a document to a WhatsApp user.

        Args:
            to: Recipient phone number
            document_url: Public URL of the document
            filename: Display filename
            caption: Optional document caption

        Returns:
            API response with message ID
        """
        to = normalize_whatsapp_id(to)[1:]

        document_payload: Dict[str, Any] = {
            "link": document_url,
            "filename": filename,
        }
        if caption:
            document_payload["caption"] = caption

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "document",
            "document": document_payload,
        }

        logger.info("Sending WhatsApp document", to=to, filename=filename)

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)

        message_id = result.get("messages", [{}])[0].get("id")
        logger.info("WhatsApp document sent", to=to, message_id=message_id)

        return result

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def send_reaction(
        self,
        to: str,
        message_id: str,
        emoji: str,
    ) -> Dict[str, Any]:
        """
        Send a reaction emoji to a message.

        Args:
            to: Recipient phone number
            message_id: The message ID to react to
            emoji: The emoji to react with (e.g., "⏳", "👍", "✅")

        Returns:
            API response
        """
        to = normalize_whatsapp_id(to)[1:]

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "reaction",
            "reaction": {
                "message_id": message_id,
                "emoji": emoji,
            },
        }

        logger.debug("Sending reaction", to=to, message_id=message_id, emoji=emoji)

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)
        logger.debug("Reaction sent", to=to, message_id=message_id)
        return result

    async def remove_reaction(
        self,
        to: str,
        message_id: str,
    ) -> Dict[str, Any]:
        """
        Remove a reaction from a message by sending empty emoji.

        Args:
            to: Recipient phone number
            message_id: The message ID to remove reaction from

        Returns:
            API response
        """
        to = normalize_whatsapp_id(to)[1:]

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "reaction",
            "reaction": {
                "message_id": message_id,
                "emoji": "",  # Empty emoji removes the reaction
            },
        }

        logger.debug("Removing reaction", to=to, message_id=message_id)

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)
        logger.debug("Reaction removed", to=to, message_id=message_id)
        return result

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def mark_as_read(self, message_id: str) -> bool:
        """
        Mark a message as read.

        Args:
            message_id: WhatsApp message ID to mark as read

        Returns:
            True if successful
        """
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": message_id,
        }

        logger.debug("Marking message as read", message_id=message_id)

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        try:
            await self._handle_response(response)
            logger.debug("Message marked as read", message_id=message_id)
            return True
        except WhatsAppAPIError as e:
            logger.warning(
                "Failed to mark message as read",
                message_id=message_id,
                error=str(e),
            )
            return False

    async def send_typing_indicator(
        self,
        whatsapp_message_id: str,
    ) -> bool:
        """
        Send typing indicator to customer and mark message as read.

        Shows "typing..." animation for up to 25 seconds or until
        a response is sent. Also marks the message as read (blue checkmarks).

        Uses the official Meta WhatsApp Cloud API typing_indicator feature.

        Args:
            whatsapp_message_id: The WhatsApp message ID we're responding to

        Returns:
            True if successful, False otherwise
        """
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": whatsapp_message_id,
            "typing_indicator": {"type": "text"},
        }

        logger.debug(
            "Sending typing indicator",
            message_id=whatsapp_message_id[:20] if whatsapp_message_id else None,
        )

        try:
            async with pooled_client(timeout=10.0) as client:
                response = await client.post(
                    f"{self.base_url}/messages",
                    headers=self._get_headers(),
                    json=payload,
                )

            await self._handle_response(response)
            logger.debug(
                "Typing indicator sent",
                message_id=whatsapp_message_id[:20] if whatsapp_message_id else None,
            )
            return True
        except WhatsAppAPIError as e:
            # Non-critical - don't fail if typing indicator fails
            logger.warning(
                "Failed to send typing indicator",
                message_id=whatsapp_message_id[:20] if whatsapp_message_id else None,
                error=str(e),
            )
            return False
        except Exception as e:
            # Catch any unexpected errors - typing indicator is non-critical
            logger.warning(
                "Unexpected error sending typing indicator",
                message_id=whatsapp_message_id[:20] if whatsapp_message_id else None,
                error=str(e),
            )
            return False

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def get_media_url(self, media_id: str) -> Optional[str]:
        """
        Get the download URL for a media file.

        WhatsApp media URLs are temporary and expire after a certain time.
        The URL must be fetched first, then the actual media can be downloaded.

        Args:
            media_id: WhatsApp media ID

        Returns:
            Media URL if successful, None otherwise
        """
        logger.info("Fetching media URL", media_id=media_id)

        async with pooled_client(timeout=30.0) as client:
            response = await client.get(
                f"{WHATSAPP_API_BASE}/{media_id}",
                headers=self._get_headers(),
            )

        try:
            data = await self._handle_response(response)
            media_url = data.get("url")
            logger.info("Media URL retrieved", media_id=media_id, url=media_url[:50] if media_url else None)
            return media_url
        except WhatsAppAPIError as e:
            logger.error("Failed to get media URL", media_id=media_id, error=str(e))
            return None

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def download_media(self, media_url: str) -> Optional[bytes]:
        """
        Download media from WhatsApp's CDN.

        Args:
            media_url: The media URL from get_media_url()

        Returns:
            Media bytes if successful, None otherwise
        """
        logger.info("Downloading media", url=media_url[:50] if media_url else None)

        async with pooled_client(timeout=30.0) as client:
            response = await client.get(
                media_url,
                headers={"Authorization": f"Bearer {self.access_token}"},
            )

        if response.status_code == 200:
            logger.info("Media downloaded", size=len(response.content))
            return response.content
        elif response.status_code >= 500 or response.status_code == 429:
            # Server error or rate limit — retry
            raise httpx.HTTPStatusError(
                f"Media download failed with status {response.status_code}",
                request=response.request,
                response=response,
            )
        else:
            # Client error (4xx) — permanent failure, don't retry
            logger.error("Media download failed permanently", status=response.status_code)
            return None

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def upload_media(
        self,
        file_content: bytes,
        mime_type: str,
        filename: str,
    ) -> Optional[str]:
        """
        Upload media to WhatsApp's servers.

        Args:
            file_content: The file content as bytes
            mime_type: MIME type of the file (e.g., 'image/jpeg', 'application/pdf')
            filename: Original filename

        Returns:
            Media ID if successful, None otherwise
        """
        logger.info("Uploading media to WhatsApp", filename=filename, mime_type=mime_type, size=len(file_content))

        # Prepare multipart form data
        files = {
            'file': (filename, file_content, mime_type),
        }
        data = {
            'messaging_product': 'whatsapp',
            'type': mime_type,
        }

        async with pooled_client(timeout=60.0) as client:
            response = await client.post(
                f"{self.base_url}/media",
                headers={"Authorization": f"Bearer {self.access_token}"},
                files=files,
                data=data,
            )

            # Read response body once and store it
            response_body = response.text

            # Log raw response for debugging
            logger.info(
                "Media upload response",
                status_code=response.status_code,
                response_text=response_body[:500] if response_body else "empty",
            )

            try:
                # Parse response
                if response.status_code >= 400:
                    try:
                        error_data = response.json()
                    except Exception:
                        error_data = {"raw_text": response_body}

                    error_info = error_data.get("error", {})
                    error_message = error_info.get("message", f"HTTP {response.status_code}")
                    error_code = error_info.get("code")

                    logger.error(
                        "WhatsApp media upload failed",
                        status_code=response.status_code,
                        error_code=error_code,
                        error_message=error_message,
                        response_body=response_body[:500] if response_body else "empty",
                    )

                    raise WhatsAppAPIError(
                        message=error_message,
                        error_code=error_code,
                        details=error_info,
                    )

                # Success - parse JSON
                try:
                    result = response.json()
                except Exception:
                    logger.error("Failed to parse WhatsApp response as JSON", response_body=response_body)
                    raise WhatsAppAPIError(message="Invalid JSON response from WhatsApp")

                media_id = result.get("id")
                logger.info("Media uploaded successfully", media_id=media_id)
                return media_id

            except WhatsAppAPIError:
                raise
            except Exception as e:
                logger.error(
                    "Unexpected error in media upload",
                    error=str(e),
                    response_body=response_body[:500] if response_body else "empty",
                )
                raise WhatsAppAPIError(message=f"Unexpected error: {str(e)}")

    async def send_media_by_id(
        self,
        to: str,
        media_id: str,
        media_type: str,
        caption: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send a media message using a media ID (from upload_media).

        Args:
            to: Recipient phone number
            media_id: WhatsApp media ID from upload
            media_type: Type of media ('image', 'document', 'audio', 'video')
            caption: Optional caption for the media
            filename: Required for documents - display filename

        Returns:
            API response with message ID
        """
        to = normalize_whatsapp_id(to)[1:]

        media_payload: Dict[str, Any] = {"id": media_id}
        if caption:
            media_payload["caption"] = caption
        if filename and media_type == "document":
            media_payload["filename"] = filename

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": media_type,
            media_type: media_payload,
        }

        logger.info(f"Sending WhatsApp {media_type}", to=to, media_id=media_id)

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)

        message_id = result.get("messages", [{}])[0].get("id")
        logger.info(f"WhatsApp {media_type} sent", to=to, message_id=message_id)

        return result

    async def send_interactive_buttons(
        self,
        to: str,
        body_text: str,
        buttons: List[Dict[str, str]],
        header_text: Optional[str] = None,
        footer_text: Optional[str] = None,
        header_image_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send an interactive message with buttons.

        Args:
            to: Recipient phone number
            body_text: Main message body
            buttons: List of buttons (max 3), each with 'id' and 'title'
            header_text: Optional header text
            footer_text: Optional footer text
            header_image_id: Optional uploaded media id shown as an image header

        Returns:
            API response with message ID
        """
        to = normalize_whatsapp_id(to)[1:]

        interactive_payload: Dict[str, Any] = {
            "type": "button",
            "body": {"text": body_text},
            "action": {
                "buttons": [
                    {"type": "reply", "reply": {"id": btn["id"], "title": btn["title"]}}
                    for btn in buttons[:3]  # Max 3 buttons
                ]
            },
        }

        if header_text:
            interactive_payload["header"] = {"type": "text", "text": header_text}
        if header_image_id:
            interactive_payload["header"] = {"type": "image", "image": {"id": header_image_id}}
        if footer_text:
            interactive_payload["footer"] = {"text": footer_text}

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "interactive",
            "interactive": interactive_payload,
        }

        logger.info("Sending WhatsApp interactive buttons", to=to)

        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )

        result = await self._handle_response(response)

        message_id = result.get("messages", [{}])[0].get("id")
        logger.info("WhatsApp interactive message sent", to=to, message_id=message_id)

        return result

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def send_cta_url(
        self,
        to: str,
        body_text: str,
        button_text: str,
        url: str,
        header_image_url: Optional[str] = None,
        footer_text: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compatibility sender with transport retries for existing callers."""
        return await self.send_cta_url_once(
            to=to, body_text=body_text, button_text=button_text, url=url,
            header_image_url=header_image_url, footer_text=footer_text,
        )

    async def send_cta_url_once(
        self,
        to: str,
        body_text: str,
        button_text: str,
        url: str,
        header_image_url: Optional[str] = None,
        footer_text: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send an interactive CTA-URL message: body text + a button that opens a URL, with
        an optional image header. FREE as a service message within the 24h window (no
        template, no per-message charge). button_text <= 20 chars.
        """
        to = normalize_whatsapp_id(to)[1:]
        interactive: Dict[str, Any] = {
            "type": "cta_url",
            "body": {"text": body_text},
            "action": {"name": "cta_url", "parameters": {"display_text": button_text, "url": url}},
        }
        if header_image_url:
            interactive["header"] = {"type": "image", "image": {"link": header_image_url}}
        if footer_text:
            interactive["footer"] = {"text": footer_text}

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "interactive",
            "interactive": interactive,
        }

        logger.info("Sending WhatsApp CTA-URL", to=to, url=url[:60])
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._get_headers(),
                json=payload,
            )
        result = await self._handle_response(response)
        message_id = result.get("messages", [{}])[0].get("id")
        logger.info("WhatsApp CTA-URL sent", to=to, message_id=message_id)
        return result


# Singleton instance for easy import (bound to the shared/primary number).
# Use whatsapp_client_for(channel) for brand-correct outbound sending.
whatsapp_client = WhatsAppClient()


def whatsapp_client_for(channel) -> "WhatsAppClient":
    """
    Build a WhatsApp client bound to a specific connected account (Channel).

    This is the outbound-identity lock: replies go out from the SAME number the
    customer messaged, so an agent can never reply to one brand's customer from
    another brand's number. The channel's access_token overrides the shared token
    when set; otherwise the shared settings token is used.
    """
    return WhatsAppClient(
        phone_number_id=channel.phone_number_id,
        access_token=channel.access_token,
    )
