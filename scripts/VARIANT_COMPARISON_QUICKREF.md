# Variant Comparison Quick Reference

## TL;DR

```bash
# Compare all variants in active prompt version
docker exec -it carboncraft_backend python scripts/compare_variants.py \
  --prompt-version-id <uuid>

# Export results
docker exec -it carboncraft_backend python scripts/compare_variants.py \
  --prompt-version-id <uuid> \
  --export results.csv
```

## Common Commands

### Get Active Prompt Version

```bash
docker exec -it carboncraft_postgres psql -U carboncraft -d carboncraft_db -c \
  "SELECT id, version, is_active, created_at FROM prompt_versions WHERE is_active = true;"
```

### List All Variants for a Version

```bash
docker exec -it carboncraft_postgres psql -U carboncraft -d carboncraft_db -c \
  "SELECT variant_name, success_count, failure_count, conversion_rate, is_active
   FROM prompt_variants
   WHERE prompt_version_id = '<uuid>';"
```

### Run Comparison

```bash
# Basic
python scripts/compare_variants.py --prompt-version-id <uuid>

# With min samples threshold
python scripts/compare_variants.py --prompt-version-id <uuid> --min-samples 100

# Detailed output
python scripts/compare_variants.py --prompt-version-id <uuid> --detailed

# Export to CSV
python scripts/compare_variants.py --prompt-version-id <uuid> --export results.csv

# All options
python scripts/compare_variants.py \
  --prompt-version-id <uuid> \
  --min-samples 50 \
  --detailed \
  --export /opt/carboncraft/exports/ab_test_$(date +%Y%m%d).csv
```

### Compare Specific Variants

```bash
python scripts/compare_variants.py \
  --variant-ids "uuid1,uuid2,uuid3"
```

## Interpreting Results

### Statistical Significance

| p-value | Interpretation | Action |
|---------|----------------|--------|
| < 0.01  | Very strong evidence | Deploy winner |
| 0.01 - 0.05 | Strong evidence | Deploy if effect size good |
| 0.05 - 0.10 | Weak evidence | Continue testing |
| > 0.10  | No evidence | No difference detected |

### Effect Size (Cohen's h)

| Value | Interpretation |
|-------|----------------|
| < 0.2 | Small - may not be worth it |
| 0.2 - 0.5 | Medium - worth considering |
| > 0.5 | Large - strong candidate |

### Sample Size

| Baseline Rate | Min Samples | To Detect |
|---------------|-------------|-----------|
| 10% | 385 | 5% lift → 15% |
| 20% | 156 | 10% lift → 30% |
| 30% | 138 | 10% lift → 40% |
| 50% | 196 | 10% lift → 60% |

**Rule**: Need at least 30 samples per variant for valid chi-square test

## Decision Matrix

### Declare Winner When:

- ✅ p-value < 0.05 (after Bonferroni)
- ✅ Both variants have ≥ 30 samples (ideally 100+)
- ✅ Relative lift ≥ 10% OR effect size ≥ 0.2
- ✅ Business impact justifies change

### Continue Testing When:

- ⏳ Sample size < 30
- ⏳ 0.05 < p-value < 0.10 (trending)
- ⏳ Confidence intervals overlap heavily
- ⏳ Effect size small but positive

### Stop Variant When:

- ❌ p-value < 0.05 AND negative lift
- ❌ Effect size < -0.2
- ❌ Upper CI bound < control lower bound

## Example Workflow

```bash
# 1. Find active prompt version
VERSION_ID=$(docker exec -it carboncraft_postgres psql -U carboncraft -d carboncraft_db -t -c \
  "SELECT id FROM prompt_versions WHERE is_active = true LIMIT 1;" | tr -d '[:space:]')

# 2. Run comparison
docker exec -it carboncraft_backend python scripts/compare_variants.py \
  --prompt-version-id $VERSION_ID \
  --detailed \
  --export /tmp/results_$(date +%Y%m%d).csv

# 3. If winner found, mark it
docker exec -it carboncraft_postgres psql -U carboncraft -d carboncraft_db -c \
  "UPDATE prompt_variants SET is_winner = true WHERE id = '<winner_uuid>';"

# 4. Deactivate losing variants
docker exec -it carboncraft_postgres psql -U carboncraft -d carboncraft_db -c \
  "UPDATE prompt_variants
   SET is_active = false, retired_at = NOW()
   WHERE prompt_version_id = '$VERSION_ID'
   AND id != '<winner_uuid>';"
```

## Output Sections

### 1. Variant Summary Table
- Shows all variants with conversion rates and confidence intervals
- Status indicators: ✓ Active, ✗ Inactive, 🏆 Winner

### 2. Pairwise Comparisons Table
- Compares each variant to control (first variant)
- Shows statistical significance and recommendations

### 3. Summary
- Total counts and Bonferroni-corrected α
- Lists significant improvements

## Testing the Script

```bash
# Create sample data and test
docker exec -it carboncraft_backend python scripts/test_compare_variants.py

# This will:
# - Create test prompt version with 4 variants
# - Provide command to run comparison
# - Offer to cleanup test data
```

## Troubleshooting

### No variants found
```sql
-- Check if prompt version exists
SELECT * FROM prompt_versions WHERE id = '<uuid>';

-- Check if variants exist
SELECT * FROM prompt_variants WHERE prompt_version_id = '<uuid>';
```

### Need at least 2 variants
```sql
-- Count variants
SELECT prompt_version_id, COUNT(*) as variant_count
FROM prompt_variants
GROUP BY prompt_version_id;
```

### Import errors
```bash
# Make sure scipy is installed
docker exec -it carboncraft_backend pip install scipy

# Or add to requirements.txt
echo "scipy>=1.9.0" >> backend/requirements.txt
docker compose build backend
```

## Files

- **Script**: `/opt/carboncraft/scripts/compare_variants.py`
- **Guide**: `/opt/carboncraft/scripts/VARIANT_COMPARISON_GUIDE.md`
- **Test**: `/opt/carboncraft/scripts/test_compare_variants.py`
- **Quick Ref**: `/opt/carboncraft/scripts/VARIANT_COMPARISON_QUICKREF.md`

## Dependencies

- Python 3.11+
- scipy (for statistical tests)
- SQLAlchemy (async)
- PostgreSQL database access

---

**Last Updated**: 2025-01-20
