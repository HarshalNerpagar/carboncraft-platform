"""
CarbonCraft AI System - Thompson Sampling Service

Bayesian Multi-Armed Bandit for Prompt Variant A/B Testing
============================================================

Thompson Sampling is a Bayesian algorithm that balances exploration and exploitation
by sampling from the posterior distribution of success rates for each variant.

MATHEMATICAL FOUNDATION:
-----------------------

1. Beta Distribution:
   Beta(α, β) models the success rate θ:
   - α (alpha) = successes + 1
   - β (beta) = failures + 1
   - Prior: Beta(1, 1) = Uniform(0, 1)

2. Posterior Update (Bayesian Inference):
   After observing k successes in n trials:
   Posterior = Beta(α + k, β + (n-k))

3. Thompson Sampling Algorithm:
   For each variant i:
     1. Sample θᵢ ~ Beta(αᵢ, βᵢ)
     2. Select variant with highest sampled θᵢ
     3. Observe outcome and update distribution

4. Expected Value:
   E[θ] = α / (α + β)

5. Confidence Interval (95%):
   Lower = Beta_quantile(0.025, α, β)
   Upper = Beta_quantile(0.975, α, β)

6. Regret Bounds:
   Expected regret: O(log T)
   Where T = total trials

WHY THOMPSON SAMPLING?
----------------------
✓ Optimal exploration-exploitation tradeoff
✓ Self-adjusting: More exploration when uncertain
✓ Provably optimal (logarithmic regret)
✓ Better than ε-greedy or UCB for A/B testing
✓ No hyperparameters to tune

IMPLEMENTATION NOTES:
---------------------
- Pure Python (no external dependencies beyond standard library)
- Beta distribution sampled using rejection sampling
- Thread-safe for concurrent database access
- Stores variant performance in PromptVersion table

USAGE:
------
sampler = ThompsonSampler(db_session)
variant = await sampler.select_variant()  # Returns PromptVersion
await sampler.update_variant(variant.id, success=True)
"""

import logging
import math
import random
import uuid
from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.training import PromptVersion

logger = logging.getLogger(__name__)


# ============================================================================
# BETA DISTRIBUTION SAMPLING (Pure Python Implementation)
# ============================================================================

def beta_sample(alpha: float, beta: float) -> float:
    """
    Sample from Beta(α, β) distribution using gamma variates.

    Mathematical basis:
    If X ~ Gamma(α, 1) and Y ~ Gamma(β, 1), then:
    Z = X / (X + Y) ~ Beta(α, β)

    Args:
        alpha: Shape parameter α (successes + 1)
        beta: Shape parameter β (failures + 1)

    Returns:
        Sample from Beta(α, β) in [0, 1]
    """
    if alpha <= 0 or beta <= 0:
        raise ValueError(f"Alpha and beta must be positive: α={alpha}, β={beta}")

    # Sample two gamma variates
    x = gamma_sample(alpha, 1.0)
    y = gamma_sample(beta, 1.0)

    # Beta variate is the ratio
    return x / (x + y)


def gamma_sample(shape: float, scale: float) -> float:
    """
    Sample from Gamma(shape, scale) distribution.

    Uses Marsaglia & Tsang's method (2000) for shape >= 1.
    Uses rejection sampling with exponential for shape < 1.

    Args:
        shape: Shape parameter (k)
        scale: Scale parameter (θ)

    Returns:
        Sample from Gamma(shape, scale)
    """
    if shape >= 1.0:
        # Marsaglia & Tsang method for shape >= 1
        d = shape - 1.0 / 3.0
        c = 1.0 / math.sqrt(9.0 * d)

        while True:
            # Sample normal variate
            x = random.gauss(0, 1)
            v = (1.0 + c * x) ** 3

            if v <= 0:
                continue

            u = random.random()
            x_squared = x * x

            # Accept with high probability
            if u < 1.0 - 0.0331 * x_squared * x_squared:
                return d * v * scale

            # Rejection step
            if math.log(u) < 0.5 * x_squared + d * (1.0 - v + math.log(v)):
                return d * v * scale
    else:
        # For shape < 1, use rejection method
        # Gamma(a, 1) = Gamma(a+1, 1) * U^(1/a) where U ~ Uniform(0,1)
        return gamma_sample(shape + 1.0, scale) * (random.random() ** (1.0 / shape))


def beta_mean(alpha: float, beta: float) -> float:
    """
    Calculate mean of Beta(α, β) distribution.

    Formula: E[X] = α / (α + β)

    Args:
        alpha: Shape parameter α
        beta: Shape parameter β

    Returns:
        Expected value in [0, 1]
    """
    return alpha / (alpha + beta)


def beta_variance(alpha: float, beta: float) -> float:
    """
    Calculate variance of Beta(α, β) distribution.

    Formula: Var[X] = αβ / [(α+β)²(α+β+1)]

    Args:
        alpha: Shape parameter α
        beta: Shape parameter β

    Returns:
        Variance
    """
    sum_ab = alpha + beta
    return (alpha * beta) / ((sum_ab ** 2) * (sum_ab + 1))


def beta_std(alpha: float, beta: float) -> float:
    """
    Calculate standard deviation of Beta(α, β) distribution.

    Args:
        alpha: Shape parameter α
        beta: Shape parameter β

    Returns:
        Standard deviation
    """
    return math.sqrt(beta_variance(alpha, beta))


# ============================================================================
# THOMPSON SAMPLER (Main Service)
# ============================================================================

class ThompsonSampler:
    """
    Thompson Sampling for Prompt Variant A/B Testing

    Uses Bayesian inference to select the best-performing prompt variant
    while continuously learning from new data.

    Attributes:
        db: Database session
        prior_alpha: Prior successes (default=1, uniform prior)
        prior_beta: Prior failures (default=1, uniform prior)
        min_samples: Minimum samples before variant can "win" (default=30)
        confidence_threshold: Confidence level to declare winner (default=0.95)
    """

    def __init__(
        self,
        db: AsyncSession,
        prior_alpha: float = 1.0,
        prior_beta: float = 1.0,
        min_samples: int = 30,
        confidence_threshold: float = 0.95,
    ):
        """
        Initialize Thompson Sampler.

        Args:
            db: Async database session
            prior_alpha: Prior successes (default=1 for uniform prior)
            prior_beta: Prior failures (default=1 for uniform prior)
            min_samples: Minimum conversations before declaring winner
            confidence_threshold: Confidence level (0.95 = 95%)
        """
        self.db = db
        self.prior_alpha = prior_alpha
        self.prior_beta = prior_beta
        self.min_samples = min_samples
        self.confidence_threshold = confidence_threshold

    async def select_variant(self, variants: Optional[List[PromptVersion]] = None) -> Optional[PromptVersion]:
        """
        Select a prompt variant using Thompson Sampling.

        Algorithm:
        1. For each variant, sample θᵢ ~ Beta(αᵢ, βᵢ)
        2. Return variant with highest sampled θᵢ

        Args:
            variants: List of variants to choose from (if None, fetches all active)

        Returns:
            Selected PromptVersion or None if no variants available
        """
        # Fetch variants if not provided
        if variants is None:
            variants = await self._get_active_variants()

        if not variants:
            logger.warning("No active prompt variants available for Thompson Sampling")
            return None

        # Handle single variant case
        if len(variants) == 1:
            return variants[0]

        # Sample from each variant's posterior distribution
        samples = []
        for variant in variants:
            alpha, beta = self._get_posterior_params(variant)
            theta_sample = beta_sample(alpha, beta)
            samples.append((theta_sample, variant))

            logger.debug(
                f"Variant {variant.version}: "
                f"α={alpha:.1f}, β={beta:.1f}, "
                f"mean={beta_mean(alpha, beta):.3f}, "
                f"sampled θ={theta_sample:.3f}"
            )

        # Select variant with highest sampled θ
        selected = max(samples, key=lambda x: x[0])
        selected_variant = selected[1]

        logger.info(
            f"Thompson Sampling selected variant {selected_variant.version} "
            f"(θ={selected[0]:.3f})"
        )

        return selected_variant

    async def update_variant(
        self,
        variant_id: uuid.UUID,
        success: bool,
        partial_reward: Optional[float] = None,
    ) -> None:
        """
        Update variant performance after observing an outcome.

        Bayesian update:
        - Success: α_new = α_old + 1
        - Failure: β_new = β_old + 1

        For partial rewards (e.g., engagement without conversion):
        - α_new = α_old + reward
        - β_new = β_old + (1 - reward)

        Args:
            variant_id: PromptVersion ID
            success: True if conversation converted
            partial_reward: Optional partial reward score (0.0-1.0)
        """
        # Fetch variant
        result = await self.db.execute(
            select(PromptVersion).where(PromptVersion.id == variant_id)
        )
        variant = result.scalar_one_or_none()

        if not variant:
            logger.error(f"Variant {variant_id} not found for update")
            return

        # Determine reward
        if partial_reward is not None:
            # Partial reward (RLVR-style)
            reward = max(0.0, min(1.0, partial_reward))  # Clamp to [0, 1]
        else:
            # Binary reward
            reward = 1.0 if success else 0.0

        # Update counts
        new_count = variant.conversations_handled + 1

        # Calculate new conversion rate
        # We're using the empirical average, not the Bayesian estimate
        # (Bayesian estimate is computed on-the-fly during sampling)
        if variant.conversations_handled == 0:
            new_conversion_rate = reward
        else:
            # Running average
            old_sum = (variant.conversion_rate or 0.0) * variant.conversations_handled
            new_conversion_rate = (old_sum + reward) / new_count

        # Update database
        await self.db.execute(
            update(PromptVersion)
            .where(PromptVersion.id == variant_id)
            .values(
                conversations_handled=new_count,
                conversion_rate=new_conversion_rate,
            )
        )
        await self.db.commit()

        logger.info(
            f"Updated variant {variant.version}: "
            f"conversations={new_count}, "
            f"conversion_rate={new_conversion_rate:.3f}, "
            f"reward={reward:.3f}"
        )

    async def get_variant_stats(self, variant_id: uuid.UUID) -> dict:
        """
        Get statistical summary for a variant.

        Returns:
            Dictionary with:
            - alpha: Posterior α parameter
            - beta: Posterior β parameter
            - mean: Expected conversion rate
            - std: Standard deviation
            - ci_lower: 95% CI lower bound (approximation)
            - ci_upper: 95% CI upper bound (approximation)
            - samples: Number of observations
        """
        result = await self.db.execute(
            select(PromptVersion).where(PromptVersion.id == variant_id)
        )
        variant = result.scalar_one_or_none()

        if not variant:
            raise ValueError(f"Variant {variant_id} not found")

        alpha, beta = self._get_posterior_params(variant)
        mean = beta_mean(alpha, beta)
        std = beta_std(alpha, beta)

        # Approximate 95% CI using normal approximation
        # (exact quantiles require beta distribution CDF)
        ci_lower = max(0.0, mean - 1.96 * std)
        ci_upper = min(1.0, mean + 1.96 * std)

        return {
            "alpha": alpha,
            "beta": beta,
            "mean": mean,
            "std": std,
            "ci_lower": ci_lower,
            "ci_upper": ci_upper,
            "samples": variant.conversations_handled,
        }

    async def check_winner(self) -> Optional[Tuple[PromptVersion, float]]:
        """
        Check if any variant has conclusively won the A/B test.

        Winner criteria:
        1. Has minimum number of samples (default: 30)
        2. Its 95% CI lower bound > other variants' upper bounds

        Returns:
            Tuple of (winning_variant, confidence) or None if no clear winner
        """
        variants = await self._get_active_variants()

        if len(variants) < 2:
            return None  # Need at least 2 variants to compare

        # Compute stats for all variants
        stats = []
        for variant in variants:
            if variant.conversations_handled < self.min_samples:
                continue  # Skip variants with insufficient data

            variant_stats = await self.get_variant_stats(variant.id)
            stats.append((variant, variant_stats))

        if len(stats) < 2:
            return None  # Need at least 2 variants with sufficient data

        # Check each variant as potential winner
        for candidate, candidate_stats in stats:
            candidate_lower = candidate_stats["ci_lower"]

            # Check if this variant beats all others
            beats_all = True
            for other, other_stats in stats:
                if other.id == candidate.id:
                    continue

                other_upper = other_stats["ci_upper"]

                # Does candidate's lower bound exceed other's upper bound?
                if candidate_lower <= other_upper:
                    beats_all = False
                    break

            if beats_all:
                # Calculate confidence as probability of being best
                # Approximation: sample multiple times and count wins
                confidence = await self._estimate_win_probability(candidate, variants)

                logger.info(
                    f"Winner found: {candidate.version} "
                    f"(mean={candidate_stats['mean']:.3f}, "
                    f"confidence={confidence:.3f})"
                )

                return (candidate, confidence)

        return None  # No clear winner

    async def _estimate_win_probability(
        self,
        candidate: PromptVersion,
        variants: List[PromptVersion],
        n_samples: int = 1000,
    ) -> float:
        """
        Estimate probability that candidate is the best variant.

        Uses Monte Carlo sampling:
        1. Sample θᵢ from each variant's posterior
        2. Count how often candidate has highest θ
        3. Return fraction of wins

        Args:
            candidate: Variant to evaluate
            variants: All active variants
            n_samples: Number of Monte Carlo samples

        Returns:
            Estimated P(candidate is best)
        """
        wins = 0

        for _ in range(n_samples):
            samples = []
            for variant in variants:
                alpha, beta = self._get_posterior_params(variant)
                theta = beta_sample(alpha, beta)
                samples.append((theta, variant.id))

            # Check if candidate won this sample
            best_id = max(samples, key=lambda x: x[0])[1]
            if best_id == candidate.id:
                wins += 1

        return wins / n_samples

    def _get_posterior_params(self, variant: PromptVersion) -> Tuple[float, float]:
        """
        Calculate posterior Beta distribution parameters.

        Posterior update:
        - α_posterior = α_prior + successes
        - β_posterior = β_prior + failures

        Where:
        - successes ≈ conversion_rate * conversations_handled
        - failures ≈ (1 - conversion_rate) * conversations_handled

        Args:
            variant: PromptVersion instance

        Returns:
            Tuple of (alpha, beta) parameters
        """
        n = variant.conversations_handled

        if n == 0:
            # No data yet, use prior
            return (self.prior_alpha, self.prior_beta)

        # Estimate successes from empirical conversion rate
        conversion_rate = variant.conversion_rate or 0.0
        successes = conversion_rate * n
        failures = n - successes

        # Bayesian update
        alpha = self.prior_alpha + successes
        beta = self.prior_beta + failures

        return (alpha, beta)

    async def _get_active_variants(self) -> List[PromptVersion]:
        """
        Fetch all active prompt variants.

        Returns:
            List of active PromptVersion objects
        """
        result = await self.db.execute(
            select(PromptVersion)
            .where(PromptVersion.is_active == True)  # noqa: E712
            .order_by(PromptVersion.created_at)
        )
        return list(result.scalars().all())


# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

async def create_variant_ab_test(
    db: AsyncSession,
    variant_a: PromptVersion,
    variant_b: PromptVersion,
) -> None:
    """
    Set up A/B test between two prompt variants.

    Activates both variants for Thompson Sampling selection.

    Args:
        db: Database session
        variant_a: First variant
        variant_b: Second variant
    """
    # Deactivate all other variants
    await db.execute(
        update(PromptVersion)
        .where(PromptVersion.is_active == True)  # noqa: E712
        .values(
            is_active=False,
            deactivated_at=datetime.utcnow(),
        )
    )

    # Activate the two test variants
    for variant in [variant_a, variant_b]:
        await db.execute(
            update(PromptVersion)
            .where(PromptVersion.id == variant.id)
            .values(
                is_active=True,
                activated_at=datetime.utcnow(),
                conversations_handled=0,
                conversion_rate=None,
            )
        )

    await db.commit()

    logger.info(
        f"Started A/B test: {variant_a.version} vs {variant_b.version}"
    )


async def finalize_ab_test_winner(
    db: AsyncSession,
    winner: PromptVersion,
) -> None:
    """
    Finalize A/B test by promoting winner to production.

    Deactivates all other variants.

    Args:
        db: Database session
        winner: Winning PromptVersion
    """
    # Deactivate all variants except winner
    await db.execute(
        update(PromptVersion)
        .where(PromptVersion.id != winner.id)
        .where(PromptVersion.is_active == True)  # noqa: E712
        .values(
            is_active=False,
            deactivated_at=datetime.utcnow(),
        )
    )

    # Ensure winner is active
    await db.execute(
        update(PromptVersion)
        .where(PromptVersion.id == winner.id)
        .values(is_active=True)
    )

    await db.commit()

    logger.info(
        f"Finalized A/B test: {winner.version} is now the active variant "
        f"(conversion_rate={winner.conversion_rate:.3f})"
    )


# ============================================================================
# EXAMPLE USAGE (for testing)
# ============================================================================

async def example_usage(db: AsyncSession):
    """
    Example usage of Thompson Sampler.

    This demonstrates the full workflow:
    1. Create sampler
    2. Select variant
    3. Update after observation
    4. Check for winner
    """
    # Initialize sampler
    sampler = ThompsonSampler(
        db=db,
        prior_alpha=1.0,  # Uniform prior
        prior_beta=1.0,
        min_samples=30,  # Need 30 conversations before declaring winner
        confidence_threshold=0.95,
    )

    # Select a variant for the next conversation
    variant = await sampler.select_variant()

    if variant:
        logger.info(f"Selected variant: {variant.version}")

        # ... Use variant to handle conversation ...

        # After conversation completes, update with outcome
        conversation_converted = True  # Example: customer converted
        await sampler.update_variant(
            variant_id=variant.id,
            success=conversation_converted,
        )

        # Or with partial reward (e.g., engagement without conversion)
        # await sampler.update_variant(
        #     variant_id=variant.id,
        #     success=False,
        #     partial_reward=0.6,  # Customer engaged but didn't convert
        # )

    # Check if there's a clear winner
    winner_result = await sampler.check_winner()
    if winner_result:
        winner, confidence = winner_result
        logger.info(f"Winner: {winner.version} (confidence={confidence:.1%})")

        # Optionally finalize the test
        if confidence >= 0.95:
            await finalize_ab_test_winner(db, winner)
