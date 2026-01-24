# Prompt Variant Deployment Script

## Overview

`deploy_prompt_variant.py` is a CLI tool for manually deploying prompt variants to production in the CarbonCraft AI system.

## Features

- **Deploy by ID or Name**: Specify variant by UUID or human-readable name
- **Validation**: Ensures variant meets quality thresholds before deployment
- **Confidence Thresholds**: Requires minimum 60% confidence by default (configurable)
- **Sample Size Check**: Requires at least 30 conversation uses for statistical significance
- **Retirement**: Automatically retires currently active variants/versions
- **Audit Trail**: Logs deployment events to database
- **Notifications**: Sends alerts to admin channels (email/Slack/WhatsApp)
- **Dry Run Mode**: Test validation without actually deploying
- **Force Mode**: Emergency override for critical deployments

## Prerequisites

1. Database must be accessible
2. Variant must exist in `prompt_variants` table
3. Associated `PromptVersion` must exist
4. Variant must have performance data (uses, successes, failures)

## Installation

The script is included in the backend Docker image. After making changes:

```bash
# Rebuild backend container
cd /opt/carboncraft
docker compose build backend
docker compose up -d backend

# Verify script is available
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py --help
```

## Usage

### Basic Deployment

```bash
# Deploy by variant ID
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id abc-123-def-456

# Deploy by variant name
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-name "control"
```

### Advanced Options

```bash
# Dry run (validate without deploying)
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id abc-123 \
  --dry-run

# Force deployment (skip validation)
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id abc-123 \
  --force

# Custom confidence threshold (70% instead of default 60%)
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id abc-123 \
  --min-confidence 0.7

# Verbose logging
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id abc-123 \
  --verbose
```

## Command-Line Arguments

| Argument | Type | Required | Default | Description |
|----------|------|----------|---------|-------------|
| `--variant-id` | UUID | Yes* | - | UUID of the variant to deploy |
| `--variant-name` | String | Yes* | - | Name of variant (e.g., "control") |
| `--min-confidence` | Float | No | 0.6 | Minimum confidence score (0.0-1.0) |
| `--force` | Flag | No | False | Skip validation checks |
| `--dry-run` | Flag | No | False | Validate only, don't deploy |
| `--verbose` | Flag | No | False | Enable verbose logging |

\* Either `--variant-id` or `--variant-name` is required (mutually exclusive)

## Validation Checks

The script performs the following validation before deployment:

### 1. Sample Size
- **Requirement**: Minimum 30 conversation uses
- **Reason**: Statistical significance threshold
- **Override**: Use `--force` to skip

### 2. Conversion Rate
- **Requirement**: Conversion rate must be calculated
- **Reason**: Ensures variant has outcome data
- **Override**: Use `--force` to skip

### 3. Confidence Score
- **Requirement**: Minimum 60% confidence (default)
- **Reason**: Ensures variant performs better than control
- **Override**: Adjust with `--min-confidence` or use `--force`

### 4. Outcome Data
- **Requirement**: At least 1 success or failure
- **Reason**: Ensures variant has been evaluated
- **Override**: Use `--force` to skip

## Deployment Process

When you deploy a variant, the script:

1. **Finds Variant**: Looks up variant by ID or name
2. **Validates**: Checks sample size, confidence, outcomes
3. **Gets Prompt Version**: Retrieves associated PromptVersion
4. **Retires Active**: Deactivates currently active variants/versions
5. **Activates Variant**: Sets `is_active=True`, `is_winner=True`
6. **Activates Version**: Sets prompt version as active
7. **Updates Claude Agent**: Notifies Claude Agent service (if configured)
8. **Logs Deployment**: Creates audit record in `learning_alerts` table
9. **Sends Notification**: Alerts admin via email/Slack/WhatsApp

## Database Changes

### Tables Modified

| Table | Action | Fields Updated |
|-------|--------|----------------|
| `prompt_variants` | UPDATE | `is_active`, `is_winner`, `activated_at`, `retired_at` |
| `prompt_versions` | UPDATE | `is_active`, `activated_at`, `deactivated_at` |
| `learning_alerts` | INSERT | New deployment log record |

### Before Deployment

```sql
-- Current active variant
SELECT id, variant_name, is_active, is_winner
FROM prompt_variants
WHERE is_active = true;
```

### After Deployment

```sql
-- New active variant
SELECT id, variant_name, is_active, is_winner, activated_at
FROM prompt_variants
WHERE is_active = true;

-- Deployment log
SELECT title, message, created_at
FROM learning_alerts
WHERE alert_type = 'variant_convergence'
ORDER BY created_at DESC
LIMIT 1;
```

## Examples

### Example 1: Deploy Winning Variant from A/B Test

```bash
# Find the winning variant
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "
  SELECT id, variant_name, conversion_rate, confidence_score, total_uses
  FROM prompt_variants
  WHERE confidence_score > 0.6
  ORDER BY conversion_rate DESC
  LIMIT 5;
"

# Deploy it (assuming ID is found)
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id <uuid-from-query>
```

### Example 2: Emergency Rollback to Control

```bash
# Deploy control variant (even if it doesn't meet confidence threshold)
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-name "control" \
  --force
```

### Example 3: Test Deployment (Dry Run)

```bash
# Validate before actually deploying
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id abc-123 \
  --dry-run

# If validation passes, deploy for real
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id abc-123
```

## Output Example

```
============================================================
PROMPT VARIANT DEPLOYMENT
============================================================
✓ Found variant: variant_a (ID: abc-123-def-456)

Validating variant...
✓ Sample size: 150 uses
✓ Conversion rate: 32.5%
✓ Confidence score: 72.3%
✓ Outcomes: 48 successes, 102 failures
✓ All validation checks passed

Retiring current active variants...
✓ Retired 1 active variant(s)

Retiring current active prompt versions...
✓ Retired 1 active prompt version(s)

Activating variant 'variant_a'...
✓ Variant activated

Activating prompt version 2.1.0...
✓ Prompt version activated

Updating Claude Agent service...
⚠️  Claude Agent update not implemented yet. Manual restart may be required.

Logging deployment...
✓ Deployment logged to database

Sending admin notification...
✓ Notification prepared (sending not implemented)

Notification message:
🚀 *Prompt Variant Deployed*

*Variant:* variant_a
*Version:* 2.1.0
*Conversion Rate:* 32.5%
*Total Uses:* 150
*Confidence:* 72.3%

*Deployed at:* 2026-01-20 20:30:45 UTC
*Deployed by:* Manual deployment script

============================================================
✅ DEPLOYMENT SUCCESSFUL
============================================================
Variant: variant_a
Version: 2.1.0
Deployed at: 2026-01-20 20:30:45 UTC
```

## Error Handling

### Variant Not Found

```
❌ Variant not found
```

**Solution**: Check variant ID/name, query database to find available variants.

### Insufficient Sample Size

```
❌ Insufficient sample size: 15 uses (minimum 30 required)
```

**Solution**: Wait for more data, or use `--force` if urgent.

### Low Confidence Score

```
❌ Confidence score too low: 45.0% (minimum 60.0% required)
```

**Solution**: Wait for better performance, adjust `--min-confidence`, or use `--force`.

### No Outcome Data

```
❌ No outcome data (0 successes + 0 failures)
```

**Solution**: Ensure variant has been tested and outcomes recorded.

## Notifications

### Channels Supported

| Channel | Status | Configuration |
|---------|--------|---------------|
| Database | ✅ Implemented | Always enabled |
| Email | 🚧 Placeholder | Requires SMTP config |
| Slack | 🚧 Placeholder | Requires webhook URL |
| WhatsApp | 🚧 Placeholder | Requires API integration |

### Implementing Notifications

To add email/Slack/WhatsApp notifications, update the `_send_notification` method:

```python
async def _send_notification(self, variant, prompt_version):
    # Email
    if settings.smtp_enabled:
        await self._send_email_notification(...)

    # Slack
    if settings.slack_webhook_url:
        await self._send_slack_notification(...)

    # WhatsApp
    if settings.whatsapp_api_enabled:
        await self._send_whatsapp_notification(...)
```

## Integration with Claude Agent

### Current Status

The script includes a placeholder for updating the Claude Agent service. The actual implementation depends on your architecture:

### Option 1: Shared Volume

```python
async def _update_claude_agent_prompt(self, prompt_version):
    # Write prompt to shared file
    with open('/shared/prompts/active_prompt.txt', 'w') as f:
        f.write(prompt_version.system_prompt)
```

### Option 2: API Call

```python
async def _update_claude_agent_prompt(self, prompt_version):
    async with httpx.AsyncClient() as client:
        await client.post(
            f"{settings.claude_agent_url}/update-prompt",
            json={"system_prompt": prompt_version.system_prompt}
        )
```

### Option 3: Redis Pub/Sub

```python
async def _update_claude_agent_prompt(self, prompt_version):
    await redis_client.publish(
        'prompt_updates',
        json.dumps({
            'version': prompt_version.version,
            'system_prompt': prompt_version.system_prompt
        })
    )
```

## Troubleshooting

### Script Not Found

```
python: can't open file '/app/scripts/deploy_prompt_variant.py'
```

**Solution**: Rebuild backend container to include new script:

```bash
cd /opt/carboncraft
docker compose build backend
docker compose up -d backend
```

### Import Errors

```
ModuleNotFoundError: No module named 'app'
```

**Solution**: Ensure Python path is correct. The script sets `sys.path.insert(0, '/app')`.

### Database Connection Failed

```
asyncpg.exceptions.CannotConnectNowError
```

**Solution**: Check database is running:

```bash
docker ps | grep postgres
docker logs carboncraft_postgres
```

### Permission Denied

```
PermissionError: [Errno 13] Permission denied
```

**Solution**: Ensure script is executable:

```bash
chmod +x /opt/carboncraft/backend/scripts/deploy_prompt_variant.py
```

## Best Practices

### 1. Always Dry Run First

```bash
# Test before deploying
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id abc-123 \
  --dry-run
```

### 2. Monitor Performance After Deployment

```sql
-- Check conversion rate after deployment
SELECT
    DATE(created_at) as date,
    COUNT(*) as total_conversations,
    COUNT(*) FILTER (WHERE outcome = 'CONVERTED') as conversions,
    ROUND(100.0 * COUNT(*) FILTER (WHERE outcome = 'CONVERTED') / COUNT(*), 2) as conversion_rate
FROM training_conversations
WHERE created_at > (SELECT activated_at FROM prompt_versions WHERE is_active = true)
GROUP BY DATE(created_at)
ORDER BY date DESC;
```

### 3. Keep Deployment History

```sql
-- View deployment history
SELECT
    title,
    message,
    context->>'variant_name' as variant,
    context->>'prompt_version' as version,
    context->>'conversion_rate' as conv_rate,
    created_at
FROM learning_alerts
WHERE alert_type = 'variant_convergence'
ORDER BY created_at DESC
LIMIT 10;
```

### 4. Have Rollback Plan

Before deploying, note the current active variant so you can rollback if needed:

```bash
# Get current active variant
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "
  SELECT id, variant_name
  FROM prompt_variants
  WHERE is_active = true;
"

# If new deployment fails, rollback
docker exec carboncraft_backend python /app/scripts/deploy_prompt_variant.py \
  --variant-id <old-variant-id> \
  --force
```

## Security Considerations

1. **Access Control**: Only admins should have access to run this script
2. **Audit Trail**: All deployments are logged in `learning_alerts` table
3. **Validation**: Default validation prevents deploying poor-performing variants
4. **Force Mode**: Use sparingly and document why validation was skipped

## Related Scripts

- `run_teacher_analysis.py` - Analyzes conversations and extracts patterns
- `test_prompt_generator.py` - Tests prompt generation and variant creation
- `test_llm_judge.py` - Tests LLM-based conversation evaluation

## Support

For issues or questions:
1. Check logs: `docker logs carboncraft_backend`
2. Review database: Query `prompt_variants` and `prompt_versions` tables
3. Check script source: `/opt/carboncraft/backend/scripts/deploy_prompt_variant.py`
