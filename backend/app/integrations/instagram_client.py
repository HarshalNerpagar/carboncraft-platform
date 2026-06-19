"""
CarbonCraft AI System - Instagram Messaging API Client

Sends Instagram Direct Messages via Meta's Graph API. Mirrors WhatsAppClient so
the inbox treats both channels uniformly. Each client is bound to one connected
Instagram account (channel) — its account id + access token.

The exact host/payload flavor (Graph API vs graph.instagram.com) depends on how
the Instagram account is connected in Meta; the base URL is configurable
(settings.instagram_api_base) and confirmed against the real account at wiring time.
"""

from typing import Any, Dict, Optional

import httpx
import structlog

from app.core.config import settings

logger = structlog.get_logger(__name__)

# Default Graph API base for Instagram messaging (overridable via settings).
DEFAULT_INSTAGRAM_API_BASE = "https://graph.facebook.com/v21.0"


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
        Fetch a messaging user's public profile (username, name) by their IGSID.

        Best-effort: returns None on any failure so message processing never breaks.
        Uses the access_token as a query param (most reliable for graph.instagram.com GETs).
        """
        if not igsid or not self.access_token:
            return None
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    f"{self.api_base}/{igsid}",
                    params={"fields": "name,username", "access_token": self.access_token},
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
        """
        payload = {
            "recipient": {"id": to_igsid},
            "message": {"text": message},
            "messaging_type": "RESPONSE",
        }
        # Instagram Login flow: send via /me/messages — the token identifies the
        # account, avoiding any account-id ambiguity.
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{self.api_base}/me/messages",
                headers=self._get_headers(),
                json=payload,
            )
        result = await self._handle_response(response)
        message_id = result.get("message_id") or result.get("mid")
        logger.info("Instagram message sent", to=to_igsid[-6:] if to_igsid else None, message_id=message_id)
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
