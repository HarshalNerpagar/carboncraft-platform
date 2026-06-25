"""
CarbonCraft AI System - Settings Service

Manages system settings with caching for performance.
Settings are cached in memory and Redis for fast access.
"""

import asyncio
from datetime import datetime, time, timezone
from typing import Optional
from uuid import UUID

import structlog
import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings as app_config
from app.models.settings import SystemSettings


logger = structlog.get_logger(__name__)


class SettingsService:
    """
    Service for managing system settings.

    Features:
    - In-memory caching for ultra-fast reads
    - Redis caching for distributed consistency
    - Automatic cache invalidation on updates
    """

    REDIS_CACHE_KEY = "settings:system"
    CACHE_TTL_SECONDS = 300  # 5 minutes
    INVALIDATE_CHANNEL = "cc:settings:invalidate"

    def __init__(self):
        self._cache: Optional[dict] = None
        self._cache_time: Optional[datetime] = None
        self._redis_client: Optional[aioredis.Redis] = None
        self._redis_available: Optional[bool] = None
        # Cross-worker cache invalidation listener
        self._invalidate_task: Optional[asyncio.Task] = None
        self._invalidate_running = False

    async def _get_redis(self) -> Optional[aioredis.Redis]:
        """Get Redis client for caching."""
        if self._redis_available is False:
            return None

        if self._redis_client is None:
            try:
                self._redis_client = aioredis.from_url(
                    app_config.redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                )
                await self._redis_client.ping()
                self._redis_available = True
            except Exception as e:
                logger.warning("Redis unavailable for settings cache", error=str(e))
                self._redis_available = False
                return None

        return self._redis_client

    async def get_settings(self, db: AsyncSession) -> SystemSettings:
        """
        Get current system settings.

        Uses in-memory cache first, then Redis, then database.
        """
        # Check in-memory cache
        if self._cache and self._cache_time:
            age = (datetime.now(timezone.utc) - self._cache_time).total_seconds()
            if age < self.CACHE_TTL_SECONDS:
                # Return cached settings object
                return await self._get_or_create_settings(db)

        # Get from database
        settings = await self._get_or_create_settings(db)

        # Update cache
        self._cache = settings.to_dict()
        self._cache_time = datetime.now(timezone.utc)

        return settings

    async def _get_or_create_settings(self, db: AsyncSession) -> SystemSettings:
        """Get settings from database, creating default if not exists."""
        result = await db.execute(
            select(SystemSettings).where(SystemSettings.id == 1)
        )
        settings = result.scalar_one_or_none()

        if not settings:
            # Create default settings
            settings = SystemSettings(id=1)
            db.add(settings)
            await db.commit()
            await db.refresh(settings)
            logger.info("Created default system settings")

        return settings

    async def get_settings_dict(self, db: AsyncSession) -> dict:
        """Get settings as dictionary (for API responses)."""
        settings = await self.get_settings(db)
        return settings.to_dict()

    async def update_settings(
        self,
        db: AsyncSession,
        updates: dict,
        updated_by_id: Optional[UUID] = None,
    ) -> SystemSettings:
        """
        Update system settings.

        Args:
            db: Database session
            updates: Dictionary of settings to update
            updated_by_id: Agent who made the update

        Returns:
            Updated SystemSettings object
        """
        settings = await self._get_or_create_settings(db)

        # Apply updates
        for key, value in updates.items():
            if hasattr(settings, key):
                # Handle time fields
                if key in ("business_hours_start", "business_hours_end") and isinstance(value, str):
                    try:
                        value = time.fromisoformat(value)
                    except ValueError:
                        logger.warning(f"Invalid time format for {key}: {value}")
                        continue

                setattr(settings, key, value)
                logger.debug(f"Updated setting: {key}", new_value=value)

        settings.updated_by_id = updated_by_id
        settings.updated_at = datetime.now(timezone.utc)

        await db.commit()
        await db.refresh(settings)

        # Invalidate caches
        await self._invalidate_cache()

        logger.info(
            "System settings updated",
            updated_by=str(updated_by_id) if updated_by_id else None,
            keys=list(updates.keys()),
        )

        return settings

    async def _invalidate_cache(self) -> None:
        """Invalidate all caches."""
        # Clear in-memory cache
        self._cache = None
        self._cache_time = None

        # Clear Redis cache
        redis_client = await self._get_redis()
        if redis_client:
            try:
                await redis_client.delete(self.REDIS_CACHE_KEY)
                # Tell OTHER workers to drop their in-memory cache immediately
                # (instead of waiting up to CACHE_TTL_SECONDS) — required for
                # consistent settings (e.g. AI on/off) across multiple workers.
                await redis_client.publish(self.INVALIDATE_CHANNEL, "1")
            except Exception as e:
                logger.warning("Failed to clear/publish Redis settings cache", error=str(e))

    async def start_invalidation_listener(self) -> None:
        """Subscribe to cross-worker settings invalidations (safe at 1 worker too)."""
        self._invalidate_running = True
        self._invalidate_task = asyncio.create_task(self._invalidation_loop())

    async def stop_invalidation_listener(self) -> None:
        self._invalidate_running = False
        if self._invalidate_task:
            self._invalidate_task.cancel()
            try:
                await self._invalidate_task
            except asyncio.CancelledError:
                pass
            self._invalidate_task = None

    async def _invalidation_loop(self) -> None:
        """Drop the local cache whenever any worker publishes a settings change."""
        backoff = 1
        while self._invalidate_running:
            sub_conn = None
            try:
                sub_conn = aioredis.from_url(
                    app_config.redis_url, encoding="utf-8", decode_responses=True
                )
                pubsub = sub_conn.pubsub()
                await pubsub.subscribe(self.INVALIDATE_CHANNEL)
                backoff = 1
                logger.info("Settings invalidation listener subscribed")
                async for message in pubsub.listen():
                    if not self._invalidate_running:
                        break
                    if not message or message.get("type") != "message":
                        continue
                    self._cache = None
                    self._cache_time = None
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning("Settings invalidation listener error; reconnecting", error=str(e))
                try:
                    if sub_conn is not None:
                        await sub_conn.aclose()
                except Exception:
                    pass
                if not self._invalidate_running:
                    break
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)

    # ===========================================
    # Convenience Getters
    # ===========================================

    async def is_ai_enabled(self, db: AsyncSession) -> bool:
        """Check if AI is globally enabled."""
        settings = await self.get_settings(db)
        return settings.ai_enabled

    async def get_ai_config(self, db: AsyncSession) -> dict:
        """Get AI configuration."""
        settings = await self.get_settings(db)
        return {
            "enabled": settings.ai_enabled,
            "model": settings.ai_model,
            "temperature": settings.ai_temperature,
            "max_tokens": settings.ai_max_tokens,
            "confidence_threshold": settings.ai_confidence_threshold,
            "escalation_keywords": settings.ai_escalation_keywords or [],
        }

    async def is_within_business_hours(self, db: AsyncSession) -> bool:
        """
        Check if current time is within business hours.

        Returns True if business hours are disabled or within hours.
        """
        settings = await self.get_settings(db)

        if not settings.business_hours_enabled:
            return True

        # Get current time in IST
        from datetime import timezone as tz
        from zoneinfo import ZoneInfo

        try:
            ist = ZoneInfo("Asia/Kolkata")
            now = datetime.now(ist)
        except Exception:
            # Fallback to UTC+5:30
            now = datetime.now(timezone.utc)

        current_time = now.time()
        current_day = now.isoweekday()  # 1=Monday, 7=Sunday

        # Check day
        if settings.business_days and current_day not in settings.business_days:
            return False

        # Check time
        if settings.business_hours_start and settings.business_hours_end:
            if settings.business_hours_start <= current_time <= settings.business_hours_end:
                return True
            return False

        return True

    async def get_after_hours_message(self, db: AsyncSession) -> Optional[str]:
        """Get the after-hours message."""
        settings = await self.get_settings(db)
        return settings.after_hours_message

    async def get_welcome_message(
        self, db: AsyncSession, is_returning: bool = False
    ) -> Optional[str]:
        """Get welcome message for new or returning customers."""
        settings = await self.get_settings(db)

        if not settings.welcome_message_enabled:
            return None

        if is_returning and settings.returning_customer_message:
            return settings.returning_customer_message

        return settings.welcome_message

    async def get_lead_scoring_config(self, db: AsyncSession) -> dict:
        """Get lead scoring configuration."""
        settings = await self.get_settings(db)
        return {
            "enabled": settings.lead_scoring_enabled,
            "hot_threshold": settings.hot_lead_threshold,
            "warm_threshold": settings.warm_lead_threshold,
            "decay_enabled": settings.score_decay_enabled,
            "decay_hours": settings.score_decay_hours,
        }

    async def should_escalate(self, db: AsyncSession, message: str) -> bool:
        """Check if a message contains escalation keywords."""
        settings = await self.get_settings(db)

        if not settings.ai_escalation_keywords:
            return False

        message_lower = message.lower()
        for keyword in settings.ai_escalation_keywords:
            if keyword.lower() in message_lower:
                return True

        return False


# Singleton instance
settings_service = SettingsService()
