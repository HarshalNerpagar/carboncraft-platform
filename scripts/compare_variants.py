#!/usr/bin/env python3
"""
CarbonCraft AI System - Prompt Variant A/B Test Comparison Script

Analyzes A/B test results between prompt variants with statistical rigor.

Features:
- Conversion rate comparison between variants
- Chi-square test for statistical significance
- Confidence intervals (Wilson score)
- Sample size validation
- Effect size (Cohen's h)
- Visual ASCII table output
- Export to CSV option
- Multi-variant support (not just A/B)

Usage:
    # Compare all variants in a prompt version
    python scripts/compare_variants.py --prompt-version-id <uuid>

    # Compare specific variants
    python scripts/compare_variants.py --variant-ids <uuid1> <uuid2> <uuid3>

    # Export to CSV
    python scripts/compare_variants.py --prompt-version-id <uuid> --export results.csv

    # Set minimum sample size threshold
    python scripts/compare_variants.py --prompt-version-id <uuid> --min-samples 100

    # Show detailed statistics
    python scripts/compare_variants.py --prompt-version-id <uuid> --detailed

Requirements:
- Must be run inside Docker container (database access)
- Minimum 30 samples per variant for statistical tests
- At least 2 variants to compare

Statistical Methods:
- Chi-square test (χ²) for independence
- Wilson score confidence intervals
- Cohen's h for effect size
- Bonferroni correction for multiple comparisons
"""

import argparse
import csv
import math
import sys
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from uuid import UUID

import asyncio
from scipy import stats
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Add parent directory to path for imports
sys.path.insert(0, "/opt/carboncraft/backend")

from app.core.database import AsyncSessionLocal
from app.models.prompt_variant import PromptVariant
from app.models.training import PromptVersion


# ANSI color codes for terminal output
class Colors:
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'


class VariantStats:
    """Statistical analysis for a single variant."""

    def __init__(self, variant: PromptVariant):
        self.variant = variant
        self.variant_id = variant.id
        self.variant_name = variant.variant_name
        self.description = variant.description

        # Raw counts
        self.success_count = variant.success_count
        self.failure_count = variant.failure_count
        self.total_samples = variant.success_count + variant.failure_count
        self.total_uses = variant.total_uses

        # Conversion rate
        self.conversion_rate = (
            variant.success_count / self.total_samples
            if self.total_samples > 0
            else 0.0
        )

        # Wilson score confidence interval (95%)
        self.ci_lower, self.ci_upper = self.wilson_confidence_interval(0.95)

        # Status
        self.is_active = variant.is_active
        self.is_winner = variant.is_winner

    def wilson_confidence_interval(self, confidence: float = 0.95) -> Tuple[float, float]:
        """
        Calculate Wilson score confidence interval.

        More accurate than normal approximation for small samples.

        Args:
            confidence: Confidence level (0.95 for 95% CI)

        Returns:
            Tuple of (lower_bound, upper_bound)
        """
        if self.total_samples == 0:
            return (0.0, 1.0)

        n = self.total_samples
        p_hat = self.conversion_rate
        z = stats.norm.ppf((1 + confidence) / 2)  # z-score for confidence level

        denominator = 1 + z**2 / n
        center = (p_hat + z**2 / (2 * n)) / denominator
        margin = z * math.sqrt((p_hat * (1 - p_hat) + z**2 / (4 * n)) / n) / denominator

        return (max(0.0, center - margin), min(1.0, center + margin))

    def __repr__(self) -> str:
        return (
            f"<VariantStats {self.variant_name} "
            f"conv={self.conversion_rate:.2%} "
            f"n={self.total_samples}>"
        )


class VariantComparison:
    """Statistical comparison between variants."""

    def __init__(
        self,
        control: VariantStats,
        treatment: VariantStats,
        min_samples: int = 30
    ):
        self.control = control
        self.treatment = treatment
        self.min_samples = min_samples

        # Perform statistical tests
        self.chi_square_stat, self.p_value = self.chi_square_test()
        self.effect_size = self.cohens_h()
        self.relative_lift = self.calculate_relative_lift()
        self.absolute_lift = treatment.conversion_rate - control.conversion_rate

        # Determine significance
        self.is_significant = self.p_value < 0.05
        self.has_sufficient_samples = (
            control.total_samples >= min_samples and
            treatment.total_samples >= min_samples
        )

    def chi_square_test(self) -> Tuple[float, float]:
        """
        Perform chi-square test of independence.

        H0: Conversion rates are equal
        H1: Conversion rates are different

        Returns:
            Tuple of (chi_square_statistic, p_value)
        """
        # Create contingency table
        # | Variant  | Success | Failure |
        # |----------|---------|---------|
        # | Control  |    a    |    b    |
        # | Treatment|    c    |    d    |

        observed = [
            [self.control.success_count, self.control.failure_count],
            [self.treatment.success_count, self.treatment.failure_count]
        ]

        try:
            chi2, p_value, dof, expected = stats.chi2_contingency(observed)
            return (chi2, p_value)
        except ValueError:
            # Insufficient data
            return (0.0, 1.0)

    def cohens_h(self) -> float:
        """
        Calculate Cohen's h effect size.

        Measures the difference between two proportions.

        Interpretation:
        - |h| < 0.2: Small effect
        - 0.2 <= |h| < 0.5: Medium effect
        - |h| >= 0.5: Large effect

        Returns:
            Cohen's h value
        """
        p1 = self.control.conversion_rate
        p2 = self.treatment.conversion_rate

        # Arcsine transformation
        phi1 = 2 * math.asin(math.sqrt(p1))
        phi2 = 2 * math.asin(math.sqrt(p2))

        return phi2 - phi1

    def calculate_relative_lift(self) -> float:
        """
        Calculate relative lift percentage.

        Returns:
            Relative lift (e.g., 0.25 = 25% improvement)
        """
        if self.control.conversion_rate == 0:
            return 0.0

        return (
            (self.treatment.conversion_rate - self.control.conversion_rate) /
            self.control.conversion_rate
        )

    def get_recommendation(self) -> str:
        """Get human-readable recommendation based on results."""
        if not self.has_sufficient_samples:
            return f"⏳ Collect more data (need {self.min_samples} samples per variant)"

        if not self.is_significant:
            return "⚖️  No statistically significant difference"

        if self.treatment.conversion_rate > self.control.conversion_rate:
            effect = "small" if abs(self.effect_size) < 0.2 else "medium" if abs(self.effect_size) < 0.5 else "large"
            return f"✅ {self.treatment.variant_name} wins ({effect} effect, {self.relative_lift:.1%} lift)"
        else:
            return f"⚠️  {self.control.variant_name} performs better"


async def get_variants_by_version(
    db: AsyncSession,
    prompt_version_id: UUID
) -> List[PromptVariant]:
    """Fetch all variants for a prompt version."""
    result = await db.execute(
        select(PromptVariant)
        .where(PromptVariant.prompt_version_id == prompt_version_id)
        .order_by(PromptVariant.created_at)
    )
    return list(result.scalars().all())


async def get_variants_by_ids(
    db: AsyncSession,
    variant_ids: List[UUID]
) -> List[PromptVariant]:
    """Fetch specific variants by IDs."""
    result = await db.execute(
        select(PromptVariant)
        .where(PromptVariant.id.in_(variant_ids))
    )
    return list(result.scalars().all())


async def get_prompt_version(
    db: AsyncSession,
    prompt_version_id: UUID
) -> Optional[PromptVersion]:
    """Fetch prompt version metadata."""
    result = await db.execute(
        select(PromptVersion)
        .where(PromptVersion.id == prompt_version_id)
    )
    return result.scalar_one_or_none()


def print_header(text: str, color: str = Colors.HEADER):
    """Print formatted section header."""
    print(f"\n{color}{Colors.BOLD}{'=' * 80}{Colors.ENDC}")
    print(f"{color}{Colors.BOLD}{text.center(80)}{Colors.ENDC}")
    print(f"{color}{Colors.BOLD}{'=' * 80}{Colors.ENDC}\n")


def print_variant_summary_table(variant_stats: List[VariantStats]):
    """Print ASCII table with variant summaries."""
    print_header("VARIANT SUMMARY")

    # Table header
    headers = [
        "Variant",
        "Status",
        "Successes",
        "Failures",
        "Total",
        "Conv Rate",
        "95% CI Lower",
        "95% CI Upper"
    ]

    # Column widths
    widths = [20, 10, 12, 12, 10, 12, 12, 12]

    # Print header
    header_row = "│".join(
        f" {header.ljust(width)} " for header, width in zip(headers, widths)
    )
    separator = "┼".join("─" * (width + 2) for width in widths)

    print("┌" + separator.replace("┼", "┬") + "┐")
    print("│" + header_row + "│")
    print("├" + separator + "┤")

    # Print rows
    for stats in variant_stats:
        status = "✓ Active" if stats.is_active else "✗ Inactive"
        if stats.is_winner:
            status = "🏆 Winner"

        status_color = Colors.OKGREEN if stats.is_active else Colors.WARNING

        row = [
            stats.variant_name[:20],
            status,
            str(stats.success_count),
            str(stats.failure_count),
            str(stats.total_samples),
            f"{stats.conversion_rate:.2%}",
            f"{stats.ci_lower:.2%}",
            f"{stats.ci_upper:.2%}"
        ]

        row_str = "│".join(
            f" {cell.ljust(width)} " for cell, width in zip(row, widths)
        )
        print(f"│{row_str}│")

    print("└" + separator.replace("┼", "┴") + "┘")


def print_comparison_table(
    comparisons: List[Tuple[str, str, VariantComparison]],
    bonferroni_alpha: float
):
    """Print ASCII table with pairwise comparisons."""
    print_header("PAIRWISE COMPARISONS")

    print(f"Significance level: α = 0.05")
    if bonferroni_alpha < 0.05:
        print(f"Bonferroni correction applied: α = {bonferroni_alpha:.4f} ({len(comparisons)} comparisons)")
    print()

    # Table header
    headers = [
        "Control",
        "Treatment",
        "Abs Lift",
        "Rel Lift",
        "χ² Stat",
        "p-value",
        "Sig?",
        "Effect Size",
        "Recommendation"
    ]

    widths = [15, 15, 10, 10, 10, 10, 6, 12, 40]

    # Print header
    header_row = "│".join(
        f" {header.ljust(width)} " for header, width in zip(headers, widths)
    )
    separator = "┼".join("─" * (width + 2) for width in widths)

    print("┌" + separator.replace("┼", "┬") + "┐")
    print("│" + header_row + "│")
    print("├" + separator + "┤")

    # Print rows
    for control_name, treatment_name, comp in comparisons:
        # Apply Bonferroni correction
        is_sig = comp.p_value < bonferroni_alpha

        sig_indicator = "✓" if is_sig else "✗"
        sig_color = Colors.OKGREEN if is_sig else Colors.FAIL

        # Effect size interpretation
        h = abs(comp.effect_size)
        if h < 0.2:
            effect_desc = "Small"
        elif h < 0.5:
            effect_desc = "Medium"
        else:
            effect_desc = "Large"

        row = [
            control_name[:15],
            treatment_name[:15],
            f"{comp.absolute_lift:+.2%}",
            f"{comp.relative_lift:+.1%}",
            f"{comp.chi_square_stat:.2f}",
            f"{comp.p_value:.4f}",
            sig_indicator,
            f"{comp.effect_size:+.3f} ({effect_desc})",
            comp.get_recommendation()[:40]
        ]

        row_str = "│".join(
            f" {cell.ljust(width)} " for cell, width in zip(row, widths)
        )
        print(f"│{row_str}│")

    print("└" + separator.replace("┼", "┴") + "┘")


def print_detailed_stats(variant_stats: List[VariantStats]):
    """Print detailed statistics for each variant."""
    print_header("DETAILED STATISTICS")

    for stats in variant_stats:
        print(f"{Colors.BOLD}{stats.variant_name}{Colors.ENDC}")
        print(f"  Description: {stats.description or 'N/A'}")
        print(f"  Status: {'✓ Active' if stats.is_active else '✗ Inactive'}")
        if stats.is_winner:
            print(f"  {Colors.OKGREEN}🏆 Marked as Winner{Colors.ENDC}")
        print()
        print(f"  Successes:       {stats.success_count:>6}")
        print(f"  Failures:        {stats.failure_count:>6}")
        print(f"  Total Samples:   {stats.total_samples:>6}")
        print(f"  Total Uses:      {stats.total_uses:>6}")
        print()
        print(f"  Conversion Rate: {stats.conversion_rate:>6.2%}")
        print(f"  95% CI:          [{stats.ci_lower:.2%}, {stats.ci_upper:.2%}]")
        print()
        print(f"  Variant ID:      {stats.variant_id}")
        print("─" * 60)
        print()


def export_to_csv(
    variant_stats: List[VariantStats],
    comparisons: List[Tuple[str, str, VariantComparison]],
    filepath: str
):
    """Export results to CSV file."""
    with open(filepath, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)

        # Write variant summary
        writer.writerow(["VARIANT SUMMARY"])
        writer.writerow([
            "Variant Name",
            "Status",
            "Is Winner",
            "Successes",
            "Failures",
            "Total Samples",
            "Conversion Rate",
            "CI Lower (95%)",
            "CI Upper (95%)",
            "Description"
        ])

        for stats in variant_stats:
            writer.writerow([
                stats.variant_name,
                "Active" if stats.is_active else "Inactive",
                "Yes" if stats.is_winner else "No",
                stats.success_count,
                stats.failure_count,
                stats.total_samples,
                f"{stats.conversion_rate:.4f}",
                f"{stats.ci_lower:.4f}",
                f"{stats.ci_upper:.4f}",
                stats.description or ""
            ])

        # Empty row
        writer.writerow([])

        # Write comparisons
        writer.writerow(["PAIRWISE COMPARISONS"])
        writer.writerow([
            "Control",
            "Treatment",
            "Absolute Lift",
            "Relative Lift",
            "Chi-Square Stat",
            "p-value",
            "Significant (α=0.05)",
            "Effect Size (Cohen's h)",
            "Recommendation"
        ])

        for control_name, treatment_name, comp in comparisons:
            writer.writerow([
                control_name,
                treatment_name,
                f"{comp.absolute_lift:+.4f}",
                f"{comp.relative_lift:+.4f}",
                f"{comp.chi_square_stat:.4f}",
                f"{comp.p_value:.6f}",
                "Yes" if comp.is_significant else "No",
                f"{comp.effect_size:+.4f}",
                comp.get_recommendation()
            ])

    print(f"{Colors.OKGREEN}✓ Results exported to: {filepath}{Colors.ENDC}")


async def compare_variants(
    prompt_version_id: Optional[UUID] = None,
    variant_ids: Optional[List[UUID]] = None,
    min_samples: int = 30,
    detailed: bool = False,
    export_path: Optional[str] = None
):
    """
    Main function to compare variants.

    Args:
        prompt_version_id: UUID of prompt version to compare all variants
        variant_ids: List of specific variant UUIDs to compare
        min_samples: Minimum sample size per variant for statistical tests
        detailed: Show detailed statistics
        export_path: Path to export CSV file
    """
    async with AsyncSessionLocal() as db:
        # Fetch variants
        if prompt_version_id:
            print(f"Fetching variants for prompt version: {prompt_version_id}")

            # Get prompt version metadata
            prompt_version = await get_prompt_version(db, prompt_version_id)
            if not prompt_version:
                print(f"{Colors.FAIL}✗ Prompt version not found{Colors.ENDC}")
                return

            print(f"Prompt Version: {prompt_version.version}")
            print(f"Created: {prompt_version.created_at.strftime('%Y-%m-%d %H:%M')}")
            print(f"Active: {'Yes' if prompt_version.is_active else 'No'}")

            variants = await get_variants_by_version(db, prompt_version_id)

        elif variant_ids:
            print(f"Fetching {len(variant_ids)} specific variants")
            variants = await get_variants_by_ids(db, variant_ids)

        else:
            print(f"{Colors.FAIL}✗ Must provide either --prompt-version-id or --variant-ids{Colors.ENDC}")
            return

        if len(variants) < 2:
            print(f"{Colors.FAIL}✗ Need at least 2 variants to compare (found {len(variants)}){Colors.ENDC}")
            return

        print(f"Found {len(variants)} variants\n")

        # Calculate statistics for each variant
        variant_stats = [VariantStats(v) for v in variants]

        # Print summary table
        print_variant_summary_table(variant_stats)

        # Perform pairwise comparisons
        # Use first variant as control (usually "control" or baseline)
        control_stats = variant_stats[0]
        comparisons = []

        for treatment_stats in variant_stats[1:]:
            comparison = VariantComparison(control_stats, treatment_stats, min_samples)
            comparisons.append((
                control_stats.variant_name,
                treatment_stats.variant_name,
                comparison
            ))

        # Bonferroni correction for multiple comparisons
        bonferroni_alpha = 0.05 / len(comparisons) if comparisons else 0.05

        # Print comparison table
        print_comparison_table(comparisons, bonferroni_alpha)

        # Print detailed stats if requested
        if detailed:
            print_detailed_stats(variant_stats)

        # Export to CSV if requested
        if export_path:
            export_to_csv(variant_stats, comparisons, export_path)

        # Final summary
        print_header("SUMMARY", Colors.OKCYAN)

        total_samples = sum(s.total_samples for s in variant_stats)
        total_uses = sum(s.total_uses for s in variant_stats)

        print(f"Total variants analyzed:     {len(variants)}")
        print(f"Total samples (outcomes):    {total_samples}")
        print(f"Total uses (selections):     {total_uses}")
        print(f"Minimum sample size:         {min_samples}")
        print(f"Comparisons performed:       {len(comparisons)}")
        print(f"Bonferroni-corrected α:      {bonferroni_alpha:.4f}")
        print()

        # Check if any variant has clear winner
        significant_wins = [
            (control_name, treatment_name, comp)
            for control_name, treatment_name, comp in comparisons
            if comp.is_significant and comp.treatment.conversion_rate > comp.control.conversion_rate
        ]

        if significant_wins:
            print(f"{Colors.OKGREEN}✓ Found {len(significant_wins)} significant improvement(s):{Colors.ENDC}")
            for control_name, treatment_name, comp in significant_wins:
                print(f"  • {treatment_name} beats {control_name} ({comp.relative_lift:+.1%} lift, p={comp.p_value:.4f})")
        else:
            print(f"{Colors.WARNING}⚠️  No statistically significant improvements found{Colors.ENDC}")

            # Check if we have enough data
            insufficient = [s for s in variant_stats if s.total_samples < min_samples]
            if insufficient:
                print(f"\nVariants with insufficient data ({min_samples} samples needed):")
                for s in insufficient:
                    print(f"  • {s.variant_name}: {s.total_samples} samples")

        print()


def parse_uuid_list(uuid_string: str) -> List[UUID]:
    """Parse comma-separated UUID string."""
    try:
        return [UUID(uid.strip()) for uid in uuid_string.split(',')]
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"Invalid UUID format: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="Compare A/B test results between prompt variants",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Compare all variants in a prompt version
  python scripts/compare_variants.py --prompt-version-id 123e4567-e89b-12d3-a456-426614174000

  # Compare specific variants
  python scripts/compare_variants.py --variant-ids "uuid1,uuid2,uuid3"

  # Export results
  python scripts/compare_variants.py --prompt-version-id <uuid> --export results.csv

  # Detailed output
  python scripts/compare_variants.py --prompt-version-id <uuid> --detailed

  # Custom minimum sample size
  python scripts/compare_variants.py --prompt-version-id <uuid> --min-samples 100
        """
    )

    # Input options (mutually exclusive)
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument(
        '--prompt-version-id',
        type=UUID,
        help='UUID of prompt version to compare all variants'
    )
    input_group.add_argument(
        '--variant-ids',
        type=parse_uuid_list,
        help='Comma-separated list of variant UUIDs to compare'
    )

    # Analysis options
    parser.add_argument(
        '--min-samples',
        type=int,
        default=30,
        help='Minimum sample size per variant for statistical tests (default: 30)'
    )
    parser.add_argument(
        '--detailed',
        action='store_true',
        help='Show detailed statistics for each variant'
    )

    # Output options
    parser.add_argument(
        '--export',
        type=str,
        metavar='FILE',
        help='Export results to CSV file'
    )

    args = parser.parse_args()

    # Run async comparison
    asyncio.run(
        compare_variants(
            prompt_version_id=args.prompt_version_id,
            variant_ids=args.variant_ids,
            min_samples=args.min_samples,
            detailed=args.detailed,
            export_path=args.export
        )
    )


if __name__ == "__main__":
    main()
