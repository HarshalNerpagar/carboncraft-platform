# Weekly Learning Cycle - Automated Teacher-Student AI Training

Automated orchestration of the Teacher-Student learning system that runs weekly to continuously improve the Student AI (Sarvam-M) based on real production conversations.

## Overview

This system implements a complete automated learning cycle that:

1. **Selects** top 100 production conversations based on quality scoring
2. **Imports** them into the training database
3. **Summarizes** conversations using Claude Haiku (cost-efficient)
4. **Analyzes** conversations using Claude Sonnet (high-quality pattern extraction)
5. **Extracts** patterns and consolidates with existing knowledge base
6. **Detects** performance drift and conversation pattern changes
7. **Generates** 2-3 optimized prompt variants
8. **Updates** PromptVersion table with new prompts
9. **Sends** summary notification to admin

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                  WEEKLY LEARNING CYCLE                          │
│                  (Every Sunday 2 AM)                            │
└─────────────────────────────────────────────────────────────────┘
                            │
                            ▼
        ┌──────────────────────────────────────┐
        │  STEP 1: SELECT TOP CONVERSATIONS    │
        │  - Score: Conversion + Quality + Age │
        │  - Top 100 from last 7 days          │
        └──────────────────────────────────────┘
                            │
                            ▼
        ┌──────────────────────────────────────┐
        │  STEP 2: EXPORT & IMPORT             │
        │  - Convert to WhatsApp format        │
        │  - Import into TrainingConversation  │
        └──────────────────────────────────────┘
                            │
                            ▼
        ┌──────────────────────────────────────┐
        │  STEP 3: SUMMARIZE (Haiku)           │
        │  - Batch API (50% discount)          │
        │  - Compress to 500 words             │
        └──────────────────────────────────────┘
                            │
                            ▼
        ┌──────────────────────────────────────┐
        │  STEP 4: ANALYZE (Sonnet)            │
        │  - Batch API (50% discount)          │
        │  - Extract patterns, objections      │
        └──────────────────────────────────────┘
                            │
                            ▼
        ┌──────────────────────────────────────┐
        │  STEP 5: EXTRACT PATTERNS            │
        │  - Consolidate with existing         │
        │  - Identify new, reinforced, deprecated │
        └──────────────────────────────────────┘
                            │
                            ▼
        ┌──────────────────────────────────────┐
        │  STEP 6: DETECT DRIFT                │
        │  - Compare recent vs baseline        │
        │  - Flag if quality declining         │
        └──────────────────────────────────────┘
                            │
                            ▼
        ┌──────────────────────────────────────┐
        │  STEP 7: GENERATE PROMPTS            │
        │  - Create 2-3 optimized variants     │
        │  - Update PromptVersion table        │
        └──────────────────────────────────────┘
                            │
                            ▼
        ┌──────────────────────────────────────┐
        │  STEP 8: FINALIZE & NOTIFY           │
        │  - Send summary email                │
        │  - Update cycle record               │
        └──────────────────────────────────────┘
```

## Conversation Scoring Algorithm

Each conversation is scored to determine training value:

```python
score = 0

# 1. Conversion bonus (did they buy?)
if conversation.order_id:
    score += 100

# 2. LLM quality score (if available from analysis)
if analysis.handling_quality:
    score += analysis.handling_quality * 100  # 0-100 points

# 3. Message count bonus (more messages = more training data)
score += min(conversation.message_count, 20)

# 4. Customer engagement (multiple messages from customer)
if customer_message_count >= 3:
    score += 10

# 5. Recency bonus (newer conversations more relevant)
age_days = (now - conversation.created_at).days
recency_bonus = max(0, 10 - (age_days / 7 * 10))  # Linear decay
score += recency_bonus

# Top 100 conversations by score are selected
```

## Cost Optimization

The system is designed for minimal API costs:

| Operation | Model | Base Cost | Batch Discount | Effective Cost |
|-----------|-------|-----------|----------------|----------------|
| Summarize | Haiku | $1/M tokens | 50% | **$0.50/M** |
| Analyze | Sonnet | $3/M input, $15/M output | 50% | **$1.50/M input, $7.50/M output** |
| Consolidate | Sonnet | $3/M input, $15/M output | 50% | **$1.50/M input, $7.50/M output** |
| Optimize Prompt | Sonnet | $3/M input, $15/M output | 50% | **$1.50/M input, $7.50/M output** |

**Additional savings:**
- Prompt caching: Up to 90% savings on repeated content
- Batch API: 50% discount on all operations
- Smart compression: Reduces token count by 60-70%

**Estimated cost per cycle (100 conversations):**
- Summarization: ~$0.50
- Analysis: ~$3.00
- Pattern extraction: ~$1.00
- Prompt optimization: ~$0.50
- **Total: ~$5.00 per week**

## Error Recovery

The system implements checkpoint-based recovery:

```python
# Each step is checkpointed
checkpoint.mark_step_complete("select_conversations", metadata={...})

# If failure occurs, resume from last checkpoint
python -m app.tasks.weekly_learning_cycle --resume <cycle_id>

# Checkpoint file location
/tmp/learning_cycle_<cycle_id>.checkpoint
```

**Checkpointed steps:**
1. `select_conversations` - Conversation IDs saved
2. `import_conversations` - Batch ID saved
3. `summarize` - Summary count saved
4. `analyze` - Analysis count saved
5. `extract_patterns` - Pattern count saved
6. `detect_drift` - Drift info saved
7. `generate_prompts` - Prompt versions saved
8. `finalize` - Complete

## Usage

### Manual Execution (Testing)

```bash
# Run in dry-run mode (no prompts updated, no emails sent)
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle --dry-run

# Run actual learning cycle
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle

# Force prompt update even if not needed
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle --force-prompt-update

# Customize parameters
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle \
    --top-n 50 \
    --lookback-days 14

# Resume from checkpoint after failure
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle \
    --resume <cycle_id_from_logs>
```

### Automated Scheduling (Cron)

Add to crontab to run every Sunday at 2 AM:

```bash
# Edit crontab
crontab -e

# Add this line:
0 2 * * 0 cd /opt/carboncraft && docker exec carboncraft_backend python -m app.tasks.weekly_learning_cycle >> /var/log/carboncraft/learning_cycle_cron.log 2>&1
```

**Verify cron job:**
```bash
# List cron jobs
crontab -l

# Check cron logs
grep CRON /var/log/syslog

# Check learning cycle logs
tail -f /var/log/carboncraft/learning_cycle.log
```

### Systemd Timer (Alternative to Cron)

Create systemd timer for more reliable scheduling:

```bash
# Create service file
sudo nano /etc/systemd/system/carboncraft-learning-cycle.service
```

```ini
[Unit]
Description=CarbonCraft Weekly Learning Cycle
After=docker.service
Requires=docker.service

[Service]
Type=oneshot
WorkingDirectory=/opt/carboncraft
ExecStart=/usr/bin/docker exec carboncraft_backend python -m app.tasks.weekly_learning_cycle
StandardOutput=append:/var/log/carboncraft/learning_cycle.log
StandardError=append:/var/log/carboncraft/learning_cycle.log

[Install]
WantedBy=multi-user.target
```

```bash
# Create timer file
sudo nano /etc/systemd/system/carboncraft-learning-cycle.timer
```

```ini
[Unit]
Description=CarbonCraft Weekly Learning Cycle Timer
Requires=carboncraft-learning-cycle.service

[Timer]
# Run every Sunday at 2 AM
OnCalendar=Sun *-*-* 02:00:00
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
# Enable and start timer
sudo systemctl daemon-reload
sudo systemctl enable carboncraft-learning-cycle.timer
sudo systemctl start carboncraft-learning-cycle.timer

# Check timer status
sudo systemctl status carboncraft-learning-cycle.timer
sudo systemctl list-timers
```

## Configuration

### Environment Variables

Required:
- `ANTHROPIC_API_KEY` - For Teacher AI (Claude)
- `DATABASE_URL` - PostgreSQL connection string

Optional:
- `ADMIN_EMAIL` - Email for summary notifications
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` - For email sending

### Script Parameters

Customize behavior with command-line arguments:

```python
--dry-run              # Don't update prompts or send emails
--resume <cycle_id>    # Resume from checkpoint
--force-prompt-update  # Force prompt generation
--top-n <N>           # Number of conversations (default: 100)
--lookback-days <N>   # Days to look back (default: 7)
```

## Monitoring

### Check Cycle Status

```sql
-- View recent cycles
SELECT
    cycle_number,
    status,
    conversations_analyzed,
    new_patterns_discovered,
    prompt_updated,
    total_cost_usd,
    started_at,
    completed_at
FROM learning_cycles
ORDER BY cycle_number DESC
LIMIT 10;

-- View active/failed cycles
SELECT * FROM learning_cycles
WHERE status IN ('processing', 'failed')
ORDER BY started_at DESC;
```

### Logs

```bash
# Real-time logs
docker logs -f carboncraft_backend | grep "LEARNING CYCLE"

# Log files
tail -f /var/log/carboncraft/learning_cycle.log

# Check for errors
grep ERROR /var/log/carboncraft/learning_cycle.log
```

### Progress Tracking

The system emits real-time progress events:

```python
# Listen to progress via WebSocket or database
SELECT * FROM progress_events
WHERE session_id LIKE 'learning_cycle_%'
ORDER BY created_at DESC;
```

## Troubleshooting

### Common Issues

**1. Cycle fails with "No conversations to process"**
```bash
# Check if there are recent conversations
SELECT COUNT(*) FROM conversations
WHERE created_at >= NOW() - INTERVAL '7 days'
  AND message_count >= 5;

# Solution: Adjust --lookback-days or --top-n parameters
```

**2. API rate limit errors**
```bash
# Claude API has rate limits
# Wait 1 minute and resume
python -m app.tasks.weekly_learning_cycle --resume <cycle_id>

# Or reduce batch size in code (NOT RECOMMENDED)
```

**3. Out of memory errors**
```bash
# Check container memory
docker stats carboncraft_backend

# Solution: Process fewer conversations
python -m app.tasks.weekly_learning_cycle --top-n 50
```

**4. Checkpoint not resuming properly**
```bash
# Check checkpoint file
cat /tmp/learning_cycle_<cycle_id>.checkpoint

# If corrupted, delete and restart
rm /tmp/learning_cycle_<cycle_id>.checkpoint
# Then manually mark cycle as failed and start new one
```

### Debug Mode

Run with verbose logging:

```python
# In the script, set logging to DEBUG
import logging
logging.basicConfig(level=logging.DEBUG)

# Or via environment
export LOG_LEVEL=DEBUG
docker exec -it carboncraft_backend python -m app.tasks.weekly_learning_cycle --dry-run
```

## Performance Metrics

Track cycle performance over time:

```sql
-- Average cost per cycle
SELECT
    AVG(total_cost_usd) as avg_cost,
    AVG(conversations_analyzed) as avg_conversations,
    AVG(new_patterns_discovered) as avg_new_patterns,
    AVG(EXTRACT(EPOCH FROM (completed_at - started_at))/60) as avg_duration_minutes
FROM learning_cycles
WHERE status = 'completed';

-- Prompt update frequency
SELECT
    COUNT(*) as total_cycles,
    SUM(CASE WHEN prompt_updated THEN 1 ELSE 0 END) as prompts_updated,
    (SUM(CASE WHEN prompt_updated THEN 1 ELSE 0 END)::float / COUNT(*) * 100) as update_rate_pct
FROM learning_cycles
WHERE status = 'completed';

-- Pattern discovery rate
SELECT
    cycle_number,
    new_patterns_discovered,
    conversations_analyzed,
    (new_patterns_discovered::float / conversations_analyzed * 100) as discovery_rate_pct
FROM learning_cycles
WHERE status = 'completed'
ORDER BY cycle_number DESC
LIMIT 10;
```

## Integration with Dashboard

The learning cycle can be triggered from the admin dashboard:

```typescript
// In dashboard
const triggerLearningCycle = async () => {
  const response = await fetch('/admin/learning/trigger-cycle', {
    method: 'POST',
  });
  const { cycle_id } = await response.json();

  // Poll for progress
  const ws = new WebSocket(`ws://api/ws/progress/${cycle_id}`);
  ws.onmessage = (event) => {
    const progress = JSON.parse(event.data);
    updateProgressBar(progress.progress);
  };
};
```

## Future Enhancements

### Planned Features

1. **A/B Testing**
   - Deploy multiple prompt variants simultaneously
   - Track performance of each variant
   - Auto-select best performing prompt

2. **Pattern Variants**
   - Generate 2-3 prompt variants with different pattern combinations
   - Test which pattern sets work best

3. **Incremental Learning**
   - Process new conversations daily instead of weekly
   - Smaller, more frequent updates

4. **Email Notifications**
   - Rich HTML email summaries
   - Attachment with detailed metrics
   - Weekly digest for stakeholders

5. **Slack/Discord Integration**
   - Post summary to team channel
   - Alert on failures
   - Daily pattern discovery notifications

6. **Performance Prediction**
   - Predict conversation quality before it happens
   - Recommend interventions

## Security Considerations

- Conversation data is anonymized before export
- No CVV, PIN, or OTP data included
- API keys stored in environment variables only
- Checkpoint files cleared after completion
- Database transactions ensure atomicity

## License

Proprietary - CarbonCraft Internal Use Only
