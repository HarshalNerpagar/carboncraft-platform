#!/usr/bin/env python3
"""
CarbonCraft AI System - Prompt Variant Deployment Script

CLI tool to manually deploy a prompt variant to production.

Features:
- Deploy by variant ID or variant name
- Validates variant exists and has minimum confidence (>60%)
- Sets variant as active, retires old variants
- Updates Claude Agent service prompt (if configured)
- Logs deployment in database
- Sends notification to admin

Usage:
    # Deploy by variant ID
    docker exec carboncraft_backend python /opt/carboncraft/scripts/deploy_prompt_variant.py --variant-id abc-123

    # Deploy by variant name
    docker exec carboncraft_backend python /opt/carboncraft/scripts/deploy_prompt_variant.py --variant-name "control"

    # Skip confidence check (emergency override)
    docker exec carboncraft_backend python /opt/carboncraft/scripts/deploy_prompt_variant.py --variant-id abc-123 --force

    # Dry run (validate only, don't deploy)
    docker exec carboncraft_backend python /opt/carboncraft/scripts/deploy_prompt_variant.py --variant-id abc-123 --dry-run

Prerequisites:
    - Database must be accessible
    - Variant must exist in prompt_variants table
    - Admin notification channel must be configured (optional)
"""

import argparse
import asyncio
import logging
import sys
from datetime import datetime
from typing import Optional
from uuid import UUID

# Add backend to Python path
sys.path.insert(0, '/app')

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_session_maker
from app.models.prompt_variant import PromptVariant
from app.models.training import PromptVersion
from app.models.learning_alert import (
    LearningAlert,
    AlertType,
    AlertSeverity,
    AlertStatus,
    AlertChannel,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


class PromptVariantDeployer:
    """
    Handles deployment of prompt variants to production.

    Responsibilities:
    - Validation of variant readiness
    - Database updates for activation
    - Notification to admins
    - Logging of deployment events
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    async def deploy_variant(
        self,
        variant_id: Optional[UUID] = None,
        variant_name: Optional[str] = None,
        min_confidence: float = 0.6,
        force: bool = False,
        dry_run: bool = False
    ) -> bool:
        """
        Deploy a prompt variant to production.

        Args:
            variant_id: UUID of variant to deploy
            variant_name: Name of variant to deploy (alternative to ID)
            min_confidence: Minimum confidence score required (0.0-1.0)
            force: Skip validation checks
            dry_run: Validate but don't actually deploy

        Returns:
            True if deployment successful, False otherwise
        """
        try:
            # Step 1: Find the variant
            logger.info("=" * 60)
            logger.info("PROMPT VARIANT DEPLOYMENT")
            logger.info("=" * 60)

            variant = await self._find_variant(variant_id, variant_name)
            if not variant:
                logger.error("❌ Variant not found")
                return False

            logger.info(f"✓ Found variant: {variant.variant_name} (ID: {variant.id})")

            # Step 2: Validate variant
            if not force:
                validation_ok = await self._validate_variant(variant, min_confidence)
                if not validation_ok:
                    logger.error("❌ Validation failed. Use --force to override.")
                    return False
            else:
                logger.warning("⚠️  FORCE mode enabled - skipping validation checks")

            # Step 3: Get prompt version
            prompt_version = await self._get_prompt_version(variant.prompt_version_id)
            if not prompt_version:
                logger.error("❌ Associated prompt version not found")
                return False

            logger.info(f"✓ Associated prompt version: {prompt_version.version}")

            # Step 4: Dry run check
            if dry_run:
                logger.info("\n" + "=" * 60)
                logger.info("DRY RUN MODE - No changes will be made")
                logger.info("=" * 60)
                logger.info(f"Would deploy variant: {variant.variant_name}")
                logger.info(f"Would activate prompt version: {prompt_version.version}")
                logger.info(f"Would retire current active variants/versions")
                return True

            # Step 5: Retire current active variants/versions
            await self._retire_active_variants(variant.prompt_version_id)
            await self._retire_active_prompt_versions()

            # Step 6: Activate the variant
            await self._activate_variant(variant)

            # Step 7: Activate the prompt version
            await self._activate_prompt_version(prompt_version)

            # Step 8: Update Claude Agent service (if configured)
            await self._update_claude_agent_prompt(prompt_version)

            # Step 9: Log deployment
            await self._log_deployment(variant, prompt_version)

            # Step 10: Send notification
            await self._send_notification(variant, prompt_version)

            logger.info("\n" + "=" * 60)
            logger.info("✅ DEPLOYMENT SUCCESSFUL")
            logger.info("=" * 60)
            logger.info(f"Variant: {variant.variant_name}")
            logger.info(f"Version: {prompt_version.version}")
            logger.info(f"Deployed at: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}")

            return True

        except Exception as e:
            logger.error(f"❌ Deployment failed with error: {e}")
            logger.exception("Full traceback:")
            return False

    # ========================================================================
    # VARIANT LOOKUP
    # ========================================================================

    async def _find_variant(
        self,
        variant_id: Optional[UUID],
        variant_name: Optional[str]
    ) -> Optional[PromptVariant]:
        """
        Find variant by ID or name.

        Args:
            variant_id: UUID of variant
            variant_name: Name of variant

        Returns:
            PromptVariant or None
        """
        if not variant_id and not variant_name:
            logger.error("Must provide either --variant-id or --variant-name")
            return None

        if variant_id:
            result = await self.db.execute(
                select(PromptVariant).where(PromptVariant.id == variant_id)
            )
            return result.scalar_one_or_none()
        else:
            # Find by name - get most recent if multiple matches
            result = await self.db.execute(
                select(PromptVariant)
                .where(PromptVariant.variant_name == variant_name)
                .order_by(PromptVariant.created_at.desc())
                .limit(1)
            )
            return result.scalar_one_or_none()

    # ========================================================================
    # VALIDATION
    # ========================================================================

    async def _validate_variant(
        self,
        variant: PromptVariant,
        min_confidence: float
    ) -> bool:
        """
        Validate variant is ready for deployment.

        Checks:
        - Variant is not already active
        - Has sufficient sample size (30+ uses)
        - Meets minimum confidence threshold
        - Has acceptable conversion rate

        Args:
            variant: Variant to validate
            min_confidence: Minimum confidence score

        Returns:
            True if validation passes
        """
        logger.info("\nValidating variant...")

        # Check if already active
        if variant.is_active and variant.is_winner:
            logger.warning("⚠️  Variant is already active and marked as winner")
            response = input("Deploy anyway? (yes/no): ")
            if response.lower() != "yes":
                return False

        # Check sample size
        if variant.total_uses < 30:
            logger.error(
                f"❌ Insufficient sample size: {variant.total_uses} uses "
                f"(minimum 30 required for statistical significance)"
            )
            return False

        logger.info(f"✓ Sample size: {variant.total_uses} uses")

        # Check conversion rate exists
        if variant.conversion_rate is None:
            logger.error("❌ No conversion rate data available")
            return False

        logger.info(f"✓ Conversion rate: {variant.conversion_rate:.1%}")

        # Check confidence score
        if variant.confidence_score is not None:
            if variant.confidence_score < min_confidence:
                logger.error(
                    f"❌ Confidence score too low: {variant.confidence_score:.1%} "
                    f"(minimum {min_confidence:.1%} required)"
                )
                return False

            logger.info(f"✓ Confidence score: {variant.confidence_score:.1%}")
        else:
            logger.warning("⚠️  No confidence score calculated")

        # Check success/failure counts
        total_outcomes = variant.success_count + variant.failure_count
        if total_outcomes == 0:
            logger.error("❌ No outcome data (0 successes + 0 failures)")
            return False

        logger.info(
            f"✓ Outcomes: {variant.success_count} successes, "
            f"{variant.failure_count} failures"
        )

        # All checks passed
        logger.info("✓ All validation checks passed")
        return True

    # ========================================================================
    # PROMPT VERSION LOOKUP
    # ========================================================================

    async def _get_prompt_version(
        self,
        version_id: UUID
    ) -> Optional[PromptVersion]:
        """Get prompt version by ID."""
        result = await self.db.execute(
            select(PromptVersion).where(PromptVersion.id == version_id)
        )
        return result.scalar_one_or_none()

    # ========================================================================
    # RETIREMENT
    # ========================================================================

    async def _retire_active_variants(self, prompt_version_id: UUID) -> None:
        """
        Retire all active variants for this prompt version.

        Args:
            prompt_version_id: Prompt version ID
        """
        logger.info("\nRetiring current active variants...")

        result = await self.db.execute(
            update(PromptVariant)
            .where(PromptVariant.prompt_version_id == prompt_version_id)
            .where(PromptVariant.is_active == True)
            .values(
                is_active=False,
                retired_at=datetime.utcnow()
            )
        )

        retired_count = result.rowcount
        if retired_count > 0:
            logger.info(f"✓ Retired {retired_count} active variant(s)")
        else:
            logger.info("✓ No active variants to retire")

        await self.db.commit()

    async def _retire_active_prompt_versions(self) -> None:
        """Retire all currently active prompt versions."""
        logger.info("Retiring current active prompt versions...")

        result = await self.db.execute(
            update(PromptVersion)
            .where(PromptVersion.is_active == True)
            .values(
                is_active=False,
                deactivated_at=datetime.utcnow()
            )
        )

        retired_count = result.rowcount
        if retired_count > 0:
            logger.info(f"✓ Retired {retired_count} active prompt version(s)")
        else:
            logger.info("✓ No active prompt versions to retire")

        await self.db.commit()

    # ========================================================================
    # ACTIVATION
    # ========================================================================

    async def _activate_variant(self, variant: PromptVariant) -> None:
        """
        Mark variant as active and winner.

        Args:
            variant: Variant to activate
        """
        logger.info(f"\nActivating variant '{variant.variant_name}'...")

        variant.is_active = True
        variant.is_winner = True
        variant.activated_at = datetime.utcnow()

        await self.db.commit()
        await self.db.refresh(variant)

        logger.info("✓ Variant activated")

    async def _activate_prompt_version(self, prompt_version: PromptVersion) -> None:
        """
        Mark prompt version as active.

        Args:
            prompt_version: Prompt version to activate
        """
        logger.info(f"Activating prompt version {prompt_version.version}...")

        prompt_version.is_active = True
        prompt_version.activated_at = datetime.utcnow()

        await self.db.commit()
        await self.db.refresh(prompt_version)

        logger.info("✓ Prompt version activated")

    # ========================================================================
    # CLAUDE AGENT UPDATE
    # ========================================================================

    async def _update_claude_agent_prompt(
        self,
        prompt_version: PromptVersion
    ) -> None:
        """
        Update Claude Agent service with new prompt.

        Note: This is a placeholder. Actual implementation depends on
        how your Claude Agent service is configured.

        Options:
        1. Write to shared volume/file that Claude Agent reads
        2. Make API call to Claude Agent's update endpoint
        3. Restart Claude Agent service with new environment variable
        4. Use Redis pub/sub to notify Claude Agent

        Args:
            prompt_version: Prompt version with new system prompt
        """
        logger.info("\nUpdating Claude Agent service...")

        # Check if Claude Agent is configured
        if not settings.use_claude_agent:
            logger.info("✓ Claude Agent not enabled - skipping update")
            return

        try:
            # TODO: Implement actual Claude Agent update mechanism
            # For now, we'll just log that it should be updated

            logger.warning(
                "⚠️  Claude Agent update not implemented yet. "
                "Manual restart may be required to pick up new prompt."
            )

            # Placeholder for future implementation
            # await self._write_prompt_to_shared_volume(prompt_version)
            # OR
            # await self._notify_claude_agent_via_api(prompt_version)
            # OR
            # await self._publish_prompt_update_to_redis(prompt_version)

        except Exception as e:
            logger.error(f"⚠️  Failed to update Claude Agent: {e}")
            logger.warning("Deployment will continue, but manual update may be needed")

    # ========================================================================
    # LOGGING
    # ========================================================================

    async def _log_deployment(
        self,
        variant: PromptVariant,
        prompt_version: PromptVersion
    ) -> None:
        """
        Log deployment event in database.

        Creates a LearningAlert record for audit trail.

        Args:
            variant: Deployed variant
            prompt_version: Deployed prompt version
        """
        logger.info("\nLogging deployment...")

        alert = LearningAlert(
            alert_type=AlertType.VARIANT_CONVERGENCE,
            severity=AlertSeverity.INFO,
            title=f"Prompt Variant Deployed: {variant.variant_name}",
            message=(
                f"Prompt variant '{variant.variant_name}' from version "
                f"{prompt_version.version} has been deployed to production.\n\n"
                f"Performance metrics:\n"
                f"- Conversion rate: {variant.conversion_rate:.1%}\n"
                f"- Total uses: {variant.total_uses}\n"
                f"- Confidence: {variant.confidence_score:.1%}\n"
                f"- Success/Failure: {variant.success_count}/{variant.failure_count}"
            ),
            context={
                "variant_id": str(variant.id),
                "variant_name": variant.variant_name,
                "prompt_version_id": str(prompt_version.id),
                "prompt_version": prompt_version.version,
                "conversion_rate": variant.conversion_rate,
                "total_uses": variant.total_uses,
                "confidence_score": variant.confidence_score,
                "success_count": variant.success_count,
                "failure_count": variant.failure_count,
                "deployed_at": datetime.utcnow().isoformat(),
                "deployed_by": "manual_deployment_script",
            },
            prompt_version_id=prompt_version.id,
            status=AlertStatus.SENT,
            channels_sent=[AlertChannel.DATABASE.value],
            sent_at=datetime.utcnow(),
        )

        self.db.add(alert)
        await self.db.commit()

        logger.info("✓ Deployment logged to database")

    # ========================================================================
    # NOTIFICATIONS
    # ========================================================================

    async def _send_notification(
        self,
        variant: PromptVariant,
        prompt_version: PromptVersion
    ) -> None:
        """
        Send notification to admin about deployment.

        Notification channels:
        - Email (if configured)
        - Slack (if configured)
        - WhatsApp (if configured)

        Args:
            variant: Deployed variant
            prompt_version: Deployed prompt version
        """
        logger.info("\nSending admin notification...")

        notification_message = (
            f"🚀 *Prompt Variant Deployed*\n\n"
            f"*Variant:* {variant.variant_name}\n"
            f"*Version:* {prompt_version.version}\n"
            f"*Conversion Rate:* {variant.conversion_rate:.1%}\n"
            f"*Total Uses:* {variant.total_uses}\n"
            f"*Confidence:* {variant.confidence_score:.1%}\n\n"
            f"*Deployed at:* {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}\n"
            f"*Deployed by:* Manual deployment script"
        )

        # TODO: Implement actual notification sending
        # For now, just log that notification should be sent

        logger.info("✓ Notification prepared (sending not implemented)")
        logger.info(f"\nNotification message:\n{notification_message}")

        # Placeholder for future implementation
        # await self._send_email_notification(notification_message)
        # await self._send_slack_notification(notification_message)
        # await self._send_whatsapp_notification(notification_message)


# ============================================================================
# CLI INTERFACE
# ============================================================================

async def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Deploy a prompt variant to production",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Deploy by variant ID
  %(prog)s --variant-id abc-123-def-456

  # Deploy by variant name
  %(prog)s --variant-name "control"

  # Force deployment (skip validation)
  %(prog)s --variant-id abc-123 --force

  # Dry run (validate only)
  %(prog)s --variant-id abc-123 --dry-run

  # Custom confidence threshold
  %(prog)s --variant-id abc-123 --min-confidence 0.7
        """
    )

    # Variant selection (mutually exclusive)
    variant_group = parser.add_mutually_exclusive_group(required=True)
    variant_group.add_argument(
        '--variant-id',
        type=str,
        help='UUID of the variant to deploy'
    )
    variant_group.add_argument(
        '--variant-name',
        type=str,
        help='Name of the variant to deploy (e.g., "control", "variant_a")'
    )

    # Validation options
    parser.add_argument(
        '--min-confidence',
        type=float,
        default=0.6,
        help='Minimum confidence score required (0.0-1.0, default: 0.6)'
    )
    parser.add_argument(
        '--force',
        action='store_true',
        help='Skip validation checks (use with caution)'
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Validate but do not deploy'
    )

    # Logging
    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )

    args = parser.parse_args()

    # Configure logging level
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    # Convert variant_id to UUID if provided
    variant_id = None
    if args.variant_id:
        try:
            variant_id = UUID(args.variant_id)
        except ValueError:
            logger.error(f"Invalid UUID format: {args.variant_id}")
            return 1

    # Validate confidence range
    if not 0.0 <= args.min_confidence <= 1.0:
        logger.error(
            f"Invalid confidence value: {args.min_confidence}. "
            "Must be between 0.0 and 1.0"
        )
        return 1

    # Create database session
    async with async_session_maker() as db:
        deployer = PromptVariantDeployer(db)

        # Deploy variant
        success = await deployer.deploy_variant(
            variant_id=variant_id,
            variant_name=args.variant_name,
            min_confidence=args.min_confidence,
            force=args.force,
            dry_run=args.dry_run
        )

        return 0 if success else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
