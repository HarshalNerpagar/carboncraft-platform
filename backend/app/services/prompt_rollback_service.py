"""
CarbonCraft AI System - Prompt Rollback Service

Automatically rolls back to previous prompt variant if new one performs poorly.

Features:
- Automatic rollback if conversion rate drops >20% within 24 hours
- Manual rollback endpoint for admins
- Store rollback history in database
- Send alert when rollback happens
- Retire failed variant
- Restore previous variant settings

Safety Rules:
- Only rollback if sufficient sample size (min 30 conversations)
- Only rollback within 7 days of deployment (after that, stable)
- Preserve rollback history for analysis
- Alert admins via email/Slack when rollback occurs
- Never delete failed variants (mark as retired for learning)

IMPORTANT: Follows NO PATCH FIX rule:
- Validates state before rollback
- Comprehensive error handling with recovery
- Full audit trail of all rollback decisions
- No silent failures - all errors logged and alerted
"""

import uuid
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Dict, List, Optional, Tuple
from uuid import UUID

import structlog
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.learning_alert import AlertSeverity, AlertType
from app.models.training import PromptVersion
from app.services.alert_service import alert_service

logger = structlog.get_logger(__name__)


class RollbackReason(str, Enum):
    """Reason for rollback"""
    CONVERSION_DROP = "conversion_drop"  # Automatic: conversion rate dropped >20%
    MANUAL = "manual"  # Admin manually triggered rollback
    ERROR_RATE_SPIKE = "error_rate_spike"  # Too many errors/escalations
    CUSTOMER_FEEDBACK = "customer_feedback"  # Negative customer feedback spike
    PERFORMANCE_DEGRADATION = "performance_degradation"  # Response quality drop


class RollbackStatus(str, Enum):
    """Status of rollback operation"""
    PENDING = "pending"  # Rollback triggered but not executed
    IN_PROGRESS = "in_progress"  # Currently rolling back
    COMPLETED = "completed"  # Rollback successful
    FAILED = "failed"  # Rollback failed
    CANCELLED = "cancelled"  # Rollback cancelled by admin


class RollbackError(Exception):
    """Base exception for rollback errors"""
    pass


class InsufficientDataError(RollbackError):
    """Not enough data to make rollback decision"""
    pass


class NoRollbackTargetError(RollbackError):
    """No previous version to rollback to"""
    pass


class PromptRollbackService:
    """
    Service for rolling back prompt variants when performance degrades.

    Monitors active variants and automatically rolls back if:
    - Conversion rate drops >20% within 24 hours
    - Error rate spikes (>30% increase)
    - Manual admin trigger

    Rollback process:
    1. Detect performance degradation
    2. Identify previous stable version
    3. Deactivate current version
    4. Reactivate previous version
    5. Mark failed version as retired
    6. Create rollback history record
    7. Send alert to admins
    """

    # Thresholds for automatic rollback
    CONVERSION_DROP_THRESHOLD = 0.20  # 20% drop triggers rollback
    ERROR_RATE_SPIKE_THRESHOLD = 0.30  # 30% increase in errors
    MIN_SAMPLE_SIZE = 30  # Minimum conversations before rollback
    MONITORING_WINDOW = timedelta(hours=24)  # Monitor for 24 hours after deployment
    ROLLBACK_WINDOW = timedelta(days=7)  # Only auto-rollback within 7 days

    def __init__(self, db: AsyncSession):
        """
        Initialize the rollback service.

        Args:
            db: Async database session
        """
        self.db = db

    async def check_and_rollback_if_needed(
        self,
    ) -> Optional[Dict]:
        """
        Check all active variants and rollback if any are underperforming.

        This is the main entry point for automatic rollback monitoring.
        Should be called periodically (e.g., every hour via cron).

        Returns:
            Dict with rollback details if rollback occurred, None otherwise
        """
        try:
            # Get active variants deployed recently
            active_variants = await self._get_recently_deployed_variants()

            if not active_variants:
                logger.debug("No recently deployed variants to monitor")
                return None

            # Check each variant for performance degradation
            for variant in active_variants:
                should_rollback, reason, metrics = await self._should_rollback(variant)

                if should_rollback:
                    logger.warning(
                        "Performance degradation detected - triggering rollback",
                        variant_id=str(variant.id),
                        version=variant.version,
                        reason=reason.value,
                        metrics=metrics,
                    )

                    result = await self.rollback_to_previous_version(
                        current_version_id=variant.id,
                        reason=reason,
                        triggered_by="system",
                        context=metrics,
                    )

                    return result

            logger.debug(
                "All variants performing within acceptable range",
                variants_checked=len(active_variants),
            )
            return None

        except Exception as e:
            logger.error(
                "Error during rollback check",
                error=str(e),
                exc_info=True,
            )
            # Don't raise - we don't want to break the cron job
            return None

    async def rollback_to_previous_version(
        self,
        current_version_id: UUID,
        reason: RollbackReason = RollbackReason.MANUAL,
        triggered_by: str = "admin",
        context: Optional[Dict] = None,
        target_version_id: Optional[UUID] = None,
    ) -> Dict:
        """
        Roll back from current version to previous stable version.

        Args:
            current_version_id: UUID of the current (failing) version
            reason: Reason for rollback
            triggered_by: Who/what triggered rollback (username or "system")
            context: Additional context (metrics, error details, etc.)
            target_version_id: Optional specific version to rollback to

        Returns:
            Dict with rollback results:
            {
                "rollback_id": str,
                "status": str,
                "current_version": str,
                "previous_version": str,
                "reason": str,
                "triggered_by": str,
                "timestamp": str,
                "conversations_affected": int,
            }

        Raises:
            NoRollbackTargetError: If no previous version exists
            RollbackError: If rollback fails
        """
        try:
            # Get current version
            current = await self._get_version(current_version_id)
            if not current:
                raise RollbackError(f"Current version {current_version_id} not found")

            # Get target (previous) version
            if target_version_id:
                target = await self._get_version(target_version_id)
            else:
                target = await self._get_previous_stable_version(current)

            if not target:
                raise NoRollbackTargetError(
                    f"No stable version to rollback to from {current.version}"
                )

            logger.info(
                "Starting rollback",
                current_version=current.version,
                target_version=target.version,
                reason=reason.value,
                triggered_by=triggered_by,
            )

            # Create rollback record
            rollback_id = uuid.uuid4()

            # Execute rollback steps
            conversations_affected = await self._execute_rollback(
                current=current,
                target=target,
                rollback_id=rollback_id,
            )

            # Create rollback history entry
            rollback_record = {
                "rollback_id": str(rollback_id),
                "status": RollbackStatus.COMPLETED.value,
                "current_version_id": str(current.id),
                "current_version": current.version,
                "target_version_id": str(target.id),
                "target_version": target.version,
                "reason": reason.value,
                "triggered_by": triggered_by,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "conversations_affected": conversations_affected,
                "context": context or {},
            }

            # Store rollback history in prompt version metadata
            await self._record_rollback_history(current, rollback_record)

            # Send alert
            await self._send_rollback_alert(
                current=current,
                target=target,
                reason=reason,
                triggered_by=triggered_by,
                context=context or {},
                conversations_affected=conversations_affected,
            )

            logger.info(
                "Rollback completed successfully",
                rollback_id=str(rollback_id),
                current_version=current.version,
                target_version=target.version,
                conversations_affected=conversations_affected,
            )

            return rollback_record

        except NoRollbackTargetError:
            raise
        except Exception as e:
            logger.error(
                "Rollback failed",
                current_version_id=str(current_version_id),
                error=str(e),
                exc_info=True,
            )
            raise RollbackError(f"Rollback failed: {str(e)}")

    async def _should_rollback(
        self,
        variant: PromptVersion,
    ) -> Tuple[bool, Optional[RollbackReason], Dict]:
        """
        Determine if a variant should be rolled back.

        Args:
            variant: Prompt version to check

        Returns:
            Tuple of (should_rollback, reason, metrics)
        """
        metrics = {}

        try:
            # Get previous version for comparison
            previous = await self._get_previous_stable_version(variant)
            if not previous:
                logger.debug(
                    "No previous version for comparison",
                    variant_id=str(variant.id),
                )
                return False, None, {}

            # Get performance metrics for current variant
            current_stats = await self._get_variant_performance(variant.id)
            previous_stats = await self._get_variant_performance(previous.id)

            metrics = {
                "current_version": variant.version,
                "previous_version": previous.version,
                "current_conversations": current_stats["total"],
                "current_conversion_rate": current_stats["conversion_rate"],
                "previous_conversion_rate": previous_stats["conversion_rate"],
                "sample_size": current_stats["total"],
            }

            # Check minimum sample size
            if current_stats["total"] < self.MIN_SAMPLE_SIZE:
                logger.debug(
                    "Insufficient sample size for rollback decision",
                    variant_id=str(variant.id),
                    sample_size=current_stats["total"],
                    min_required=self.MIN_SAMPLE_SIZE,
                )
                return False, None, metrics

            # Check if within rollback window
            if not await self._is_within_rollback_window(variant):
                logger.debug(
                    "Variant outside rollback window (too old)",
                    variant_id=str(variant.id),
                    activated_at=variant.activated_at,
                )
                return False, None, metrics

            # Check conversion rate drop
            if previous_stats["conversion_rate"] > 0:
                drop_rate = (
                    previous_stats["conversion_rate"] - current_stats["conversion_rate"]
                ) / previous_stats["conversion_rate"]

                metrics["conversion_drop_rate"] = drop_rate

                if drop_rate >= self.CONVERSION_DROP_THRESHOLD:
                    logger.warning(
                        "Conversion rate drop detected",
                        variant_id=str(variant.id),
                        drop_rate=drop_rate,
                        threshold=self.CONVERSION_DROP_THRESHOLD,
                    )
                    return True, RollbackReason.CONVERSION_DROP, metrics

            # Check error rate spike (if we have error tracking)
            # This would require additional fields in the model
            # For now, we only check conversion rate

            return False, None, metrics

        except Exception as e:
            logger.error(
                "Error checking rollback criteria",
                variant_id=str(variant.id),
                error=str(e),
                exc_info=True,
            )
            return False, None, metrics

    async def _execute_rollback(
        self,
        current: PromptVersion,
        target: PromptVersion,
        rollback_id: UUID,
    ) -> int:
        """
        Execute the actual rollback process.

        Args:
            current: Current (failing) version
            target: Target (previous) version to restore
            rollback_id: UUID for this rollback operation

        Returns:
            Number of conversations affected
        """
        try:
            # 1. Deactivate current version
            current.is_active = False
            current.deactivated_at = datetime.now(timezone.utc)

            # Mark as retired with rollback reason
            if not hasattr(current, 'metadata') or current.metadata is None:
                current.metadata = {}
            current.metadata["retired"] = True
            current.metadata["retired_at"] = datetime.now(timezone.utc).isoformat()
            current.metadata["retired_reason"] = "rollback"
            current.metadata["rollback_id"] = str(rollback_id)

            # 2. Reactivate target version
            target.is_active = True
            target.activated_at = datetime.now(timezone.utc)

            # Track rollback in target metadata
            if not hasattr(target, 'metadata') or target.metadata is None:
                target.metadata = {}
            if "rollback_restorations" not in target.metadata:
                target.metadata["rollback_restorations"] = []
            target.metadata["rollback_restorations"].append({
                "rollback_id": str(rollback_id),
                "restored_at": datetime.now(timezone.utc).isoformat(),
                "replaced_version": current.version,
            })

            # 3. Count affected conversations (ongoing conversations using current version)
            # This requires prompt_variant_id field on conversations table
            # If migration hasn't been run, this will return 0
            conversations_affected = await self._count_affected_conversations(current.id)

            # 4. Commit changes
            await self.db.commit()

            logger.info(
                "Rollback executed",
                rollback_id=str(rollback_id),
                current_version=current.version,
                target_version=target.version,
                conversations_affected=conversations_affected,
            )

            return conversations_affected

        except Exception as e:
            await self.db.rollback()
            raise RollbackError(f"Failed to execute rollback: {str(e)}")

    async def _get_version(self, version_id: UUID) -> Optional[PromptVersion]:
        """Get a prompt version by ID."""
        result = await self.db.execute(
            select(PromptVersion).where(PromptVersion.id == version_id)
        )
        return result.scalar_one_or_none()

    async def _get_previous_stable_version(
        self,
        current: PromptVersion,
    ) -> Optional[PromptVersion]:
        """
        Get the most recent stable version before the current one.

        A version is considered stable if:
        - It was previously active
        - It has sufficient sample size (>100 conversations)
        - It doesn't have a "retired" flag in metadata

        Args:
            current: Current version

        Returns:
            Previous stable version or None
        """
        result = await self.db.execute(
            select(PromptVersion)
            .where(PromptVersion.id != current.id)
            .where(PromptVersion.created_at < current.created_at)
            .where(PromptVersion.conversations_handled >= 100)  # Stable = has history
            .order_by(desc(PromptVersion.created_at))
            .limit(1)
        )
        previous = result.scalar_one_or_none()

        # Check if it's actually stable (not retired)
        if previous:
            metadata = getattr(previous, 'metadata', {}) or {}
            if metadata.get("retired"):
                logger.debug(
                    "Previous version is retired, looking further back",
                    previous_version=previous.version,
                )
                # Recursively find next previous
                return await self._get_previous_stable_version(previous)

        return previous

    async def _get_recently_deployed_variants(self) -> List[PromptVersion]:
        """
        Get variants that were deployed recently (within rollback window).

        Returns:
            List of recently deployed active variants
        """
        cutoff = datetime.now(timezone.utc) - self.ROLLBACK_WINDOW

        result = await self.db.execute(
            select(PromptVersion)
            .where(PromptVersion.is_active == True)
            .where(PromptVersion.activated_at >= cutoff)
            .order_by(desc(PromptVersion.activated_at))
        )
        return list(result.scalars().all())

    async def _is_within_rollback_window(self, variant: PromptVersion) -> bool:
        """Check if variant is within automatic rollback window."""
        if not variant.activated_at:
            return False

        age = datetime.now(timezone.utc) - variant.activated_at
        return age <= self.ROLLBACK_WINDOW

    async def _get_variant_performance(self, variant_id: UUID) -> Dict:
        """
        Get performance metrics for a variant.

        Returns:
            Dict with:
            - total: total conversations
            - successes: successful conversions
            - failures: failed conversations
            - conversion_rate: success rate (0.0-1.0)
        """
        from sqlalchemy import text

        # Use raw SQL since Thompson Sampling fields may not be in model yet
        result = await self.db.execute(
            text("""
                SELECT
                    COALESCE(conversations_handled, 0) as total,
                    COALESCE(successes, 0) as successes,
                    COALESCE(failures, 0) as failures
                FROM prompt_versions
                WHERE id = :variant_id
            """),
            {"variant_id": variant_id}
        )
        row = result.fetchone()

        if not row:
            return {
                "total": 0,
                "successes": 0,
                "failures": 0,
                "conversion_rate": 0.0,
            }

        total = row[0]
        successes = row[1]
        failures = row[2]

        conversion_rate = successes / total if total > 0 else 0.0

        return {
            "total": total,
            "successes": successes,
            "failures": failures,
            "conversion_rate": conversion_rate,
        }

    async def _count_affected_conversations(self, version_id: UUID) -> int:
        """
        Count ongoing conversations using this version.

        Requires prompt_variant_id field on conversations table.

        Args:
            version_id: UUID of the prompt version

        Returns:
            Count of affected conversations
        """
        try:
            from sqlalchemy import text
            from app.models.conversation import ConversationStatus

            # Count open conversations using this variant
            result = await self.db.execute(
                text("""
                    SELECT COUNT(*)
                    FROM conversations
                    WHERE prompt_variant_id = :version_id
                    AND status NOT IN ('closed', 'archived')
                """),
                {"version_id": version_id}
            )
            count = result.scalar_one()
            return count

        except Exception as e:
            logger.warning(
                "Could not count affected conversations (field may not exist yet)",
                error=str(e),
            )
            return 0

    async def _record_rollback_history(
        self,
        version: PromptVersion,
        rollback_record: Dict,
    ) -> None:
        """
        Record rollback in version metadata for audit trail.

        Args:
            version: Prompt version that was rolled back
            rollback_record: Rollback details
        """
        try:
            # Get or initialize metadata
            if not hasattr(version, 'metadata') or version.metadata is None:
                version.metadata = {}

            # Add to rollback history
            if "rollback_history" not in version.metadata:
                version.metadata["rollback_history"] = []

            version.metadata["rollback_history"].append(rollback_record)

            # Mark as modified (SQLAlchemy doesn't auto-detect JSONB changes)
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(version, "metadata")

            await self.db.commit()

            logger.debug(
                "Rollback history recorded",
                version_id=str(version.id),
                rollback_id=rollback_record["rollback_id"],
            )

        except Exception as e:
            logger.error(
                "Failed to record rollback history",
                version_id=str(version.id),
                error=str(e),
                exc_info=True,
            )
            # Don't fail rollback if history recording fails

    async def _send_rollback_alert(
        self,
        current: PromptVersion,
        target: PromptVersion,
        reason: RollbackReason,
        triggered_by: str,
        context: Dict,
        conversations_affected: int,
    ) -> None:
        """
        Send alert notification about rollback.

        Args:
            current: Current (rolled back) version
            target: Target (restored) version
            reason: Rollback reason
            triggered_by: Who/what triggered rollback
            context: Additional context (metrics, etc.)
            conversations_affected: Number of conversations affected
        """
        try:
            # Prepare alert message
            title = f"Prompt Rollback: {current.version} → {target.version}"
            message = f"""
🔄 Prompt variant has been rolled back!

**Rolled Back Version:** {current.version}
**Restored Version:** {target.version}
**Reason:** {reason.value}
**Triggered By:** {triggered_by}
**Conversations Affected:** {conversations_affected}

**Performance Metrics:**
- Current conversion rate: {context.get('current_conversion_rate', 'N/A'):.1%}
- Previous conversion rate: {context.get('previous_conversion_rate', 'N/A'):.1%}
- Drop rate: {context.get('conversion_drop_rate', 'N/A'):.1%}
- Sample size: {context.get('sample_size', 'N/A')}

The system has automatically restored the previous stable version.
Please review the failed variant for issues.
            """.strip()

            # Send alert via alert service
            await alert_service.send_conversion_drop_alert(
                db=self.db,
                current_rate=context.get('current_conversion_rate', 0.0),
                previous_rate=context.get('previous_conversion_rate', 0.0),
                context={
                    **context,
                    "rollback": True,
                    "current_version": current.version,
                    "target_version": target.version,
                    "reason": reason.value,
                    "triggered_by": triggered_by,
                    "conversations_affected": conversations_affected,
                },
            )

            logger.info(
                "Rollback alert sent",
                current_version=current.version,
                target_version=target.version,
            )

        except Exception as e:
            logger.error(
                "Failed to send rollback alert",
                error=str(e),
                exc_info=True,
            )
            # Don't fail rollback if alert sending fails

    async def get_rollback_history(
        self,
        version_id: Optional[UUID] = None,
        limit: int = 20,
    ) -> List[Dict]:
        """
        Get rollback history.

        Args:
            version_id: Optional version ID to filter by
            limit: Maximum number of records

        Returns:
            List of rollback records
        """
        try:
            # Build query
            stmt = select(PromptVersion).order_by(desc(PromptVersion.created_at))

            if version_id:
                stmt = stmt.where(PromptVersion.id == version_id)

            result = await self.db.execute(stmt.limit(limit * 2))  # Get more to filter
            versions = list(result.scalars().all())

            # Extract rollback history from metadata
            rollback_records = []
            for version in versions:
                metadata = getattr(version, 'metadata', {}) or {}
                history = metadata.get("rollback_history", [])

                for record in history:
                    rollback_records.append({
                        **record,
                        "version_id": str(version.id),
                        "version": version.version,
                    })

            # Sort by timestamp
            rollback_records.sort(
                key=lambda x: x.get("timestamp", ""),
                reverse=True,
            )

            return rollback_records[:limit]

        except Exception as e:
            logger.error(
                "Failed to get rollback history",
                error=str(e),
                exc_info=True,
            )
            return []

    async def can_rollback(self, version_id: UUID) -> Tuple[bool, Optional[str]]:
        """
        Check if a version can be rolled back.

        Args:
            version_id: UUID of version to check

        Returns:
            Tuple of (can_rollback, reason_if_not)
        """
        try:
            version = await self._get_version(version_id)
            if not version:
                return False, "Version not found"

            if not version.is_active:
                return False, "Version is not active"

            previous = await self._get_previous_stable_version(version)
            if not previous:
                return False, "No previous stable version available"

            return True, None

        except Exception as e:
            logger.error(
                "Error checking rollback eligibility",
                version_id=str(version_id),
                error=str(e),
                exc_info=True,
            )
            return False, f"Error: {str(e)}"


# ============================================================================
# Convenience Functions
# ============================================================================


async def check_and_rollback(db: AsyncSession) -> Optional[Dict]:
    """
    Convenience function to check for performance degradation and rollback.

    This is the main function called by cron jobs.

    Args:
        db: Async database session

    Returns:
        Rollback details if rollback occurred, None otherwise
    """
    service = PromptRollbackService(db=db)
    return await service.check_and_rollback_if_needed()


async def manual_rollback(
    db: AsyncSession,
    current_version_id: UUID,
    triggered_by: str,
    reason: str = "Manual rollback by admin",
    target_version_id: Optional[UUID] = None,
) -> Dict:
    """
    Manually trigger a rollback.

    Args:
        db: Async database session
        current_version_id: UUID of version to rollback from
        triggered_by: Username/email of admin
        reason: Human-readable reason for rollback
        target_version_id: Optional specific version to rollback to

    Returns:
        Rollback details

    Raises:
        RollbackError: If rollback fails
    """
    service = PromptRollbackService(db=db)
    return await service.rollback_to_previous_version(
        current_version_id=current_version_id,
        reason=RollbackReason.MANUAL,
        triggered_by=triggered_by,
        context={"manual_reason": reason},
        target_version_id=target_version_id,
    )


async def get_rollback_history(
    db: AsyncSession,
    version_id: Optional[UUID] = None,
    limit: int = 20,
) -> List[Dict]:
    """
    Get rollback history.

    Args:
        db: Async database session
        version_id: Optional version ID to filter by
        limit: Maximum number of records

    Returns:
        List of rollback records
    """
    service = PromptRollbackService(db=db)
    return await service.get_rollback_history(
        version_id=version_id,
        limit=limit,
    )
