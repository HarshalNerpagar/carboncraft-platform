"""
CarbonCraft AI System - Progress Event Emitter

Real-time progress updates for learning cycles using SSE (Server-Sent Events).
Provides live feedback to the UI about what the AI is doing.
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import Any, Dict, Optional
from uuid import uuid4

logger = logging.getLogger(__name__)


class ProgressEvent:
    """A single progress event"""

    def __init__(
        self,
        step: str,
        message: str,
        status: str = "running",  # running, completed, failed, info
        progress: Optional[float] = None,  # 0-100
        details: Optional[Dict[str, Any]] = None,
        icon: Optional[str] = None,
    ):
        self.id = str(uuid4())[:8]
        self.timestamp = datetime.utcnow().isoformat()
        self.step = step
        self.message = message
        self.status = status
        self.progress = progress
        self.details = details or {}
        self.icon = icon or self._get_default_icon(step)

    def _get_default_icon(self, step: str) -> str:
        """Get default icon based on step type"""
        icons = {
            "init": "🚀",
            "loading": "📥",
            "summarizing": "📝",
            "analyzing": "🧠",
            "patterns": "💡",
            "drift": "📊",
            "optimizing": "⚡",
            "saving": "💾",
            "complete": "✅",
            "error": "❌",
            "thinking": "🤔",
            "batch": "📦",
            "waiting": "⏳",
        }
        return icons.get(step, "🔄")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "timestamp": self.timestamp,
            "step": self.step,
            "message": self.message,
            "status": self.status,
            "progress": self.progress,
            "details": self.details,
            "icon": self.icon,
        }

    def to_sse(self) -> str:
        """Format as Server-Sent Event"""
        data = json.dumps(self.to_dict())
        return f"data: {data}\n\n"


class ProgressEmitter:
    """
    Manages progress events for a learning cycle.

    Usage:
        emitter = ProgressEmitter(cycle_id="abc123")
        await emitter.emit("loading", "Loading 50 conversations...")
        await emitter.emit("analyzing", "Analyzing with Claude Opus...", progress=25)

        # In SSE endpoint:
        async for event in emitter.stream():
            yield event.to_sse()
    """

    # Class-level storage for active emitters
    _emitters: Dict[str, "ProgressEmitter"] = {}

    def __init__(self, cycle_id: str):
        self.cycle_id = cycle_id
        self.events: list[ProgressEvent] = []
        self.subscribers: list[asyncio.Queue] = []
        self.is_complete = False
        self._lock = asyncio.Lock()

        # Register this emitter
        ProgressEmitter._emitters[cycle_id] = self

    @classmethod
    def get(cls, cycle_id: str) -> Optional["ProgressEmitter"]:
        """Get an existing emitter by cycle ID"""
        return cls._emitters.get(cycle_id)

    @classmethod
    def get_or_create(cls, cycle_id: str) -> "ProgressEmitter":
        """Get existing or create new emitter"""
        if cycle_id not in cls._emitters:
            cls._emitters[cycle_id] = cls(cycle_id)
        return cls._emitters[cycle_id]

    @classmethod
    def get_active_cycle_id(cls) -> Optional[str]:
        """Get the ID of any currently running cycle"""
        for cycle_id, emitter in cls._emitters.items():
            if not emitter.is_complete:
                return cycle_id
        return None

    async def emit(
        self,
        step: str,
        message: str,
        status: str = "running",
        progress: Optional[float] = None,
        details: Optional[Dict[str, Any]] = None,
        icon: Optional[str] = None,
    ) -> ProgressEvent:
        """Emit a progress event to all subscribers"""
        event = ProgressEvent(
            step=step,
            message=message,
            status=status,
            progress=progress,
            details=details,
            icon=icon,
        )

        async with self._lock:
            self.events.append(event)

            # Send to all subscribers
            for queue in self.subscribers:
                await queue.put(event)

        logger.debug(f"[{self.cycle_id}] {event.icon} {message}")
        return event

    async def emit_thinking(self, thought: str) -> ProgressEvent:
        """Emit a 'thinking' event - shows AI reasoning"""
        return await self.emit(
            step="thinking",
            message=thought,
            status="info",
            icon="🤔"
        )

    async def emit_error(self, message: str, details: Optional[Dict] = None) -> ProgressEvent:
        """Emit an error event"""
        return await self.emit(
            step="error",
            message=message,
            status="failed",
            details=details,
            icon="❌"
        )

    async def emit_complete(self, summary: str, details: Optional[Dict] = None) -> ProgressEvent:
        """Emit completion event and mark as complete"""
        event = await self.emit(
            step="complete",
            message=summary,
            status="completed",
            progress=100,
            details=details,
            icon="✅"
        )
        self.is_complete = True

        # Clean up after a delay
        asyncio.create_task(self._cleanup_after_delay())

        return event

    async def _cleanup_after_delay(self, delay: float = 60.0):
        """Remove emitter from registry after delay"""
        await asyncio.sleep(delay)
        if self.cycle_id in ProgressEmitter._emitters:
            del ProgressEmitter._emitters[self.cycle_id]

    async def subscribe(self) -> asyncio.Queue:
        """Subscribe to receive events"""
        queue: asyncio.Queue = asyncio.Queue()

        async with self._lock:
            # Send all existing events first
            for event in self.events:
                await queue.put(event)

            self.subscribers.append(queue)

        return queue

    async def unsubscribe(self, queue: asyncio.Queue):
        """Unsubscribe from events"""
        async with self._lock:
            if queue in self.subscribers:
                self.subscribers.remove(queue)

    async def stream(self):
        """Async generator for streaming events"""
        queue = await self.subscribe()

        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield event

                    if event.status == "completed" or event.status == "failed":
                        break

                except asyncio.TimeoutError:
                    # Send heartbeat to keep connection alive
                    yield ProgressEvent(
                        step="heartbeat",
                        message="",
                        status="info",
                        icon="💓"
                    )

        finally:
            await self.unsubscribe(queue)

    def get_all_events(self) -> list[Dict[str, Any]]:
        """Get all events as dictionaries"""
        return [e.to_dict() for e in self.events]


# Convenience functions for global access
def get_emitter(cycle_id: str) -> Optional[ProgressEmitter]:
    """Get an emitter by cycle ID"""
    return ProgressEmitter.get(cycle_id)


def create_emitter(cycle_id: str) -> ProgressEmitter:
    """Create a new emitter"""
    return ProgressEmitter(cycle_id)


def get_active_emitter() -> Optional[ProgressEmitter]:
    """Get the currently active emitter (if any)"""
    cycle_id = ProgressEmitter.get_active_cycle_id()
    if cycle_id:
        return ProgressEmitter.get(cycle_id)
    return None
