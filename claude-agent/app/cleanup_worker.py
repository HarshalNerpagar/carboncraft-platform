"""Background worker to cleanup idle Claude sessions."""

import asyncio
import structlog
from datetime import datetime, timezone, timedelta
from typing import TYPE_CHECKING

from .config import settings

if TYPE_CHECKING:
    from .cli_session_manager import CLISessionManager

logger = structlog.get_logger(__name__)


class CleanupWorker:
    """Background worker to cleanup idle Claude sessions."""

    def __init__(
        self,
        session_manager: "CLISessionManager",
    ):
        self.session_manager = session_manager
        self.idle_timeout = timedelta(minutes=settings.session_idle_timeout_minutes)
        self.check_interval = settings.cleanup_interval_seconds
        self._running = False
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        """Start the cleanup loop as a background task."""
        if self._running:
            logger.warning("Cleanup worker already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._cleanup_loop())
        logger.info(
            "Cleanup worker started",
            idle_timeout_min=settings.session_idle_timeout_minutes,
            check_interval_sec=self.check_interval,
        )

    async def stop(self) -> None:
        """Stop the cleanup loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Cleanup worker stopped")

    async def _cleanup_loop(self) -> None:
        """Main cleanup loop."""
        while self._running:
            try:
                await self._cleanup_idle_sessions()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Cleanup error", error=str(e))

            await asyncio.sleep(self.check_interval)

    async def _cleanup_idle_sessions(self) -> None:
        """Find and cleanup sessions idle for more than timeout."""

        now = datetime.now(timezone.utc)
        cutoff = now - self.idle_timeout

        sessions_to_cleanup = []

        # Check all active sessions
        for session in self.session_manager.get_all_sessions():
            if session.last_activity < cutoff:
                # Skip if currently responding
                if not session.is_responding:
                    sessions_to_cleanup.append(session.phone)
                else:
                    logger.debug(
                        "Skipping idle session (currently responding)",
                        phone=session.phone[-4:],
                    )

        # Cleanup idle sessions
        for phone in sessions_to_cleanup:
            try:
                logger.info(
                    "Cleaning up idle session",
                    phone=phone[-4:],
                    idle_minutes=settings.session_idle_timeout_minutes,
                )
                await self.session_manager.cleanup_session(phone)
            except Exception as e:
                logger.error(
                    "Failed to cleanup session",
                    phone=phone[-4:],
                    error=str(e),
                )

        if sessions_to_cleanup:
            remaining = await self.session_manager.get_active_session_count()
            logger.info(
                "Cleanup complete",
                cleaned=len(sessions_to_cleanup),
                remaining=remaining,
            )

    async def force_cleanup_all(self) -> int:
        """Force cleanup all sessions. Returns count cleaned."""
        sessions = self.session_manager.get_all_sessions()
        count = 0

        for session in sessions:
            try:
                await self.session_manager.cleanup_session(session.phone)
                count += 1
            except Exception as e:
                logger.error(
                    "Failed to cleanup session",
                    phone=session.phone[-4:],
                    error=str(e),
                )

        logger.info("Force cleanup complete", cleaned=count)
        return count
