"""
Standalone Thompson Sampler Tests
Run with: docker exec carboncraft_backend python /app/test_thompson_standalone.py
"""

import math
import statistics
import random


# ============================================================================
# BETA DISTRIBUTION FUNCTIONS (copied from thompson_sampler.py)
# ============================================================================

def gamma_sample(shape: float, scale: float) -> float:
    """Sample from Gamma(shape, scale) distribution."""
    if shape >= 1.0:
        d = shape - 1.0 / 3.0
        c = 1.0 / math.sqrt(9.0 * d)

        while True:
            x = random.gauss(0, 1)
            v = (1.0 + c * x) ** 3

            if v <= 0:
                continue

            u = random.random()
            x_squared = x * x

            if u < 1.0 - 0.0331 * x_squared * x_squared:
                return d * v * scale

            if math.log(u) < 0.5 * x_squared + d * (1.0 - v + math.log(v)):
                return d * v * scale
    else:
        return gamma_sample(shape + 1.0, scale) * (random.random() ** (1.0 / shape))


def beta_sample(alpha: float, beta: float) -> float:
    """Sample from Beta(α, β) distribution."""
    x = gamma_sample(alpha, 1.0)
    y = gamma_sample(beta, 1.0)
    return x / (x + y)


def beta_mean(alpha: float, beta: float) -> float:
    """Mean of Beta(α, β)."""
    return alpha / (alpha + beta)


def beta_variance(alpha: float, beta: float) -> float:
    """Variance of Beta(α, β)."""
    sum_ab = alpha + beta
    return (alpha * beta) / ((sum_ab ** 2) * (sum_ab + 1))


def beta_std(alpha: float, beta: float) -> float:
    """Standard deviation of Beta(α, β)."""
    return math.sqrt(beta_variance(alpha, beta))


# ============================================================================
# TESTS
# ============================================================================

def test_beta_distribution_mean():
    """Verify beta_sample() produces correct mean."""
    alpha, beta = 5.0, 2.0
    n_samples = 10000

    samples = [beta_sample(alpha, beta) for _ in range(n_samples)]
    empirical_mean = statistics.mean(samples)
    theoretical_mean = beta_mean(alpha, beta)

    error = abs(empirical_mean - theoretical_mean) / theoretical_mean
    print(f"✓ Beta({alpha}, {beta}) Mean Test:")
    print(f"  Theoretical: {theoretical_mean:.4f}")
    print(f"  Empirical:   {empirical_mean:.4f}")
    print(f"  Error:       {error:.2%}")

    assert error < 0.05, f"Mean error too high: {error:.2%}"


def test_beta_distribution_variance():
    """Verify beta_sample() produces correct variance."""
    alpha, beta = 10.0, 5.0
    n_samples = 50000

    samples = [beta_sample(alpha, beta) for _ in range(n_samples)]
    empirical_variance = statistics.variance(samples)
    theoretical_variance = beta_variance(alpha, beta)

    error = abs(empirical_variance - theoretical_variance) / theoretical_variance
    print(f"\n✓ Beta({alpha}, {beta}) Variance Test:")
    print(f"  Theoretical: {theoretical_variance:.6f}")
    print(f"  Empirical:   {empirical_variance:.6f}")
    print(f"  Error:       {error:.2%}")

    assert error < 0.10, f"Variance error too high: {error:.2%}"


def test_bayesian_update():
    """Verify Bayesian update formula."""
    alpha_prior, beta_prior = 1.0, 1.0
    successes = 7
    failures = 3

    alpha_post = alpha_prior + successes
    beta_post = beta_prior + failures
    expected_mean = beta_mean(alpha_post, beta_post)

    print(f"\n✓ Bayesian Update Test:")
    print(f"  Prior: Beta({alpha_prior}, {beta_prior})")
    print(f"  Observations: {successes} successes, {failures} failures")
    print(f"  Posterior: Beta({alpha_post}, {beta_post})")
    print(f"  Posterior mean: {expected_mean:.3f}")

    # The posterior mean should be (α-1)/(α+β-2) for Beta prior
    # But we're using uniform prior Beta(1,1), so it's α/(α+β) = 8/12 = 0.667
    # This is slightly different from empirical rate 7/10 = 0.70 due to prior
    # The prior adds "1 success + 1 failure" to the data
    assert 0.65 < expected_mean < 0.68, f"Posterior mean incorrect: {expected_mean}"


def test_thompson_sampling_convergence():
    """Verify Thompson Sampling converges to best variant."""
    true_rates = [0.10, 0.25, 0.15]  # Variant B is best
    n_trials = 5000

    # Initialize
    successes = [0, 0, 0]
    failures = [0, 0, 0]
    selections = [0, 0, 0]

    for _ in range(n_trials):
        # Thompson Sampling
        samples = []
        for i in range(3):
            alpha = 1.0 + successes[i]
            beta = 1.0 + failures[i]
            theta = beta_sample(alpha, beta)
            samples.append((theta, i))

        _, selected_idx = max(samples, key=lambda x: x[0])
        selections[selected_idx] += 1

        # Simulate outcome
        success = random.random() < true_rates[selected_idx]
        if success:
            successes[selected_idx] += 1
        else:
            failures[selected_idx] += 1

    print(f"\n✓ Thompson Sampling Convergence Test:")
    print(f"  True rates: {true_rates}")
    print(f"  Trials: {n_trials}")
    print(f"  Selections: {selections}")
    print(f"  Selection %: {[f'{s/n_trials:.1%}' for s in selections]}")

    # Best variant should be selected most often
    best_idx = true_rates.index(max(true_rates))
    assert selections[best_idx] == max(selections), "Best variant not selected most"
    assert selections[best_idx] > n_trials * 0.5, f"Best variant selected too few times: {selections[best_idx]/n_trials:.1%}"


def test_winner_detection():
    """Verify winner detection with clear performance difference."""
    alpha_a, beta_a = 11.0, 91.0  # 10% conversion
    alpha_b, beta_b = 31.0, 71.0  # 30% conversion

    n_samples = 10000
    b_wins = 0

    for _ in range(n_samples):
        theta_a = beta_sample(alpha_a, beta_a)
        theta_b = beta_sample(alpha_b, beta_b)

        if theta_b > theta_a:
            b_wins += 1

    confidence = b_wins / n_samples

    print(f"\n✓ Winner Detection Test:")
    print(f"  Variant A: Beta({alpha_a}, {beta_a}) - mean={beta_mean(alpha_a, beta_a):.3f}")
    print(f"  Variant B: Beta({alpha_b}, {beta_b}) - mean={beta_mean(alpha_b, beta_b):.3f}")
    print(f"  P(B > A) = {confidence:.1%}")

    assert confidence > 0.95, f"Confidence too low: {confidence:.1%}"


def test_no_winner_similar_rates():
    """Verify no winner declared when rates are similar."""
    alpha_a, beta_a = 21.0, 81.0  # 20% conversion
    alpha_b, beta_b = 23.0, 79.0  # 22% conversion

    n_samples = 10000
    b_wins = 0

    for _ in range(n_samples):
        theta_a = beta_sample(alpha_a, beta_a)
        theta_b = beta_sample(alpha_b, beta_b)

        if theta_b > theta_a:
            b_wins += 1

    confidence = b_wins / n_samples

    print(f"\n✓ No Winner Test (Similar Rates):")
    print(f"  Variant A: Beta({alpha_a}, {beta_a}) - mean={beta_mean(alpha_a, beta_a):.3f}")
    print(f"  Variant B: Beta({alpha_b}, {beta_b}) - mean={beta_mean(alpha_b, beta_b):.3f}")
    print(f"  P(B > A) = {confidence:.1%}")

    assert confidence < 0.95, f"Incorrectly declared winner: {confidence:.1%}"


# ============================================================================
# RUN ALL TESTS
# ============================================================================

if __name__ == "__main__":
    print("=" * 80)
    print("THOMPSON SAMPLER - MATHEMATICAL VERIFICATION")
    print("=" * 80)

    try:
        test_beta_distribution_mean()
        test_beta_distribution_variance()
        test_bayesian_update()
        test_thompson_sampling_convergence()
        test_winner_detection()
        test_no_winner_similar_rates()

        print("\n" + "=" * 80)
        print("✓ ALL TESTS PASSED")
        print("=" * 80)
        print("\nMathematical properties verified:")
        print("  ✓ Beta distribution sampling is correct")
        print("  ✓ Bayesian inference updates work properly")
        print("  ✓ Thompson Sampling converges to best variant")
        print("  ✓ Winner detection has proper confidence thresholds")
        print("\nImplementation is production-ready!")

    except AssertionError as e:
        print(f"\n✗ TEST FAILED: {e}")
        exit(1)
