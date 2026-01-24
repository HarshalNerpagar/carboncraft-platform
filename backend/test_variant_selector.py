"""
Test script for variant_selector.py

This script demonstrates the Thompson Sampling variant selection logic
without requiring a database connection.
"""

import random
from typing import List, Tuple


def simulate_thompson_sampling(
    variants: List[Tuple[str, int, int]],
    num_simulations: int = 1000
) -> dict:
    """
    Simulate Thompson Sampling for multiple variants.

    Args:
        variants: List of (name, successes, failures) tuples
        num_simulations: Number of simulations to run

    Returns:
        Dict with selection statistics
    """
    selection_counts = {name: 0 for name, _, _ in variants}

    for _ in range(num_simulations):
        samples = []

        for name, successes, failures in variants:
            # Beta distribution parameters
            alpha = 1 + successes
            beta = 1 + failures

            # Draw sample from Beta(alpha, beta)
            sample = random.betavariate(alpha, beta)

            samples.append((name, sample))

        # Select variant with highest sample
        winner = max(samples, key=lambda x: x[1])
        selection_counts[winner[0]] += 1

    # Calculate selection rates
    selection_rates = {
        name: count / num_simulations
        for name, count in selection_counts.items()
    }

    return {
        "selection_counts": selection_counts,
        "selection_rates": selection_rates,
    }


def main():
    """Run simulation examples."""
    print("=" * 80)
    print("Thompson Sampling Variant Selection - Simulation Examples")
    print("=" * 80)

    # Example 1: Equal performance (should explore equally)
    print("\n1. Equal Performance (50% success rate each)")
    print("-" * 80)
    variants = [
        ("Variant A", 50, 50),
        ("Variant B", 50, 50),
        ("Variant C", 50, 50),
    ]
    results = simulate_thompson_sampling(variants, num_simulations=10000)

    for name, successes, failures in variants:
        total = successes + failures
        success_rate = successes / total if total > 0 else 0
        selection_rate = results["selection_rates"][name]
        print(f"{name}: Success Rate = {success_rate:.1%}, "
              f"Selection Rate = {selection_rate:.1%} "
              f"({results['selection_counts'][name]}/10000)")

    # Example 2: Clear winner
    print("\n2. Clear Winner (Variant B has 70% success)")
    print("-" * 80)
    variants = [
        ("Variant A", 40, 60),   # 40% success
        ("Variant B", 70, 30),   # 70% success
        ("Variant C", 50, 50),   # 50% success
    ]
    results = simulate_thompson_sampling(variants, num_simulations=10000)

    for name, successes, failures in variants:
        total = successes + failures
        success_rate = successes / total if total > 0 else 0
        selection_rate = results["selection_rates"][name]
        print(f"{name}: Success Rate = {success_rate:.1%}, "
              f"Selection Rate = {selection_rate:.1%} "
              f"({results['selection_counts'][name]}/10000)")

    # Example 3: Limited data (high uncertainty)
    print("\n3. Limited Data (High Uncertainty)")
    print("-" * 80)
    variants = [
        ("Variant A", 2, 0),     # 2/2 = 100% but only 2 samples
        ("Variant B", 5, 5),     # 5/10 = 50% with 10 samples
        ("Variant C", 1, 1),     # 1/2 = 50% but only 2 samples
    ]
    results = simulate_thompson_sampling(variants, num_simulations=10000)

    for name, successes, failures in variants:
        total = successes + failures
        success_rate = successes / total if total > 0 else 0
        alpha = 1 + successes
        beta = 1 + failures
        selection_rate = results["selection_rates"][name]
        print(f"{name}: Success Rate = {success_rate:.1%} ({total} samples), "
              f"Beta({alpha}, {beta}), "
              f"Selection Rate = {selection_rate:.1%} "
              f"({results['selection_counts'][name]}/10000)")

    print("\nNote: With limited data, Thompson Sampling explores more aggressively!")

    # Example 4: Cold start (no data)
    print("\n4. Cold Start (No Data - All Beta(1,1))")
    print("-" * 80)
    variants = [
        ("Variant A", 0, 0),
        ("Variant B", 0, 0),
        ("Variant C", 0, 0),
    ]
    results = simulate_thompson_sampling(variants, num_simulations=10000)

    for name, successes, failures in variants:
        alpha = 1 + successes
        beta = 1 + failures
        selection_rate = results["selection_rates"][name]
        print(f"{name}: Beta({alpha}, {beta}) -> "
              f"Selection Rate = {selection_rate:.1%} "
              f"({results['selection_counts'][name]}/10000)")

    print("\nWith no data, all variants are selected equally (pure exploration).")

    # Example 5: Gradual improvement
    print("\n5. Evolution Over Time (Simulating Learning)")
    print("-" * 80)
    print("Simulating 5 rounds with feedback...")

    variants_state = [
        ["Variant A", 0, 0],
        ["Variant B", 0, 0],
        ["Variant C", 0, 0],
    ]

    # Simulate true success rates
    true_rates = {
        "Variant A": 0.45,
        "Variant B": 0.65,  # Best variant
        "Variant C": 0.50,
    }

    for round_num in range(1, 6):
        print(f"\n  Round {round_num}:")

        # Select variants based on current data
        results = simulate_thompson_sampling(
            [(name, s, f) for name, s, f in variants_state],
            num_simulations=100
        )

        # Simulate feedback for each variant
        for i, (name, successes, failures) in enumerate(variants_state):
            selections = results["selection_counts"][name]
            true_rate = true_rates[name]

            # Simulate results based on true rate
            new_successes = sum(1 for _ in range(selections) if random.random() < true_rate)
            new_failures = selections - new_successes

            variants_state[i][1] += new_successes
            variants_state[i][2] += new_failures

            total = variants_state[i][1] + variants_state[i][2]
            observed_rate = variants_state[i][1] / total if total > 0 else 0

            print(f"    {name}: Selected {selections} times, "
                  f"Total: {total} samples, "
                  f"Observed rate: {observed_rate:.1%}, "
                  f"True rate: {true_rate:.1%}")

    print("\n" + "=" * 80)
    print("Simulation complete! Thompson Sampling converges to the best variant.")
    print("=" * 80)


if __name__ == "__main__":
    main()
