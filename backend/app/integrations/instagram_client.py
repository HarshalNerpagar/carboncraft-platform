"""
CarbonCraft AI System - Instagram Messaging API Client

Sends Instagram Direct Messages via Meta's Graph API. Mirrors WhatsAppClient so
the inbox treats both channels uniformly. Each client is bound to one connected
Instagram account (channel) — its account id + access token.

The exact host/payload flavor (Graph API vs graph.instagram.com) depends on how
the Instagram account is connected in Meta; the base URL is configurable
(settings.instagram_api_base) and confirmed against the real account at wiring time.
"""

from typing import Any, Dict, List, Optional

import httpx
from app.integrations.http_pool import pooled_client
import structlog

from app.core.config import settings

logger = structlog.get_logger(__name__)

# Default Graph API base for Instagram messaging (overridable via settings).
# Our accounts are connected with Instagram Login (IGAA tokens), which only
# graph.instagram.com accepts; graph.facebook.com answers "Cannot parse access token".
DEFAULT_INSTAGRAM_API_BASE = "https://graph.instagram.com/v21.0"

# Some calls carry the token in the query string; keep it out of httpx's request log.
from app.core.log_redaction import install as _install_log_redaction  # noqa: E402
_install_log_redaction()


class InstagramAPIError(Exception):
    """Custom exception for Instagram API errors."""

    def __init__(self, message: str, error_code: Optional[int] = None, details: Optional[dict] = None):
        self.message = message
        self.error_code = error_code
        self.details = details or {}
        super().__init__(self.message)


class InstagramClient:
    """
    Client for the Instagram messaging API, bound to one connected account.

    ig_account_id is the Instagram business account id (the webhook recipient id
    and the send target). access_token is that account's token.
    """

    def __init__(
        self,
        ig_account_id: Optional[str] = None,
        access_token: Optional[str] = None,
    ):
        self.ig_account_id = ig_account_id or settings.instagram_page_id
        self.access_token = access_token or settings.instagram_access_token
        base = getattr(settings, "instagram_api_base", "") or DEFAULT_INSTAGRAM_API_BASE
        self.api_base = base.rstrip("/")

        if not self.access_token:
            logger.warning("Instagram access token not configured")
        if not self.ig_account_id:
            logger.warning("Instagram account id not configured")

    def _get_headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    async def _handle_response(self, response: httpx.Response) -> Dict[str, Any]:
        try:
            data = response.json()
        except Exception:
            data = {"raw": response.text}

        if response.status_code >= 400:
            err = (data or {}).get("error", {}) if isinstance(data, dict) else {}
            raise InstagramAPIError(
                message=err.get("message", f"Instagram API error {response.status_code}"),
                error_code=err.get("code"),
                details=data if isinstance(data, dict) else {},
            )
        return data

    async def get_user_profile(self, igsid: str) -> Optional[Dict[str, Any]]:
        """
        Fetch a messaging user's public profile (name, username, profile_pic) by IGSID.

        Best-effort: returns None on any failure so message processing never breaks.
        Uses the access_token as a query param (most reliable for graph.instagram.com GETs).
        profile_pic is a short-lived CDN URL — callers should download + cache it.
        """
        if not igsid or not self.access_token:
            return None
        try:
            async with pooled_client(timeout=15.0) as client:
                response = await client.get(
                    f"{self.api_base}/{igsid}",
                    params={"fields": "name,username,profile_pic", "access_token": self.access_token},
                )
            if response.status_code >= 400:
                logger.warning(
                    "Instagram profile lookup failed",
                    igsid=igsid[-6:],
                    status=response.status_code,
                    body=response.text[:200],
                )
                return None
            return response.json()
        except Exception as e:
            logger.warning("Instagram profile lookup error", igsid=igsid[-6:], error=str(e))
            return None

    async def download_media(self, url: str) -> Optional[bytes]:
        """
        Download inbound media bytes from an Instagram CDN URL (best-effort).
        IG attachment URLs are usually pre-signed; we try without auth, then with
        the token as a fallback. Returns None on failure.
        """
        if not url:
            return None
        for headers in ({}, self._get_headers()):
            try:
                async with pooled_client(timeout=30.0, follow_redirects=True) as client:
                    r = await client.get(url, headers=headers)
                if r.status_code < 400 and r.content:
                    return r.content
            except Exception as e:
                logger.warning("Instagram media download error", error=str(e))
        return None

    async def send_media(
        self,
        to_igsid: str,
        media_type: str,
        media_url: str,
        caption: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send a media attachment (image/video/audio) to an Instagram user.

        Instagram fetches the attachment from a PUBLICLY accessible URL. Types other
        than image/video/audio (e.g. documents) aren't supported as IG attachments,
        so we fall back to sending the URL as a text link. An optional caption is
        sent as a separate follow-up text (IG can't combine text + attachment).
        """
        ig_type = media_type if media_type in ("image", "video", "audio") else None

        # Try a native attachment for supported types.
        if ig_type is not None:
            payload = {
                "recipient": {"id": to_igsid},
                "message": {"attachment": {"type": ig_type, "payload": {"url": media_url}}},
            }
            try:
                async with pooled_client(timeout=60.0) as client:
                    response = await client.post(
                        f"{self.api_base}/me/messages",
                        headers=self._get_headers(),
                        json=payload,
                    )
                result = await self._handle_response(response)
                if caption:
                    try:
                        await self.send_text_message(to_igsid, caption)
                    except Exception as e:
                        logger.warning("Instagram caption send failed", error=str(e))
                logger.info("Instagram media sent", to=to_igsid[-6:] if to_igsid else None, type=ig_type)
                return result
            except InstagramAPIError as e:
                # Native attachments require App Review approval of instagram_manage_messages;
                # until then Meta returns "failed to import attachment". Degrade gracefully
                # to a link so the customer still receives the media.
                logger.warning(
                    "Instagram native attachment rejected; falling back to a link",
                    error=str(e), type=ig_type,
                )

        label = caption or "Here's a file for you:"
        return await self.send_text_message(to_igsid, f"{label}\n{media_url}")

    async def send_text_message(
        self,
        to_igsid: str,
        message: str,
    ) -> Dict[str, Any]:
        """
        Send a text DM to an Instagram user (by IGSID).

        Uses messaging_type RESPONSE (valid within the standard messaging window).
        For human-agent replies outside the window, Instagram supports the
        HUMAN_AGENT tag (7-day window) — added later if needed.

        NOTE: The Instagram API with Instagram Login (graph.instagram.com) does NOT
        support native quoted/threaded replies (no `reply_to` on /me/messages — it
        returns "Invalid keys reply_to"). To show reply context, callers prepend a
        short text quote to `message` instead.
        """
        payload = {
            "recipient": {"id": to_igsid},
            "message": {"text": message},
            "messaging_type": "RESPONSE",
        }
        # Instagram Login flow: send via /me/messages — the token identifies the
        # account, avoiding any account-id ambiguity.
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.api_base}/me/messages",
                headers=self._get_headers(),
                json=payload,
            )
        result = await self._handle_response(response)
        message_id = result.get("message_id") or result.get("mid")
        logger.info("Instagram message sent", to=to_igsid[-6:] if to_igsid else None, message_id=message_id)
        return result

    async def send_generic_template(
        self,
        to_igsid: str,
        elements: List[Dict[str, Any]],
        image_aspect_ratio: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send a generic-template carousel (swipeable cards) to an Instagram user.

        Each element is a card dict: {title, subtitle?, image_url?, default_action?,
        buttons?}. Instagram renders up to 10 cards, each with up to 3 buttons.
        image_url must be a PUBLIC https URL Meta can fetch (JPG/PNG — webp is
        unreliable). Uses messaging_type RESPONSE (valid within the 24h window).

        image_aspect_ratio: "square" or "horizontal" (Meta default 1.91:1). The IG
        app crops the card image toward square, so "square" + square images shows
        the full image without cropping.

        Unlike send_media there is NO link fallback: a failure raises so the agent
        sees it (a carousel can't be meaningfully degraded to plain text).
        """
        template_payload: Dict[str, Any] = {"template_type": "generic", "elements": elements}
        if image_aspect_ratio:
            template_payload["image_aspect_ratio"] = image_aspect_ratio
        payload = {
            "recipient": {"id": to_igsid},
            "message": {
                "attachment": {
                    "type": "template",
                    "payload": template_payload,
                }
            },
            "messaging_type": "RESPONSE",
        }
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.api_base}/me/messages",
                headers=self._get_headers(),
                json=payload,
            )
        result = await self._handle_response(response)
        message_id = result.get("message_id") or result.get("mid")
        logger.info(
            "Instagram catalogue sent",
            to=to_igsid[-6:] if to_igsid else None,
            message_id=message_id,
            cards=len(elements),
        )
        return result

    async def send_private_reply(self, comment_id: str, message: str,
                                 buttons: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """
        Send ONE private reply (a DM) to the author of a comment on our media.

        Meta allows exactly one per comment, within 7 days of it. It lands in the
        person's Requests folder if they don't follow us, and does NOT open the
        24h window: their reply, or a tap on a postback button, does. With
        `buttons` it is sent as a button template (text above 1-3 buttons).
        """
        if buttons:
            message_obj = {"attachment": {"type": "template", "payload": {
                "template_type": "button", "text": message, "buttons": buttons}}}
        else:
            message_obj = {"text": message}
        payload = {"recipient": {"comment_id": comment_id}, "message": message_obj}
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(f"{self.api_base}/me/messages", headers=self._get_headers(), json=payload)
        result = await self._handle_response(response)
        logger.info("Instagram private reply sent", message_id=result.get("message_id") or result.get("mid"))
        return result

    async def send_button_template(self, to_igsid: str, text: str, buttons: List[Dict[str, Any]]) -> Dict[str, Any]:
        """In-window DM: up to 640 chars of text with 1-3 web_url/postback buttons."""
        payload = {
            "recipient": {"id": to_igsid},
            "message": {"attachment": {"type": "template", "payload": {
                "template_type": "button", "text": text, "buttons": buttons}}},
            "messaging_type": "RESPONSE",
        }
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(f"{self.api_base}/me/messages", headers=self._get_headers(), json=payload)
        result = await self._handle_response(response)
        logger.info("Instagram button message sent", to=to_igsid[-6:] if to_igsid else None,
                    message_id=result.get("message_id") or result.get("mid"))
        return result

    async def send_generic_template(self, to_igsid: str, elements: List[Dict[str, Any]]) -> Dict[str, Any]:
        """In-window DM: a card (image, title, subtitle) with up to 3 buttons."""
        payload = {
            "recipient": {"id": to_igsid},
            "message": {"attachment": {"type": "template", "payload": {
                "template_type": "generic", "elements": elements}}},
            "messaging_type": "RESPONSE",
        }
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(f"{self.api_base}/me/messages", headers=self._get_headers(), json=payload)
        result = await self._handle_response(response)
        logger.info("Instagram card message sent", to=to_igsid[-6:] if to_igsid else None,
                    message_id=result.get("message_id") or result.get("mid"))
        return result

    # ------------------------------------------------------------------
    # Comment moderation (Comment Sentinel)
    #
    # Requires the instagram_business_manage_comments permission. All operate on
    # the account's OWN media. The access_token is passed as a query param (proven
    # reliable for graph.instagram.com, matching get_user_profile) rather than via
    # the Bearer header. Reads + hide + delete + reply were verified live.
    # ------------------------------------------------------------------

    async def list_media(
        self,
        limit: int = 50,
        after: Optional[str] = None,
    ) -> Dict[str, Any]:
        """List the account's recent media (reels/posts) with comment counts."""
        params: Dict[str, Any] = {
            "fields": "id,caption,media_type,comments_count,like_count,timestamp,permalink",
            "limit": limit,
            "access_token": self.access_token,
        }
        if after:
            params["after"] = after
        async with pooled_client(timeout=30.0) as client:
            response = await client.get(f"{self.api_base}/me/media", params=params)
        return await self._handle_response(response)

    async def list_comments(
        self,
        media_id: str,
        limit: int = 50,
        after: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        List comments on a media object (with one page of replies expanded).

        The commenter IGSID (from.id) is the reliable identity key; username is
        best-effort and often empty on the Instagram Login API.
        """
        params: Dict[str, Any] = {
            "fields": (
                "id,text,timestamp,like_count,hidden,from{id,username},"
                "replies{id,text,timestamp,like_count,hidden,from{id,username}}"
            ),
            "limit": limit,
            "access_token": self.access_token,
        }
        if after:
            params["after"] = after
        async with pooled_client(timeout=30.0) as client:
            response = await client.get(f"{self.api_base}/{media_id}/comments", params=params)
        return await self._handle_response(response)

    async def delete_comment(self, comment_id: str) -> Dict[str, Any]:
        """Permanently delete a comment on the account's own media."""
        async with pooled_client(timeout=30.0) as client:
            response = await client.delete(
                f"{self.api_base}/{comment_id}",
                params={"access_token": self.access_token},
            )
        result = await self._handle_response(response)
        logger.info("Instagram comment deleted", comment_id=comment_id)
        return result

    async def hide_comment(self, comment_id: str, hide: bool = True) -> Dict[str, Any]:
        """Hide (or unhide) a comment — reversible; the author is not notified."""
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.api_base}/{comment_id}",
                params={"hide": "true" if hide else "false", "access_token": self.access_token},
            )
        result = await self._handle_response(response)
        logger.info("Instagram comment hidden", comment_id=comment_id, hide=hide)
        return result

    async def reply_to_comment(self, comment_id: str, message: str) -> Dict[str, Any]:
        """Post a public reply under a comment (e.g. redirect a lead to WhatsApp)."""
        async with pooled_client(timeout=30.0) as client:
            response = await client.post(
                f"{self.api_base}/{comment_id}/replies",
                params={"message": message, "access_token": self.access_token},
            )
        result = await self._handle_response(response)
        logger.info("Instagram comment reply posted", parent_comment_id=comment_id)
        return result


def instagram_client_for(channel) -> "InstagramClient":
    """
    Build an Instagram client bound to a connected account (Channel).

    For Instagram channels, channel.phone_number_id holds the IG account id and
    channel.access_token holds the IG token (Phase 1 Channel registry, reused).
    """
    return InstagramClient(
        ig_account_id=channel.phone_number_id,
        access_token=channel.access_token,
    )
