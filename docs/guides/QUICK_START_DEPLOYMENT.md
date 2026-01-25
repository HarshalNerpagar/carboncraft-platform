# Quick Start: Deploy Prompt Variant

## Prerequisites Check

```bash
# 1. Check if backend container is running
docker ps | grep carboncraft_backend

# 2. Rebuild backend to include new script (first time only)
cd /opt/carboncraft
docker compose build backend
docker compose up -d backend
```

## Find Available Variants

```bash
# List all variants with performance metrics
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "
SELECT
    pv.id,
    pv.variant_name,
    pv.is_active,
    pv.is_winner,
    pv.total_uses,
    pv.success_count,
    pv.failure_count,
    ROUND(pv.conversion_rate * 100, 1) as conv_rate_pct,
    ROUND(pv.confidence_score * 100, 1) as confidence_pct,
    prom.version as prompt_version
FROM prompt_variants pv
JOIN prompt_versions prom ON pv.prompt_version_id = prom.id
ORDER BY pv.created_at DESC
LIMIT 10;
"
```

## Deploy Variant

### Standard Deployment (Recommended)

```bash
# Step 1: Test with dry run
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id <uuid-from-query> \
  --dry-run

# Step 2: If validation passes, deploy
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id <uuid-from-query>
```

### Deploy by Name

```bash
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-name "control"
```

### Emergency Override (Use with Caution)

```bash
# Force deployment even if validation fails
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id <uuid> \
  --force
```

## Verify Deployment

```bash
# Check currently active variant
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "
SELECT
    pv.variant_name,
    pv.activated_at,
    prom.version,
    pv.conversion_rate,
    pv.total_uses
FROM prompt_variants pv
JOIN prompt_versions prom ON pv.prompt_version_id = prom.id
WHERE pv.is_active = true;
"

# View deployment log
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "
SELECT title, message, created_at
FROM learning_alerts
WHERE alert_type = 'variant_convergence'
ORDER BY created_at DESC
LIMIT 1;
"
```

## Rollback (If Needed)

```bash
# Find previous variant
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "
SELECT id, variant_name, retired_at
FROM prompt_variants
WHERE retired_at IS NOT NULL
ORDER BY retired_at DESC
LIMIT 1;
"

# Rollback to previous variant
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id <previous-uuid> \
  --force
```

## Common Commands

```bash
# Help
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py --help

# Dry run
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id <uuid> \
  --dry-run

# Custom confidence threshold
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id <uuid> \
  --min-confidence 0.7

# Verbose logging
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id <uuid> \
  --verbose
```

## Troubleshooting

### Script Not Found
```bash
# Rebuild backend container
cd /opt/carboncraft
docker compose build backend
docker compose up -d backend
```

### No Variants Found
```bash
# Check if variants exist
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "
SELECT COUNT(*) FROM prompt_variants;
"

# If none exist, generate some first
docker exec carboncraft_backend python /app/scripts/test_prompt_generator.py
```

### Validation Fails
- Check sample size (need 30+ uses)
- Check confidence score (need 60%+ by default)
- Use `--force` for emergency override

## Full Documentation

See detailed documentation:
- `/opt/carboncraft/backend/scripts/DEPLOY_PROMPT_VARIANT_README.md`
- `/opt/carboncraft/DEPLOYMENT_SCRIPT_SUMMARY.md`
