"""Orchestrates auto-healing based on issue severity and history."""

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Optional, Dict, List

import structlog

from app.healing.level_one import LevelOneHealer, LevelOneResult
from app.healing.level_two import LevelTwoHealer, LevelTwoResult
from app.healing.level_three import LevelThreeEscalator, LevelThreeResult
from app.storage.models import Issue, IssueStatus, IssueSeverity

logger = structlog.get_logger(__name__)


class HealingLevel(int, Enum):
    """Healing levels."""
    ONE = 1    # Simple fixes (restart, cache clear)
    TWO = 2    # Claude Code analysis and fix
    THREE = 3  # Human escalation


@dataclass
class HealingResult:
    """Result of a healing attempt."""
    issue_id: str
    level: HealingLevel
    success: bool
    action_taken: str
    output: Optional[str]
    duration_seconds: float
    next_action: Optional[str]


@dataclass
class HealingAttemptRecord:
    """Record of a single healing attempt."""
    level: HealingLevel
    success: bool
    action: str
    timestamp: datetime


class HealingEngine:
    """
    Three-level auto-healing engine.

    Level 1: Simple fixes (restart containers, clear cache)
    Level 2: Claude Code CLI for complex analysis and fixes
    Level 3: Human escalation via WhatsApp when auto-fix fails

    Decision logic:
    - First occurrence: Try Level 1
    - After 2 failed Level 1 attempts: Try Level 2
    - After Level 2 failure: Level 3
    - Critical severity with failed Level 1: Skip to Level 3
    """

    def __init__(
        self,
        level_one: LevelOneHealer,
        level_two: LevelTwoHealer,
        level_three: LevelThreeEscalator,
        max_level_one_attempts: int = 2,
        level_one_cooldown_minutes: int = 5,
        level_two_cooldown_minutes: int = 30,
    ):
        """
        Initialize healing engine.

        Args:
            level_one: Level 1 healer
            level_two: Level 2 healer
            level_three: Level 3 escalator
            max_level_one_attempts: Max Level 1 attempts before escalating
            level_one_cooldown_minutes: Cooldown between Level 1 attempts
            level_two_cooldown_minutes: Cooldown between Level 2 attempts
        """
        self.level_one = level_one
        self.level_two = level_two
        self.level_three = level_three
        self.max_level_one = max_level_one_attempts
        self.level_one_cooldown = timedelta(minutes=level_one_cooldown_minutes)
        self.level_two_cooldown = timedelta(minutes=level_two_cooldown_minutes)

        # Track healing history per issue
        self._history: Dict[str, List[HealingAttemptRecord]] = {}

    def _get_issue_key(self, issue: Issue) -> str:
        """Generate unique key for issue tracking."""
        return f"{issue.component}:{issue.issue_type.value}"

    def _get_history(self, issue: Issue) -> List[HealingAttemptRecord]:
        """Get healing history for an issue."""
        key = self._get_issue_key(issue)
        return self._history.get(key, [])

    def _add_to_history(
        self,
        issue: Issue,
        level: HealingLevel,
        success: bool,
        action: str,
    ) -> None:
        """Add a healing attempt to history."""
        key = self._get_issue_key(issue)
        if key not in self._history:
            self._history[key] = []

        self._history[key].append(HealingAttemptRecord(
            level=level,
            success=success,
            action=action,
            timestamp=datetime.now(timezone.utc),
        ))

        # Keep only last 20 attempts
        self._history[key] = self._history[key][-20:]

    def _clear_history(self, issue: Issue) -> None:
        """Clear history when issue is resolved."""
        key = self._get_issue_key(issue)
        if key in self._history:
            del self._history[key]

    def _determine_level(self, issue: Issue) -> HealingLevel:
        """
        Determine which healing level to use based on issue and history.

        Decision logic:
        1. Critical issues: Try Level 1 once, then skip to Level 3
        2. Other issues: Level 1 → Level 2 → Level 3 progression
        """
        history = self._get_history(issue)
        now = datetime.now(timezone.utc)

        # Count recent attempts at each level
        recent_level_one = [
            h for h in history
            if h.level == HealingLevel.ONE
            and (now - h.timestamp) < self.level_one_cooldown * self.max_level_one
        ]
        recent_level_two = [
            h for h in history
            if h.level == HealingLevel.TWO
            and (now - h.timestamp) < self.level_two_cooldown
        ]

        failed_level_one = [h for h in recent_level_one if not h.success]
        failed_level_two = [h for h in recent_level_two if not h.success]

        # Check cooldowns
        last_level_one = max(
            (h.timestamp for h in history if h.level == HealingLevel.ONE),
            default=datetime.min.replace(tzinfo=timezone.utc),
        )
        last_level_two = max(
            (h.timestamp for h in history if h.level == HealingLevel.TWO),
            default=datetime.min.replace(tzinfo=timezone.utc),
        )

        # Critical issues
        if issue.severity == IssueSeverity.CRITICAL:
            if not recent_level_one:
                return HealingLevel.ONE
            elif len(failed_level_one) >= 1:
                # Skip Level 2 for critical issues, go straight to human
                return HealingLevel.THREE
            else:
                return HealingLevel.ONE

        # Normal escalation path
        if len(failed_level_one) >= self.max_level_one:
            # Too many failed Level 1 attempts, try Level 2
            if (now - last_level_two) >= self.level_two_cooldown:
                if failed_level_two:
                    # Level 2 also failed, escalate to Level 3
                    return HealingLevel.THREE
                else:
                    return HealingLevel.TWO
            else:
                # Still in Level 2 cooldown
                return HealingLevel.THREE

        # Check Level 1 cooldown
        if (now - last_level_one) < self.level_one_cooldown and recent_level_one:
            # In cooldown, check if we should try Level 2
            if len(failed_level_one) >= 1 and (now - last_level_two) >= self.level_two_cooldown:
                return HealingLevel.TWO
            return HealingLevel.THREE  # In cooldown, escalate

        return HealingLevel.ONE

    async def heal(self, issue: Issue) -> HealingResult:
        """
        Attempt to heal an issue using appropriate level.

        Args:
            issue: The issue to heal

        Returns:
            HealingResult with outcome
        """
        start_time = datetime.now(timezone.utc)
        level = self._determine_level(issue)

        logger.info(
            "Starting healing attempt",
            component=issue.component,
            issue_type=issue.issue_type.value,
            level=level.value,
        )

        # Execute healing at determined level
        if level == HealingLevel.ONE:
            result = await self._execute_level_one(issue)
        elif level == HealingLevel.TWO:
            result = await self._execute_level_two(issue)
        else:
            result = await self._execute_level_three(issue)

        duration = (datetime.now(timezone.utc) - start_time).total_seconds()

        # Record in history
        self._add_to_history(issue, level, result.success, result.action_taken)

        # Clear history if resolved
        if result.success:
            self._clear_history(issue)

        healing_result = HealingResult(
            issue_id=str(issue.id),
            level=level,
            success=result.success,
            action_taken=result.action_taken,
            output=result.output,
            duration_seconds=round(duration, 2),
            next_action=result.next_action,
        )

        logger.info(
            "Healing attempt complete",
            component=issue.component,
            level=level.value,
            success=result.success,
            duration=healing_result.duration_seconds,
        )

        return healing_result

    async def _execute_level_one(self, issue: Issue) -> LevelOneResult:
        """Execute Level 1 healing."""
        return await self.level_one.heal(issue)

    async def _execute_level_two(self, issue: Issue) -> LevelTwoResult:
        """Execute Level 2 healing."""
        return await self.level_two.heal(issue)

    async def _execute_level_three(self, issue: Issue) -> LevelThreeResult:
        """Execute Level 3 escalation."""
        history = self._get_history(issue)
        history_dicts = [
            {
                "level": h.level.value,
                "success": h.success,
                "action": h.action,
                "timestamp": h.timestamp.isoformat(),
            }
            for h in history[-5:]
        ]
        return await self.level_three.escalate(issue, history_dicts)

    def get_history_for_issue(self, issue: Issue) -> List[Dict]:
        """Get formatted healing history for an issue."""
        history = self._get_history(issue)
        return [
            {
                "level": h.level.value,
                "success": h.success,
                "action": h.action,
                "timestamp": h.timestamp.isoformat(),
            }
            for h in history
        ]
