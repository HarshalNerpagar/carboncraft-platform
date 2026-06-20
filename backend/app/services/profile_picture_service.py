"""
Fetch + cache a customer's Instagram profile picture.

Instagram's ``profile_pic`` is a short-lived CDN URL, so storing it directly would
leave broken images within hours. Instead we download the image once and serve it
from our own ``/uploads`` mount, persisting a stable URL on
``Customer.profile_picture_url``. The filename is derived from the IGSID so repeated
fetches overwrite the same file rather than accumulating duplicates.

Best-effort by design: every failure returns ``None`` so the caller simply keeps the
initials-avatar fallback and message/import processing is never interrupted.

(WhatsApp has no equivalent: the WhatsApp Cloud API exposes no contact profile photo,
so WhatsApp customers always render an initials avatar.)
"""

import hashlib
from pathlib import Path
from typing import Optional

import structlog

from app.core.config import settings
from app.integrations.instagram_client import instagram_client_for

logger = structlog.get_logger(__name__)

# Same uploads directory the inbound-media handler uses (served at /uploads).
UPLOADS_DIR = Path(__file__).resolve().parent.parent.parent / "uploads"


def _public_url(fname: str) -> str:
    """Absolute URL for a stored upload, or a root-relative path if no base set."""
    base = (settings.public_base_url or "").rstrip("/")
    return f"{base}/uploads/{fname}" if base else f"/uploads/{fname}"


async def fetch_instagram_profile_picture(
    channel,
    igsid: str,
    profile: Optional[dict] = None,
) -> Optional[str]:
    """
    Download the Instagram profile picture for ``igsid`` and return a stable served URL.

    Pass an already-fetched ``profile`` dict (from ``get_user_profile``) to avoid a
    second API call. Returns ``None`` when the user has no picture or the download
    fails — the caller keeps the initials-avatar fallback in that case.
    """
    if not igsid:
        return None
    try:
        client = instagram_client_for(channel)
        if profile is None:
            profile = await client.get_user_profile(igsid)
        cdn_url = (profile or {}).get("profile_pic")
        if not cdn_url:
            return None

        data = await client.download_media(cdn_url)
        if not data:
            return None

        UPLOADS_DIR.mkdir(exist_ok=True)
        fname = f"pfp_{hashlib.sha1(igsid.encode()).hexdigest()[:16]}.jpg"
        with open(UPLOADS_DIR / fname, "wb") as f:
            f.write(data)
        return _public_url(fname)
    except Exception as e:
        logger.warning(
            "Instagram profile picture cache failed",
            igsid=igsid[-6:] if igsid else None,
            error=str(e),
        )
        return None
