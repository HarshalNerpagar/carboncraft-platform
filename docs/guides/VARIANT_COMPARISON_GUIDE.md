# Prompt Variant A/B Test Comparison Guide

## Overview

The `compare_variants.py` script provides comprehensive statistical analysis for A/B testing prompt variants in the CarbonCraft AI system. It compares conversion rates, calculates statistical significance, and provides actionable recommendations.

## Features

### Statistical Methods

1. **Chi-Square Test (χ²)**
   - Tests if conversion rates differ significantly between variants
   - Null hypothesis: conversion rates are equal
   - Requires minimum 30 samples per variant

2. **Wilson Score Confidence Intervals**
   - More accurate than normal approximation for small samples
   - Provides 95% confidence intervals for conversion rates
   - Handles edge cases (0% or 100% conversion)

3. **Cohen's h (Effect Size)**
   - Measures magnitude of difference between proportions
   - Interpretation:
     - |h| < 0.2: Small effect
     - 0.2 ≤ |h| < 0.5: Medium effect
     - |h| ≥ 0.5: Large effect

4. **Bonferroni Correction**
   - Adjusts significance level for multiple comparisons
   - Prevents false positives when testing multiple variants
   - α_corrected = 0.05 / number_of_comparisons

### Metrics Calculated

- **Conversion Rate**: successes / (successes + failures)
- **Absolute Lift**: treatment_rate - control_rate
- **Relative Lift**: (treatment_rate - control_rate) / control_rate
- **Confidence Intervals**: [lower_bound, upper_bound] at 95%
- **p-value**: Probability of observing difference by chance
- **Statistical Significance**: Whether p-value < α (after correction)

## Usage

### Prerequisites

```bash
# Must run inside Docker container (needs database access)
docker exec -it carboncraft_backend python scripts/compare_variants.py [OPTIONS]
```

### Basic Usage

#### Compare All Variants in a Prompt Version

```bash
python scripts/compare_variants.py \
  --prompt-version-id 123e4567-e89b-12d3-a456-426614174000
```

#### Compare Specific Variants

```bash
python scripts/compare_variants.py \
  --variant-ids "uuid1,uuid2,uuid3"
```

### Advanced Options

#### Set Minimum Sample Size

```bash
# Require 100 samples per variant for significance testing
python scripts/compare_variants.py \
  --prompt-version-id <uuid> \
  --min-samples 100
```

#### Show Detailed Statistics

```bash
python scripts/compare_variants.py \
  --prompt-version-id <uuid> \
  --detailed
```

#### Export to CSV

```bash
python scripts/compare_variants.py \
  --prompt-version-id <uuid> \
  --export /opt/carboncraft/exports/ab_test_results.csv
```

#### Combine Options

```bash
python scripts/compare_variants.py \
  --prompt-version-id <uuid> \
  --min-samples 50 \
  --detailed \
  --export results.csv
```

## Output Examples

### Variant Summary Table

```
================================================================================
                            VARIANT SUMMARY
================================================================================

┌──────────────────────┬────────────┬──────────────┬──────────────┬────────────┬──────────────┬──────────────┬──────────────┐
│ Variant              │ Status     │ Successes    │ Failures     │ Total      │ Conv Rate    │ 95% CI Lower │ 95% CI Upper │
├──────────────────────┼────────────┼──────────────┼──────────────┼────────────┼──────────────┼──────────────┼──────────────┤
│ control              │ ✓ Active   │ 45           │ 135          │ 180        │ 25.00%       │ 19.12%       │ 31.75%       │
│ assertive_close      │ ✓ Active   │ 68           │ 112          │ 180        │ 37.78%       │ 30.83%       │ 45.15%       │
│ empathetic_open      │ ✓ Active   │ 52           │ 128          │ 180        │ 28.89%       │ 22.51%       │ 36.00%       │
└──────────────────────┴────────────┴──────────────┴──────────────┴────────────┴──────────────┴──────────────┴──────────────┘
```

### Pairwise Comparisons Table

```
================================================================================
                          PAIRWISE COMPARISONS
================================================================================

Significance level: α = 0.05
Bonferroni correction applied: α = 0.0250 (2 comparisons)

┌─────────────────┬─────────────────┬────────────┬────────────┬────────────┬────────────┬────────┬──────────────┬──────────────────────────────────────────┐
│ Control         │ Treatment       │ Abs Lift   │ Rel Lift   │ χ² Stat    │ p-value    │ Sig?   │ Effect Size  │ Recommendation                           │
├─────────────────┼─────────────────┼────────────┼────────────┼────────────┼────────────┼────────┼──────────────┼──────────────────────────────────────────┤
│ control         │ assertive_close │ +12.78%    │ +51.1%     │ 6.82       │ 0.0090     │ ✓      │ +0.267 (Med) │ ✅ assertive_close wins (medium effect)  │
│ control         │ empathetic_open │ +3.89%     │ +15.6%     │ 0.68       │ 0.4098     │ ✗      │ +0.081 (Sma) │ ⚖️  No statistically significant differ  │
└─────────────────┴─────────────────┴────────────┴────────────┴────────────┴────────────┴────────┴──────────────┴──────────────────────────────────────────┘
```

### Summary

```
================================================================================
                                  SUMMARY
================================================================================

Total variants analyzed:     3
Total samples (outcomes):    540
Total uses (selections):     540
Minimum sample size:         30
Comparisons performed:       2
Bonferroni-corrected α:      0.0250

✓ Found 1 significant improvement(s):
  • assertive_close beats control (+51.1% lift, p=0.0090)
```

## Interpretation Guide

### Statistical Significance

- **p-value < 0.05**: Result is statistically significant (likely not due to chance)
- **p-value ≥ 0.05**: No significant difference detected

### Effect Size (Cohen's h)

| Effect Size | Interpretation | Actionable? |
|-------------|----------------|-------------|
| |h| < 0.2   | Small          | Monitor, may not be practically significant |
| 0.2 ≤ |h| < 0.5 | Medium    | Worth considering for deployment |
| |h| ≥ 0.5   | Large          | Strong candidate for winner |

### Confidence Intervals

- **Non-overlapping CIs**: Strong evidence of difference
- **Overlapping CIs**: Difference may not be significant
- **Wide CIs**: Need more data (small sample size)

### Relative Lift

- **+20% to +50%**: Moderate improvement, worth testing further
- **+50% or more**: Large improvement, strong winner candidate
- **Negative lift**: Treatment performs worse than control

## Sample Size Guidelines

### Minimum Samples for Significance

| Baseline Conv Rate | Min Samples per Variant | To Detect |
|---------------------|-------------------------|-----------|
| 10%                 | 385                     | 5% absolute lift (to 15%) |
| 20%                 | 156                     | 10% absolute lift (to 30%) |
| 30%                 | 138                     | 10% absolute lift (to 40%) |
| 50%                 | 196                     | 10% absolute lift (to 60%) |

**Rule of thumb**: At least 30 samples per variant for chi-square test validity

### Calculating Required Sample Size

```python
# For 80% power, α = 0.05
from scipy.stats import norm

def sample_size_calculator(p1, p2, alpha=0.05, power=0.8):
    """
    Calculate required sample size per variant.

    Args:
        p1: Control conversion rate (e.g., 0.25)
        p2: Expected treatment conversion rate (e.g., 0.35)
        alpha: Significance level (default 0.05)
        power: Statistical power (default 0.8)
    """
    z_alpha = norm.ppf(1 - alpha/2)
    z_beta = norm.ppf(power)

    p_avg = (p1 + p2) / 2

    n = (
        (z_alpha * math.sqrt(2 * p_avg * (1 - p_avg)) +
         z_beta * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2)))**2 /
        (p1 - p2)**2
    )

    return math.ceil(n)

# Example: Detect 10% absolute lift from 25% baseline
n = sample_size_calculator(0.25, 0.35)
print(f"Need {n} samples per variant")  # ~138 samples
```

## Decision Framework

### When to Declare a Winner

All conditions must be met:

1. **Statistical significance**: p-value < α (after Bonferroni correction)
2. **Sufficient samples**: Both variants have ≥ min_samples
3. **Practical significance**: Relative lift ≥ 10% OR effect size ≥ 0.2
4. **Business impact**: Improvement worth implementation cost

### When to Continue Testing

- p-value is borderline (0.05 < p < 0.10)
- Confidence intervals overlap significantly
- Sample size < minimum required
- Effect size is small but positive trend

### When to Stop a Losing Variant

- p-value < 0.05 AND treatment performs worse
- Large negative effect size (h < -0.2)
- Confidence interval upper bound < control lower bound

## CSV Export Format

The exported CSV contains two sections:

### Section 1: Variant Summary

| Column | Description |
|--------|-------------|
| Variant Name | Name of the variant |
| Status | Active/Inactive |
| Is Winner | Yes/No (manually marked) |
| Successes | Number of conversions |
| Failures | Number of non-conversions |
| Total Samples | Successes + Failures |
| Conversion Rate | Decimal format (e.g., 0.2500) |
| CI Lower (95%) | Lower bound of confidence interval |
| CI Upper (95%) | Upper bound of confidence interval |
| Description | Variant description |

### Section 2: Pairwise Comparisons

| Column | Description |
|--------|-------------|
| Control | Control variant name |
| Treatment | Treatment variant name |
| Absolute Lift | Difference in conversion rates |
| Relative Lift | Percentage improvement |
| Chi-Square Stat | χ² test statistic |
| p-value | Probability of result by chance |
| Significant (α=0.05) | Yes/No |
| Effect Size (Cohen's h) | Magnitude of difference |
| Recommendation | Human-readable action |

## Common Workflows

### Workflow 1: Weekly A/B Test Review

```bash
# 1. Get active prompt version ID from database
psql -U carboncraft -d carboncraft_db -c \
  "SELECT id, version FROM prompt_versions WHERE is_active = true;"

# 2. Run comparison with export
docker exec -it carboncraft_backend python scripts/compare_variants.py \
  --prompt-version-id <uuid> \
  --detailed \
  --export /opt/carboncraft/exports/weekly_ab_test_$(date +%Y%m%d).csv

# 3. Review results and decide on winner
# 4. If winner found, update database:
psql -U carboncraft -d carboncraft_db -c \
  "UPDATE prompt_variants SET is_winner = true WHERE id = '<winner_uuid>';"
```

### Workflow 2: Pre-Launch Variant Check

```bash
# Before activating a new prompt version, check if variants have enough data
docker exec -it carboncraft_backend python scripts/compare_variants.py \
  --prompt-version-id <uuid> \
  --min-samples 100

# Look for "⏳ Collect more data" recommendations
```

### Workflow 3: Multi-Variant Tournament

```bash
# Compare all variants to find best performer
docker exec -it carboncraft_backend python scripts/compare_variants.py \
  --prompt-version-id <uuid> \
  --detailed

# Identify top 2 performers
# Run head-to-head comparison
docker exec -it carboncraft_backend python scripts/compare_variants.py \
  --variant-ids "uuid_variant1,uuid_variant2"
```

## Troubleshooting

### "Need at least 2 variants to compare"

**Cause**: Prompt version has only 1 variant or no variants

**Solution**:
```sql
-- Check variant count
SELECT prompt_version_id, COUNT(*)
FROM prompt_variants
GROUP BY prompt_version_id;

-- Verify variants exist
SELECT id, variant_name, is_active
FROM prompt_variants
WHERE prompt_version_id = '<uuid>';
```

### "No statistically significant difference"

**Possible reasons**:
1. Insufficient sample size
2. Variants truly perform the same
3. High variance in results

**Actions**:
- Check sample sizes (should be ≥ 30, ideally ≥ 100)
- Increase test duration to collect more samples
- Review confidence intervals for overlap
- Consider if business impact justifies non-significant lift

### "Bonferroni correction too strict"

**Cause**: Testing many variants reduces α significantly

**Example**: 10 variants = 9 comparisons = α = 0.05/9 = 0.0056

**Solutions**:
- Test fewer variants simultaneously (≤ 4 recommended)
- Use sequential testing instead of all-at-once
- Consider less conservative corrections (Holm-Bonferroni)

### "Insufficient data for chi-square"

**Cause**: Expected frequency < 5 in any cell

**Solution**: Collect more samples or use Fisher's exact test (script uses chi-square)

## Best Practices

### 1. Variant Design

- Test one change at a time (isolate variables)
- Have a clear control variant (baseline)
- Limit to 3-4 variants per test
- Write clear hypotheses

### 2. Sample Collection

- Run tests until minimum sample size reached
- Avoid peeking too early (increases false positive risk)
- Ensure random assignment of users to variants
- Account for seasonality (weekday vs weekend)

### 3. Result Interpretation

- Don't declare winner prematurely
- Consider practical significance, not just statistical
- Look at confidence intervals, not just p-values
- Validate with holdout set before full deployment

### 4. Documentation

- Record test parameters (dates, sample sizes, hypotheses)
- Export results to CSV for audit trail
- Document decision rationale
- Track performance post-deployment

## Related Scripts

- `scripts/analyze_conversations.py` - Analyze individual conversations
- `scripts/extract_patterns.py` - Extract winning patterns
- `scripts/generate_insights.py` - Generate AI insights
- `scripts/create_variant.py` - Create new prompt variants (if exists)

## References

### Statistical Methods

- Wilson, E. B. (1927). "Probable inference, the law of succession, and statistical inference"
- Cohen, J. (1988). "Statistical Power Analysis for the Behavioral Sciences"
- Bonferroni, C. E. (1936). "Teoria statistica delle classi e calcolo delle probabilità"

### A/B Testing Best Practices

- Kohavi, R., Tang, D., & Xu, Y. (2020). "Trustworthy Online Controlled Experiments"
- VanderPlas, J. (2016). "Python Data Science Handbook" - Hypothesis Testing chapter

## Support

For issues or questions:
1. Check database schema: `app/models/prompt_variant.py`
2. Review sample data: `SELECT * FROM prompt_variants LIMIT 5;`
3. Test with synthetic data first
4. Verify scipy installation: `pip list | grep scipy`

---

**Last Updated**: 2025-01-20
**Script Version**: 1.0.0
**Author**: CarbonCraft AI Team
