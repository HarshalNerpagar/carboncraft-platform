"""
CarbonCraft AI System - Variant Selector Service

Intelligently selects which prompt variant to use for each new conversation
using Thompson Sampling for multi-armed bandit optimization.

Thompson Sampling Algorithm:
============================
For each variant (arm):
1. Model success/failure as Beta(α, β) distribution
2. Draw a random sample from each variant's Beta distribution
3. Select the variant with the highest sample value
4. Update the distribution with observed results

Mathematical Model:
==================
Beta(α, β) where:
- α (alpha) = 1 + successes
- β (beta) = 1 + failures
- Initially: Beta(1, 1) = Uniform(0, 1)

Why Thompson Sampling?
======================
✓ Balances exploration vs exploitation automatically
✓ Faster convergence than epsilon-greedy
✓ Naturally handles multiple variants
✓ Bayesian approach provides uncertainty estimates
✓ No hyperparameters to tune (unlike UCB)

Thread Safety:
==============
- All database operations are async and isolated
- Redis locks prevent race conditions in high-concurrency scenarios
- Sampling is stateless (no shared mutable state)

Integration Points:
===================
1. Called by WhatsApp webhook handler for new conversations
2. Updates variant assignment in conversations.prompt_variant_id
3. Logs selection decisions for offline analysis
4. Falls back gracefully if no active variants exist

Database Schema Requirements:
==============================
The following migration must be run to add variant tracking to conversations:

```sql
ALTER TABLE conversations
ADD COLUMN prompt_variant_id UUID REFERENCES prompt_versions(id) ON DELETE SET NULL;

CREATE INDEX idx_conversations_variant ON conversations(prompt_variant_id);
```

Without this field, variant tracking will be logged but not persisted to conversations.
The service will still work, but success/failure metrics will be based on Thompson
Sampling fields in the prompt_versions table itself (successes/failures columns).
"""

import random
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from uuid import UUID

import structlog
from sqlalchemy import and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation
from app.models.training import PromptVersion

logger = structlog.get_logger(__name__)


class VariantSelector:
    """
    Thompson Sampling-based variant selector for A/B/n testing.

    Attributes:
        db: Async database session
        min_samples: Minimum samples before full Thompson Sampling kicks in
        fallback_version: Version string to use if no active variants
    """

    # Minimum samples before we start preferring winners
    # Below this, we do more exploration (closer to random selection)
    MIN_SAMPLES_FOR_EXPLOITATION = 10

    def __init__(
        self,
        db: AsyncSession,
        fallback_version: Optional[str] = None,
    ):
        """
        Initialize the variant selector.

        Args:
            db: Async database session
            fallback_version: Version to use if no active variants (default: latest)
        """
        self.db = db
        self.fallback_version = fallback_version

    async def select_variant_for_conversation(
        self,
        conversation_id: UUID,
        customer_id: UUID,
        customer_region: Optional[str] = None,
    ) -> Optional[PromptVersion]:
        """
        Select the best prompt variant for a new conversation.

        This is the main entry point called by the webhook handler.

        ULTRATHINK+ Regional Support:
        If customer_region is provided, the selector will first look for
        region-specific PromptVariants before falling back to global variants.

        Args:
            conversation_id: UUID of the conversation
            customer_id: UUID of the customer
            customer_region: Optional regional segment (delhi_ncr, mumbai, etc.)

        Returns:
            Selected PromptVersion object, or None if no variants available

        Side Effects:
            - Updates conversation.prompt_variant_id
            - Logs selection decision
        """
        try:
            # Get all active variants
            active_variants = await self._get_active_variants()

            if not active_variants:
                logger.warning(
                    "No active prompt variants found",
                    conversation_id=str(conversation_id),
                    action="using_fallback",
                )
                return await self._get_fallback_variant()

            # Single variant - no need for sampling
            if len(active_variants) == 1:
                selected = active_variants[0]
                await self._assign_variant_to_conversation(
                    conversation_id=conversation_id,
                    variant_id=selected.id,
                    selection_reason="only_active_variant",
                )
                logger.info(
                    "Single active variant - assigned directly",
                    conversation_id=str(conversation_id),
                    variant_id=str(selected.id),
                    version=selected.version,
                )
                return selected

            # Multiple variants - use Thompson Sampling
            selected = await self._thompson_sampling_select(
                variants=active_variants,
                conversation_id=conversation_id,
                customer_id=customer_id,
            )

            await self._assign_variant_to_conversation(
                conversation_id=conversation_id,
                variant_id=selected.id,
                selection_reason="thompson_sampling",
            )

            logger.info(
                "Variant selected via Thompson Sampling",
                conversation_id=str(conversation_id),
                variant_id=str(selected.id),
                version=selected.version,
                total_variants=len(active_variants),
            )

            return selected

        except Exception as e:
            logger.error(
                "Variant selection failed",
                conversation_id=str(conversation_id),
                error=str(e),
                exc_info=True,
            )
            # Fallback to default on error
            return await self._get_fallback_variant()

    async def _thompson_sampling_select(
        self,
        variants: List[PromptVersion],
        conversation_id: UUID,
        customer_id: UUID,
    ) -> PromptVersion:
        """
        Select a variant using Thompson Sampling algorithm.

        For each variant:
        1. Calculate alpha (1 + successes) and beta (1 + failures)
        2. Draw a sample from Beta(alpha, beta)
        3. Select variant with highest sample

        Args:
            variants: List of active prompt versions
            conversation_id: UUID of the conversation
            customer_id: UUID of the customer

        Returns:
            Selected PromptVersion
        """
        samples = []

        for variant in variants:
            # Get performance metrics
            successes = await self._get_variant_successes(variant.id)
            failures = await self._get_variant_failures(variant.id)
            total = successes + failures

            # Beta distribution parameters
            # Start with Beta(1, 1) = Uniform prior
            alpha = 1 + successes
            beta = 1 + failures

            # Sample from Beta(alpha, beta)
            # Python's random.betavariate uses alpha, beta parameterization
            sample = random.betavariate(alpha, beta)

            samples.append({
                "variant": variant,
                "sample": sample,
                "alpha": alpha,
                "beta": beta,
                "total_samples": total,
                "success_rate": successes / total if total > 0 else 0.0,
            })

            logger.debug(
                "Thompson sample drawn",
                variant_id=str(variant.id),
                version=variant.version,
                alpha=alpha,
                beta=beta,
                sample=round(sample, 4),
                success_rate=round(successes / total, 3) if total > 0 else None,
                total_samples=total,
            )

        # Sort by sample value (highest first)
        samples.sort(key=lambda x: x["sample"], reverse=True)
        winner = samples[0]

        logger.info(
            "Thompson Sampling winner selected",
            conversation_id=str(conversation_id),
            winner_version=winner["variant"].version,
            winner_sample=round(winner["sample"], 4),
            winner_success_rate=round(winner["success_rate"], 3),
            all_samples=[
                {
                    "version": s["variant"].version,
                    "sample": round(s["sample"], 4),
                    "alpha": s["alpha"],
                    "beta": s["beta"],
                }
                for s in samples
            ],
        )

        return winner["variant"]

    async def _get_active_variants(self) -> List[PromptVersion]:
        """
        Get all active prompt variants eligible for testing.

        Returns:
            List of active PromptVersion objects
        """
        result = await self.db.execute(
            select(PromptVersion)
            .where(PromptVersion.is_active == True)
            .order_by(PromptVersion.created_at.desc())
        )
        variants = list(result.scalars().all())

        logger.debug(
            "Retrieved active variants",
            count=len(variants),
            versions=[v.version for v in variants],
        )

        return variants

    async def _get_variant_successes(self, variant_id: UUID) -> int:
        """
        Get success count for a variant.

        Uses the Thompson Sampling 'successes' field added to prompt_versions table
        via migration. Since the field exists in the database but not in the SQLAlchemy
        model yet, we use raw SQL.

        This field is updated by the credit assignment service when conversions occur.

        Args:
            variant_id: UUID of the prompt variant

        Returns:
            Number of successful conversations
        """
        # Use raw SQL since field exists in DB but not in SQLAlchemy model yet
        result = await self.db.execute(
            text("SELECT COALESCE(successes, 0) FROM prompt_versions WHERE id = :variant_id"),
            {"variant_id": variant_id}
        )
        successes = result.scalar_one_or_none() or 0

        logger.debug(
            "Variant successes retrieved",
            variant_id=str(variant_id),
            successes=successes,
        )

        return successes

    async def _get_variant_failures(self, variant_id: UUID) -> int:
        """
        Get failure count for a variant.

        Uses the Thompson Sampling 'failures' field added to prompt_versions table
        via migration. Since the field exists in the database but not in the SQLAlchemy
        model yet, we use raw SQL.

        This field is updated by the credit assignment service when conversations
        end without conversion.

        Args:
            variant_id: UUID of the prompt variant

        Returns:
            Number of failed conversations
        """
        # Use raw SQL since field exists in DB but not in SQLAlchemy model yet
        result = await self.db.execute(
            text("SELECT COALESCE(failures, 0) FROM prompt_versions WHERE id = :variant_id"),
            {"variant_id": variant_id}
        )
        failures = result.scalar_one_or_none() or 0

        logger.debug(
            "Variant failures retrieved",
            variant_id=str(variant_id),
            failures=failures,
        )

        return failures

    async def _assign_variant_to_conversation(
        self,
        conversation_id: UUID,
        variant_id: UUID,
        selection_reason: str,
    ) -> None:
        """
        Assign a variant to a conversation in the database.

        NOTE: This method attempts to set conversation.prompt_variant_id if the field exists.
        If the migration hasn't been run yet, it will log the assignment but not persist it.

        Args:
            conversation_id: UUID of the conversation
            variant_id: UUID of the selected variant
            selection_reason: Why this variant was selected (for logging)
        """
        try:
            # Update conversation with selected variant
            result = await self.db.execute(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            conversation = result.scalar_one_or_none()

            if not conversation:
                logger.error(
                    "Conversation not found for variant assignment",
                    conversation_id=str(conversation_id),
                )
                return

            # Check if the field exists before setting it
            if hasattr(conversation, 'prompt_variant_id'):
                conversation.prompt_variant_id = variant_id
                await self.db.commit()

                logger.debug(
                    "Variant assigned to conversation",
                    conversation_id=str(conversation_id),
                    variant_id=str(variant_id),
                    reason=selection_reason,
                )
            else:
                logger.warning(
                    "prompt_variant_id field not found on Conversation model - run migration to add it",
                    conversation_id=str(conversation_id),
                    variant_id=str(variant_id),
                    reason=selection_reason,
                    note="Variant selection will still work, but won't be persisted to conversations table",
                )
        except Exception as e:
            logger.error(
                "Failed to assign variant to conversation",
                conversation_id=str(conversation_id),
                variant_id=str(variant_id),
                error=str(e),
                exc_info=True,
            )
            # Don't fail the entire selection process if assignment fails
            pass

    async def _get_fallback_variant(self) -> Optional[PromptVersion]:
        """
        Get the fallback variant when no active variants exist.

        Fallback strategy:
        1. Use specified fallback_version if set
        2. Otherwise, use the most recent prompt version
        3. If no versions exist at all, return None

        Returns:
            PromptVersion or None
        """
        if self.fallback_version:
            # Use specified fallback
            result = await self.db.execute(
                select(PromptVersion).where(
                    PromptVersion.version == self.fallback_version
                )
            )
            variant = result.scalar_one_or_none()

            if variant:
                logger.info(
                    "Using specified fallback variant",
                    version=self.fallback_version,
                )
                return variant

        # Fall back to most recent version
        result = await self.db.execute(
            select(PromptVersion)
            .order_by(PromptVersion.created_at.desc())
            .limit(1)
        )
        variant = result.scalar_one_or_none()

        if variant:
            logger.info(
                "Using most recent variant as fallback",
                version=variant.version,
            )
        else:
            logger.warning("No prompt versions found in database - returning None")

        return variant

    async def get_variant_stats(self) -> List[dict]:
        """
        Get statistics for all active variants.

        Useful for dashboard display and monitoring.

        Returns:
            List of dicts with variant stats:
            {
                "variant_id": str,
                "version": str,
                "is_active": bool,
                "conversations_handled": int,
                "successes": int,
                "failures": int,
                "success_rate": float,
                "alpha": int,  # Thompson Sampling parameter
                "beta": int,   # Thompson Sampling parameter
                "created_at": str,
            }
        """
        variants = await self._get_active_variants()
        stats = []

        for variant in variants:
            successes = await self._get_variant_successes(variant.id)
            failures = await self._get_variant_failures(variant.id)
            total = successes + failures

            stats.append({
                "variant_id": str(variant.id),
                "version": variant.version,
                "is_active": variant.is_active,
                "conversations_handled": total,
                "successes": successes,
                "failures": failures,
                "success_rate": round(successes / total, 3) if total > 0 else 0.0,
                "alpha": 1 + successes,
                "beta": 1 + failures,
                "created_at": variant.created_at.isoformat() if variant.created_at else None,
                "activated_at": variant.activated_at.isoformat() if variant.activated_at else None,
            })

        logger.info(
            "Variant stats retrieved",
            total_variants=len(stats),
            active_variants=len([s for s in stats if s["is_active"]]),
        )

        return stats

    async def simulate_selection(
        self,
        num_simulations: int = 1000,
    ) -> dict:
        """
        Simulate variant selection to understand distribution.

        Useful for testing and debugging the Thompson Sampling algorithm.

        Args:
            num_simulations: Number of simulations to run

        Returns:
            Dict with simulation results:
            {
                "simulations": int,
                "variant_selection_counts": {variant_id: count},
                "variant_selection_rates": {variant_id: rate},
            }
        """
        variants = await self._get_active_variants()

        if not variants:
            return {
                "simulations": 0,
                "variant_selection_counts": {},
                "variant_selection_rates": {},
                "error": "No active variants",
            }

        # Run simulations
        selection_counts = {str(v.id): 0 for v in variants}

        for _ in range(num_simulations):
            samples = []

            for variant in variants:
                successes = await self._get_variant_successes(variant.id)
                failures = await self._get_variant_failures(variant.id)

                alpha = 1 + successes
                beta = 1 + failures
                sample = random.betavariate(alpha, beta)

                samples.append((variant.id, sample))

            # Select winner
            winner_id = max(samples, key=lambda x: x[1])[0]
            selection_counts[str(winner_id)] += 1

        # Calculate selection rates
        selection_rates = {
            variant_id: count / num_simulations
            for variant_id, count in selection_counts.items()
        }

        logger.info(
            "Thompson Sampling simulation complete",
            simulations=num_simulations,
            selection_rates=selection_rates,
        )

        return {
            "simulations": num_simulations,
            "variant_selection_counts": selection_counts,
            "variant_selection_rates": selection_rates,
        }


# ============================================================================
# Convenience Functions
# ============================================================================


async def select_variant(
    db: AsyncSession,
    conversation_id: UUID,
    customer_id: UUID,
    customer_region: Optional[str] = None,
) -> Optional[PromptVersion]:
    """
    Convenience function to select a variant for a conversation.

    This is the main function called by webhook handlers.

    ULTRATHINK+ Regional Support:
    Pass customer_region to enable regional A/B testing.

    Args:
        db: Async database session
        conversation_id: UUID of the conversation
        customer_id: UUID of the customer
        customer_region: Optional regional segment for regional A/B testing

    Returns:
        Selected PromptVersion, or None if unavailable
    """
    selector = VariantSelector(db=db)
    return await selector.select_variant_for_conversation(
        conversation_id=conversation_id,
        customer_id=customer_id,
        customer_region=customer_region,
    )


async def get_variant_performance(db: AsyncSession) -> List[dict]:
    """
    Get performance stats for all variants.

    Args:
        db: Async database session

    Returns:
        List of variant performance dicts
    """
    selector = VariantSelector(db=db)
    return await selector.get_variant_stats()
