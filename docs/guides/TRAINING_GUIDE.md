# CarbonCraft AI Manual Training Guide

> **Last Updated**: December 2025
> **Purpose**: Step-by-step guide for manually improving the CarbonCraft AI using Claude Max

---

## Overview

CarbonCraft uses a **Teacher-Student AI system**:
- **Student AI**: Claude Haiku/Sonnet handles real-time customer conversations
- **Teacher AI**: Claude Opus (via Claude Max subscription) analyzes conversations and improves prompts

This guide covers how to run manual training sessions to continuously improve the AI.

---

## Prerequisites

1. **Claude Max Subscription** (claude.ai/subscription)
   - Required for Claude Projects feature
   - Provides unlimited Opus 4.5 usage for training

2. **Admin Access to Dashboard**
   - Login at https://dashboard-test.carboncraft.in
   - Need admin role for training endpoints

3. **API Token** (for direct API access)
   ```bash
   # Get your token from browser cookies after login
   # Or use the login endpoint
   curl -X POST https://api-test.carboncraft.in/auth/login \
     -H "Content-Type: application/json" \
     -d '{"email": "your@email.com", "password": "yourpassword"}'
   ```

---

## Training Schedule

| Frequency | Task | Time Required |
|-----------|------|---------------|
| Weekly | Quick Analysis (Prompt A) | 15 minutes |
| Bi-weekly | Deep Analysis (Prompt B) | 30-45 minutes |
| Monthly | Full Prompt Review | 1-2 hours |
| As needed | Issue-specific fixes | 15-30 minutes |

---

## Step-by-Step Training Workflow

### Step 1: Export Training Data

Download recent conversations for analysis:

**Option A: Via Dashboard** (Coming soon)
- Go to Settings > Training
- Select date range and filters
- Click "Download Training Package"

**Option B: Via API**
```bash
# Export last 7 days of conversations
curl -X GET "https://api-test.carboncraft.in/admin/training/export/training-package?days=7" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Cookie: access_token=YOUR_TOKEN" \
  --output training_package.zip
```

The ZIP contains:
- `conversations.json` - All conversations with outcomes
- `analysis_prompts/` - 10 analysis prompts ready to use
- `current_prompt.txt` - Current AI system prompt
- `metadata.json` - Export details and stats

---

### Step 2: Create Claude Project

1. Go to [claude.ai/projects](https://claude.ai/projects)
2. Click "New Project"
3. Name it: `CarbonCraft Training - [Date]`
4. Upload to Project Knowledge:
   - `conversations.json`
   - `current_prompt.txt`

---

### Step 3: Select Analysis Prompt

Choose the right prompt for your training goal:

| Prompt | Use When | Time |
|--------|----------|------|
| **A. Quick Analysis** | Weekly check-in, general overview | 5 min |
| **B. Deep Analysis** | Thorough pattern extraction | 15 min |
| **C. Objection Audit** | High "too expensive" complaints | 10 min |
| **D. Tone Calibration** | Customers say AI is too pushy/cold | 10 min |
| **E. Closing Analysis** | Low conversion despite interest | 10 min |
| **F. Full Rewrite** | Major prompt overhaul needed | 15 min |
| **G. Incremental Update** | Quick fix for specific issue | 5 min |
| **H. A/B Test** | Generate 2 approaches to compare | 10 min |
| **I. Validation** | Pre-deploy safety check | 5 min |
| **J. Performance Review** | Weekly metrics review | 10 min |

**Get a specific prompt:**
```bash
curl -X GET "https://api-test.carboncraft.in/admin/training/export/analysis-prompt/quick_analysis" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

**Recommended Workflow:**
```
A (Quick Analysis)
    ↓
Based on issues found:
    B (Deep Analysis) - if patterns unclear
    C (Objection Audit) - if price/trust issues
    D (Tone Calibration) - if tone problems
    E (Closing Analysis) - if conversion low
    ↓
Generate new prompt:
    F (Full Rewrite) - major changes
    G (Incremental Update) - minor fixes
    ↓
I (Validation) - check before deploy
    ↓
Deploy & Monitor
    ↓
J (Performance Review) - next week
```

---

### Step 4: Run Analysis in Claude

1. Start a new chat in your Claude Project
2. Paste the analysis prompt
3. Claude will analyze the conversations
4. Take notes on:
   - Patterns that work well
   - Common failure modes
   - Suggested improvements
   - New objection responses

**Example Analysis Output:**
```
## Key Findings

### What's Working
- Price objection handling with "Rs.300 discount" is effective
- Trust framework (GST + Reviews + Address) converts skeptics

### Issues Found
1. "Tap and pay" questions often get wrong response
2. Marathi customers getting Hindi responses
3. Buying signals like "QR bhejo" sometimes missed

### Recommended Changes
1. Add explicit tap-and-pay handling in FAQ section
2. Strengthen language mirroring rules
3. Add "QR", "scanner", "payment karu" to buying signal patterns
```

---

### Step 5: Update System Prompt

Based on analysis, modify the system prompt:

1. Open current prompt in Claude Project
2. Ask Claude to generate updated version:
   ```
   Based on the analysis, please generate an updated system prompt
   that addresses the issues found. Keep the same structure but
   improve the specific sections identified.
   ```
3. Review Claude's suggestions carefully
4. Make any manual adjustments

---

### Step 6: Validate New Prompt

Before importing, validate the prompt:

```bash
curl -X POST "https://api-test.carboncraft.in/admin/training/import/validate-prompt" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "YOUR_NEW_PROMPT_TEXT_HERE"
  }'
```

Response shows:
- Token count (should be < 50K)
- Section validation
- Safety rule check
- Any warnings

---

### Step 7: Import New Prompt

Once validated, import the new prompt:

```bash
curl -X POST "https://api-test.carboncraft.in/admin/training/import/system-prompt" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "YOUR_NEW_PROMPT_TEXT_HERE",
    "version": "1.2.0",
    "notes": "December 2025 training: Fixed tap-and-pay handling, improved Marathi responses",
    "activate": false
  }'
```

Set `activate: false` first to test before going live.

---

### Step 8: Test Changes

Run the router tests to ensure no regressions:

```bash
# SSH into VPS
ssh root@207.180.211.24

# Run tests
docker exec carboncraft_backend pytest tests/test_claude_router.py -v

# Test specific scenarios manually
docker exec -it carboncraft_backend python -c "
from app.services.claude_router import ClaudeRouter
router = ClaudeRouter()
test_messages = [
    'QR bhejo bhai',
    'tap and pay chalega kya?',
    'price kitna hai?',
    'bahut mehenga hai'
]
for msg in test_messages:
    result = router.route_message(msg)
    print(f'{msg} -> {result.model} ({result.intent})')
"
```

---

### Step 9: Activate & Deploy

If tests pass, activate the new prompt:

```bash
# Activate the prompt version
curl -X POST "https://api-test.carboncraft.in/admin/training/prompts/1.2.0/activate" \
  -H "Authorization: Bearer YOUR_TOKEN"

# Restart backend to pick up changes
ssh root@207.180.211.24 "cd /opt/carboncraft && docker compose restart backend"
```

---

### Step 10: Monitor Results

Track performance over the next 7 days:

**Key Metrics to Watch:**
- Conversion rate (should stay same or improve)
- Escalation rate (should stay same or decrease)
- Customer satisfaction signals
- Model usage (Haiku vs Sonnet ratio)

**Get training stats:**
```bash
curl -X GET "https://api-test.carboncraft.in/admin/training/stats" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

---

## API Reference

### Export Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /admin/training/export/training-package` | Download complete training ZIP |
| `GET /admin/training/export/conversations` | Export conversations as JSON |
| `GET /admin/training/export/system-prompt` | Get current active prompt |
| `GET /admin/training/export/analysis-prompts/list` | List all analysis prompts |
| `GET /admin/training/export/analysis-prompt/{type}` | Get specific prompt |
| `GET /admin/training/export/recommended-prompt?issue_type=X` | Get prompt for issue |

### Import Endpoints

| Endpoint | Description |
|----------|-------------|
| `POST /admin/training/import/validate-prompt` | Validate before import |
| `POST /admin/training/import/system-prompt` | Import new prompt version |
| `GET /admin/training/import/suggest-version` | Get next version number |

### Prompt Management

| Endpoint | Description |
|----------|-------------|
| `GET /admin/training/prompts` | List all prompt versions |
| `GET /admin/training/prompts/current` | Get active prompt |
| `GET /admin/training/prompts/{version}` | Get specific version |
| `POST /admin/training/prompts/{version}/activate` | Activate a version |
| `POST /admin/training/prompts/{version}/compare` | Compare two versions |

### Stats & Metrics

| Endpoint | Description |
|----------|-------------|
| `GET /admin/training/stats` | Overall training stats |
| `GET /admin/training/costs` | API cost summary |
| `GET /admin/training/metrics/dashboard` | Dashboard metrics |
| `GET /admin/training/metrics/trend` | Performance trends |

---

## Troubleshooting

### "Validation failed: Missing section"

The prompt must include these sections:
- `## IDENTITY`
- `## PRODUCT PRICING`
- `## SAFETY RULES`

Check that your prompt has all required sections.

### "Token count too high"

Maximum prompt size is 50K tokens. If exceeded:
1. Remove verbose examples
2. Consolidate similar patterns
3. Use bullet points instead of paragraphs

### "Tests failing after update"

1. Check router patterns match new prompt
2. Verify intent categories are consistent
3. Roll back: `POST /prompts/{old_version}/activate`

### "AI responses changed unexpectedly"

Check if prompt was accidentally updated:
```bash
curl -X GET "https://api-test.carboncraft.in/admin/training/prompts?limit=5" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

Compare recent versions with `/prompts/{v1}/compare` endpoint.

---

## Best Practices

### Do's

- **Export before import**: Always backup current prompt
- **Test incrementally**: Small changes, measure impact
- **Document changes**: Add clear version notes
- **Review safety rules**: Never weaken CVV/PIN/OTP protection
- **Monitor for 7 days**: Allow enough time to measure impact

### Don'ts

- **Don't skip validation**: Always validate before activating
- **Don't change too much**: Max 3-5 changes per training session
- **Don't ignore failures**: Low conversion = rollback immediately
- **Don't rush**: Better to train thoroughly than frequently

---

## Files Reference

| File | Location | Purpose |
|------|----------|---------|
| Active System Prompt | `backend/app/services/ai_service.py` | CLAUDE_SALES_SYSTEM_PROMPT |
| Router Patterns | `backend/app/services/claude_router.py` | Intent classification |
| Training Export | `backend/app/services/training_export_service.py` | Generates training data |
| Training Import | `backend/app/services/training_import_service.py` | Validates/imports prompts |
| Training API | `backend/app/api/admin/training.py` | All training endpoints |
| Original Training | `Teacher_ClaudeOpus_4.5/` | Initial Claude Max training |

---

## Quick Commands

```bash
# Export training package
curl -X GET "https://api-test.carboncraft.in/admin/training/export/training-package?days=7" \
  -H "Authorization: Bearer $TOKEN" --output training.zip

# List prompt versions
curl -X GET "https://api-test.carboncraft.in/admin/training/prompts" \
  -H "Authorization: Bearer $TOKEN"

# Get current prompt
curl -X GET "https://api-test.carboncraft.in/admin/training/prompts/current" \
  -H "Authorization: Bearer $TOKEN"

# Validate new prompt
curl -X POST "https://api-test.carboncraft.in/admin/training/import/validate-prompt" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"prompt": "..."}'

# Import and activate
curl -X POST "https://api-test.carboncraft.in/admin/training/import/system-prompt" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"prompt": "...", "version": "1.2.0", "activate": true}'

# Run tests
docker exec carboncraft_backend pytest tests/test_claude_router.py -v

# Restart backend
docker compose restart backend
```

---

*For questions or issues, check the main CLAUDE.md or contact the development team.*
