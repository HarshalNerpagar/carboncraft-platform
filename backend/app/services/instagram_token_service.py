"""
Keep Instagram-Login access tokens alive.

Long-lived Instagram-Login tokens last 60 days. Meta refreshes one only while it
is still valid and at least 24 hours old; once it lapses, only the account owner
can re-authorize. The @carboncraft.india token lapsed on 2026-08-20 because
nothing refreshed it, and every Instagram call failed silently for two months.

This job refreshes each active Instagram channel's token weekly (well inside the
60 days) and records a reviewable ErrorLog row when a refresh fails or expiry is
near, so a lapse is noticed weeks ahead instead of after the fact.
"""
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select

from app.core.database import async_session_maker
from app.integrations.http_pool import pooled_client
from app.models import Channel
from app.models.conversation import ConversationChannel

logger = structlog.get_logger(__name__)

REFRESH_URL = "https://graph.instagram.com/refresh_access_token"
ME_URL = "https://graph.instagram.com/v21.0/me"
REFRESH_EVERY = timedelta(days=7)
WARN_WITHIN = timedelta(days=14)
TOKEN_LIFETIME = timedelta(days=60)


def _now():
    return datetime.now(timezone.utc)


def refresh_due(channel, now=None) -> bool:
    now = now or _now()
    return channel.token_refreshed_at is None or now - channel.token_refreshed_at >= REFRESH_EVERY


async def _call_refresh(token: str) -> dict:
    # The token travels in the query string; log_redaction keeps it out of logs.
    async with pooled_client(timeout=20.0) as client:
        resp = await client.get(REFRESH_URL, params={"grant_type": "ig_refresh_token", "access_token": token})
    data = resp.json() if resp.content else {}
    if resp.status_code >= 400 or not data.get("access_token"):
        err = (data or {}).get("error") or {}
        raise RuntimeError(f"refresh_failed code={err.get('code')} subcode={err.get('error_subcode')}")
    return data


async def verify_token(token: str) -> dict:
    """Return {user_id, username} for a token, or raise. Never logs the token."""
    async with pooled_client(timeout=20.0) as client:
        resp = await client.get(ME_URL, params={"fields": "user_id,username", "access_token": token})
    data = resp.json() if resp.content else {}
    if resp.status_code >= 400 or not data.get("user_id"):
        err = (data or {}).get("error") or {}
        raise RuntimeError(f"verify_failed code={err.get('code')} subcode={err.get('error_subcode')}")
    return {"user_id": str(data["user_id"]), "username": data.get("username")}


def _record(db, code: str, message: str, channel) -> None:
    from app.models.error_log import ErrorLog
    db.add(ErrorLog(operation="instagram_token", error_type=code, error_code=code,
                    correlation_id=str(channel.id), error_message=message, retry_able=True))


async def refresh_instagram_tokens(now=None) -> dict:
    """Refresh due tokens on active Instagram channels. Returns counts for logging."""
    now = now or _now()
    counts = {"refreshed": 0, "failed": 0, "skipped": 0, "expiring": 0}
    async with async_session_maker() as db:
        channels = (await db.execute(select(Channel).where(
            Channel.channel_type == ConversationChannel.INSTAGRAM,
            Channel.is_active.is_(True),
            Channel.access_token.is_not(None),
        ))).scalars().all()
        for ch in channels:
            if refresh_due(ch, now):
                try:
                    data = await _call_refresh(ch.access_token)
                    ch.access_token = data["access_token"]
                    ch.token_refreshed_at = now
                    ch.token_expires_at = now + timedelta(seconds=int(data.get("expires_in") or TOKEN_LIFETIME.total_seconds()))
                    counts["refreshed"] += 1
                    logger.info("Instagram token refreshed", channel_id=str(ch.id),
                                expires_at=ch.token_expires_at.isoformat())
                except Exception as exc:
                    counts["failed"] += 1
                    _record(db, "IG_TOKEN_REFRESH_FAILED",
                            f"Instagram token refresh failed ({exc}); re-authorize if it has expired.", ch)
                    logger.error("Instagram token refresh failed", channel_id=str(ch.id), error=str(exc))
            else:
                counts["skipped"] += 1
            if ch.token_expires_at is not None and ch.token_expires_at - now <= WARN_WITHIN:
                counts["expiring"] += 1
                days = max(0, (ch.token_expires_at - now).days)
                _record(db, "IG_TOKEN_EXPIRING",
                        f"Instagram token expires in {days} day(s); refresh is failing.", ch)
                logger.error("Instagram token expiring", channel_id=str(ch.id), days_left=days)
        await db.commit()
    logger.info("Instagram token check complete", **counts)
    return counts


async def install_token(ig_account_id: str, token: str, now=None) -> dict:
    """
    Store a freshly authorized token on the matching channel after verifying that
    it belongs to that Instagram account. Returns {username, expires_at}.
    """
    now = now or _now()
    who = await verify_token(token)
    if who["user_id"] != str(ig_account_id):
        raise ValueError("token_belongs_to_another_account")
    async with async_session_maker() as db:
        ch = (await db.execute(select(Channel).where(
            Channel.phone_number_id == str(ig_account_id),
            Channel.channel_type == ConversationChannel.INSTAGRAM,
        ).with_for_update())).scalar_one()
        ch.access_token = token
        # A token generated in Meta's dashboard is long-lived; it is refreshed
        # (and its real expiry learned) by the first weekly refresh.
        ch.token_refreshed_at = now
        ch.token_expires_at = now + TOKEN_LIFETIME
        await db.commit()
        return {"username": who["username"], "expires_at": ch.token_expires_at.isoformat()}
