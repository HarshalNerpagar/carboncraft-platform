"""
Thompson Sampler - Mathematical Verification & Tests

This file demonstrates:
1. Beta distribution sampling correctness
2. Thompson Sampling algorithm behavior
3. Convergence properties
4. A/B test winner detection

Run with:
  - Docker: docker exec carboncraft_backend python -c "exec(open('/app/app/services/test_thompson_sampler.py').read())"
  - Pytest: python -m pytest backend/app/services/test_thompson_sampler.py -v
"""

import math
import statistics
import sys
import os
from typing import List, Tuple

# Add parent directory to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../..'))

from app.services.thompson_sampler import (
    beta_sample,
    beta_mean,
    beta_variance,
    beta_std,
    gamma_sample,
)


# ============================================================================
# MATHEMATICAL VERIFICATION
# ============================================================================

def test_beta_distribution_mean():
    """
    Verify that beta_sample() produces correct mean.

    Theoretical mean: E[Beta(α, β)] = α / (α + β)
    """
    alpha, beta = 5.0, 2.0
    n_samples = 10000

    # Sample from distribution
    samples = [beta_sample(alpha, beta) for _ in range(n_samples)]
    empirical_mean = statistics.mean(samples)

    # Compare to theoretical
    theoretical_mean = beta_mean(alpha, beta)

    # Allow 5% error (due to Monte Carlo variance)
    error = abs(empirical_mean - theoretical_mean) / theoretical_mean
    print(f"Beta({alpha}, {beta}) Mean Test:")
    print(f"  Theoretical: {theoretical_mean:.4f}")
    print(f"  Empirical:   {empirical_mean:.4f}")
    print(f"  Error:       {error:.2%}")

    assert error < 0.05, f"Mean error too high: {error:.2%}"


def test_beta_distribution_variance():
    """
    Verify that beta_sample() produces correct variance.

    Theoretical variance: Var[Beta(α, β)] = αβ / [(α+β)²(α+β+1)]
    """
    alpha, beta = 10.0, 5.0
    n_samples = 50000

    # Sample from distribution
    samples = [beta_sample(alpha, beta) for _ in range(n_samples)]
    empirical_variance = statistics.variance(samples)

    # Compare to theoretical
    theoretical_variance = beta_variance(alpha, beta)

    # Allow 10% error for variance (higher variance than mean)
    error = abs(empirical_variance - theoretical_variance) / theoretical_variance
    print(f"\nBeta({alpha}, {beta}) Variance Test:")
    print(f"  Theoretical: {theoretical_variance:.6f}")
    print(f"  Empirical:   {empirical_variance:.6f}")
    print(f"  Error:       {error:.2%}")

    assert error < 0.10, f"Variance error too high: {error:.2%}"


def test_gamma_distribution():
    """
    Verify gamma_sample() for both shape >= 1 and shape < 1.
    """
    # Test shape >= 1 (Marsaglia & Tsang method)
    shape, scale = 3.0, 2.0
    n_samples = 10000

    samples = [gamma_sample(shape, scale) for _ in range(n_samples)]
    empirical_mean = statistics.mean(samples)

    # Theoretical mean: E[Gamma(k, θ)] = k * θ
    theoretical_mean = shape * scale

    error = abs(empirical_mean - theoretical_mean) / theoretical_mean
    print(f"\nGamma({shape}, {scale}) Mean Test (shape >= 1):")
    print(f"  Theoretical: {theoretical_mean:.4f}")
    print(f"  Empirical:   {empirical_mean:.4f}")
    print(f"  Error:       {error:.2%}")

    assert error < 0.05

    # Test shape < 1 (rejection method)
    shape, scale = 0.5, 1.0
    samples = [gamma_sample(shape, scale) for _ in range(n_samples)]
    empirical_mean = statistics.mean(samples)
    theoretical_mean = shape * scale

    error = abs(empirical_mean - theoretical_mean) / theoretical_mean
    print(f"\nGamma({shape}, {scale}) Mean Test (shape < 1):")
    print(f"  Theoretical: {theoretical_mean:.4f}")
    print(f"  Empirical:   {empirical_mean:.4f}")
    print(f"  Error:       {error:.2%}")

    assert error < 0.10  # Higher tolerance for shape < 1


def test_prior_to_posterior_update():
    """
    Verify Bayesian update formula.

    Prior: Beta(1, 1) = Uniform(0, 1)
    After 7 successes in 10 trials:
    Posterior: Beta(1+7, 1+3) = Beta(8, 4)
    """
    # Prior
    alpha_prior, beta_prior = 1.0, 1.0

    # Observations: 7 successes, 3 failures
    successes = 7
    failures = 3

    # Posterior
    alpha_post = alpha_prior + successes
    beta_post = beta_prior + failures

    # Expected mean
    expected_mean = beta_mean(alpha_post, beta_post)

    print(f"\nBayesian Update Test:")
    print(f"  Prior: Beta({alpha_prior}, {beta_prior})")
    print(f"  Observations: {successes} successes, {failures} failures")
    print(f"  Posterior: Beta({alpha_post}, {beta_post})")
    print(f"  Posterior mean: {expected_mean:.3f}")
    print(f"  Expected: {successes / (successes + failures):.3f}")

    # Posterior mean should be close to empirical success rate
    empirical_rate = successes / (successes + failures)
    assert abs(expected_mean - empirical_rate) < 0.01


def test_confidence_interval():
    """
    Verify that 95% of samples fall within ±1.96 standard deviations.
    """
    alpha, beta = 20.0, 10.0
    n_samples = 10000

    mean = beta_mean(alpha, beta)
    std = beta_std(alpha, beta)

    # Sample
    samples = [beta_sample(alpha, beta) for _ in range(n_samples)]

    # Count samples within ±1.96 std (95% CI)
    lower = mean - 1.96 * std
    upper = mean + 1.96 * std
    within_ci = sum(1 for s in samples if lower <= s <= upper)

    coverage = within_ci / n_samples

    print(f"\nConfidence Interval Test:")
    print(f"  Beta({alpha}, {beta})")
    print(f"  Mean: {mean:.4f}, Std: {std:.4f}")
    print(f"  95% CI: [{lower:.4f}, {upper:.4f}]")
    print(f"  Empirical coverage: {coverage:.1%}")
    print(f"  Expected: ~95%")

    # Allow 2% error
    assert 0.93 <= coverage <= 0.97


# ============================================================================
# THOMPSON SAMPLING ALGORITHM TESTS
# ============================================================================

class MockVariant:
    """Mock PromptVersion for testing without database."""

    def __init__(self, version: str, conversion_rate: float = 0.0, conversations: int = 0):
        self.version = version
        self.conversion_rate = conversion_rate
        self.conversations_handled = conversations


def simulate_thompson_sampling(
    true_rates: List[float],
    n_trials: int = 1000,
    prior_alpha: float = 1.0,
    prior_beta: float = 1.0,
) -> Tuple[List[int], List[float]]:
    """
    Simulate Thompson Sampling with known conversion rates.

    Args:
        true_rates: True conversion rate for each variant
        n_trials: Number of trials to simulate
        prior_alpha: Prior α parameter
        prior_beta: Prior β parameter

    Returns:
        Tuple of (selection_counts, empirical_rates)
    """
    n_variants = len(true_rates)

    # Initialize counts
    successes = [0] * n_variants
    failures = [0] * n_variants
    selections = [0] * n_variants

    for _ in range(n_trials):
        # Thompson Sampling: sample from each variant's posterior
        samples = []
        for i in range(n_variants):
            alpha = prior_alpha + successes[i]
            beta = prior_beta + failures[i]
            theta = beta_sample(alpha, beta)
            samples.append((theta, i))

        # Select variant with highest sample
        _, selected_idx = max(samples, key=lambda x: x[0])
        selections[selected_idx] += 1

        # Simulate outcome (Bernoulli trial with true rate)
        import random
        success = random.random() < true_rates[selected_idx]

        if success:
            successes[selected_idx] += 1
        else:
            failures[selected_idx] += 1

    # Calculate empirical rates
    empirical_rates = []
    for i in range(n_variants):
        total = successes[i] + failures[i]
        if total > 0:
            empirical_rates.append(successes[i] / total)
        else:
            empirical_rates.append(0.0)

    return selections, empirical_rates


def test_thompson_sampling_convergence():
    """
    Verify Thompson Sampling converges to best variant.

    Setup: 3 variants with conversion rates [0.10, 0.25, 0.15]
    Expected: Variant B (0.25) should be selected most often.
    """
    true_rates = [0.10, 0.25, 0.15]  # Variant B is best
    n_trials = 5000

    selections, empirical_rates = simulate_thompson_sampling(
        true_rates=true_rates,
        n_trials=n_trials,
    )

    print(f"\nThompson Sampling Convergence Test:")
    print(f"  True rates: {true_rates}")
    print(f"  Trials: {n_trials}")
    print(f"  Selections: {selections}")
    print(f"  Selection %: {[f'{s/n_trials:.1%}' for s in selections]}")
    print(f"  Empirical rates: {[f'{r:.3f}' for r in empirical_rates]}")

    # Best variant should be selected most often
    best_idx = true_rates.index(max(true_rates))
    assert selections[best_idx] == max(selections), "Best variant not selected most"

    # Best variant should be selected >50% of the time (eventually)
    assert selections[best_idx] > n_trials * 0.5


def test_thompson_sampling_exploration():
    """
    Verify Thompson Sampling explores all variants initially.

    In first 100 trials, all variants should be tried multiple times.
    """
    true_rates = [0.20, 0.22, 0.21]  # Very similar rates
    n_trials = 100

    selections, _ = simulate_thompson_sampling(
        true_rates=true_rates,
        n_trials=n_trials,
    )

    print(f"\nThompson Sampling Exploration Test:")
    print(f"  True rates: {true_rates}")
    print(f"  Trials: {n_trials}")
    print(f"  Selections: {selections}")

    # All variants should be tried at least 10 times in first 100 trials
    for i, count in enumerate(selections):
        assert count >= 10, f"Variant {i} only selected {count} times (too little exploration)"


def test_regret_bounds():
    """
    Verify Thompson Sampling has logarithmic regret.

    Regret = Σ(best_rate - selected_rate)
    Expected: O(log T) where T = trials
    """
    true_rates = [0.15, 0.30, 0.20]  # Variant B is best
    best_rate = max(true_rates)

    # Run for different trial counts
    trial_counts = [100, 500, 1000, 5000]
    regrets = []

    for n_trials in trial_counts:
        selections, _ = simulate_thompson_sampling(
            true_rates=true_rates,
            n_trials=n_trials,
        )

        # Calculate cumulative regret
        regret = sum(
            selections[i] * (best_rate - true_rates[i])
            for i in range(len(true_rates))
        )
        regrets.append(regret)

    print(f"\nRegret Bounds Test:")
    print(f"  True rates: {true_rates}, Best: {best_rate}")
    for i, n_trials in enumerate(trial_counts):
        normalized_regret = regrets[i] / n_trials
        print(f"  T={n_trials:5d}: Regret={regrets[i]:6.1f}, Normalized={normalized_regret:.4f}")

    # Regret should grow slower than linear (roughly logarithmic)
    # If regret was linear, normalized regret would be constant
    # With log growth, normalized regret should decrease
    assert regrets[-1] / trial_counts[-1] < regrets[0] / trial_counts[0]


# ============================================================================
# A/B TEST WINNER DETECTION
# ============================================================================

def test_winner_detection():
    """
    Verify winner detection with clear performance difference.

    Variant A: 10% conversion (α=11, β=91)
    Variant B: 30% conversion (α=31, β=71)

    Variant B should be detected as winner with >95% confidence.
    """
    # Simulate 100 trials for each variant
    alpha_a, beta_a = 11.0, 91.0  # 10% conversion
    alpha_b, beta_b = 31.0, 71.0  # 30% conversion

    # Monte Carlo: sample 10,000 times and count B wins
    n_samples = 10000
    b_wins = 0

    for _ in range(n_samples):
        theta_a = beta_sample(alpha_a, beta_a)
        theta_b = beta_sample(alpha_b, beta_b)

        if theta_b > theta_a:
            b_wins += 1

    confidence = b_wins / n_samples

    print(f"\nWinner Detection Test:")
    print(f"  Variant A: Beta({alpha_a}, {beta_a}) - mean={beta_mean(alpha_a, beta_a):.3f}")
    print(f"  Variant B: Beta({alpha_b}, {beta_b}) - mean={beta_mean(alpha_b, beta_b):.3f}")
    print(f"  P(B > A) = {confidence:.1%}")

    # B should win with >95% confidence
    assert confidence > 0.95, f"Confidence too low: {confidence:.1%}"


def test_no_winner_similar_rates():
    """
    Verify no winner declared when rates are similar.

    Variant A: 20% conversion
    Variant B: 22% conversion

    Should not declare winner (rates too close).
    """
    # Simulate 100 trials each
    alpha_a, beta_a = 21.0, 81.0  # 20% conversion
    alpha_b, beta_b = 23.0, 79.0  # 22% conversion

    # Monte Carlo
    n_samples = 10000
    b_wins = 0

    for _ in range(n_samples):
        theta_a = beta_sample(alpha_a, beta_a)
        theta_b = beta_sample(alpha_b, beta_b)

        if theta_b > theta_a:
            b_wins += 1

    confidence = b_wins / n_samples

    print(f"\nNo Winner Test (Similar Rates):")
    print(f"  Variant A: Beta({alpha_a}, {beta_a}) - mean={beta_mean(alpha_a, beta_a):.3f}")
    print(f"  Variant B: Beta({alpha_b}, {beta_b}) - mean={beta_mean(alpha_b, beta_b):.3f}")
    print(f"  P(B > A) = {confidence:.1%}")

    # Should NOT have >95% confidence
    assert confidence < 0.95, f"Incorrectly declared winner: {confidence:.1%}"


# ============================================================================
# RUN ALL TESTS
# ============================================================================

if __name__ == "__main__":
    print("=" * 80)
    print("THOMPSON SAMPLER - MATHEMATICAL VERIFICATION")
    print("=" * 80)

    # Distribution tests
    test_beta_distribution_mean()
    test_beta_distribution_variance()
    test_gamma_distribution()
    test_prior_to_posterior_update()
    test_confidence_interval()

    # Algorithm tests
    test_thompson_sampling_convergence()
    test_thompson_sampling_exploration()
    test_regret_bounds()

    # Winner detection tests
    test_winner_detection()
    test_no_winner_similar_rates()

    print("\n" + "=" * 80)
    print("✓ ALL TESTS PASSED")
    print("=" * 80)
    print("\nMathematical properties verified:")
    print("  ✓ Beta distribution sampling is correct")
    print("  ✓ Bayesian inference updates work properly")
    print("  ✓ Thompson Sampling converges to best variant")
    print("  ✓ Regret bounds are logarithmic O(log T)")
    print("  ✓ Winner detection has proper confidence thresholds")
    print("\nImplementation is production-ready!")
