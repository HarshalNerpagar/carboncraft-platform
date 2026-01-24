# LLM Judge Service - Quick Reference

## What is this?

Zero-cost conversation quality scoring using Claude CLI. Scores conversations on 4 dimensions (1-10 scale) with detailed rationales.

## Quick Start

### 1. Score a Single Conversation (Python)

```python
from app.services.llm_judge_service import llm_judge_service

score = await llm_judge_service.score_conversation(
    db=db,
    conversation_id=conversation_id
)

print(f"Overall: {score.overall_score:.1f}/10")
print(f"Helpfulness: {score.helpfulness_score}/10")
print(f"Product Knowledge: {score.product_knowledge_score}/10")
print(f"Objection Handling: {score.objection_handling_score}/10")
print(f"Closing: {score.closing_effectiveness_score}/10")
```

### 2. Score Multiple Conversations (Batch)

```python
scores = await llm_judge_service.score_conversations_batch(
    db=db,
    conversation_ids=[id1, id2, id3],
    max_concurrent=3  # Process 3 at a time
)
```

### 3. Get Average Scores

```python
from datetime import datetime, timedelta

end = datetime.utcnow()
start = end - timedelta(days=7)

averages = await llm_judge_service.get_average_scores_by_date_range(
    db=db,
    start_date=start,
    end_date=end
)

print(f"Average Overall: {averages['avg_overall']:.1f}/10")
print(f"Total Scored: {averages['total_scored']}")
```

## API Endpoints

Base URL: `/admin/llm-judge`

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/score/{conversation_id}` | Score a single conversation |
| POST | `/score-batch` | Score multiple conversations |
| GET | `/score/{conversation_id}` | Get existing score |
| GET | `/averages?start_date=X&end_date=Y` | Get average scores |
| GET | `/leaderboard?limit=10&days=7` | Get top/bottom scores |

### Example: Score via API

```bash
curl -X POST "http://localhost:8000/admin/llm-judge/score/{conversation_id}" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"force_rescore": false}'
```

## Scoring Dimensions

1. **Helpfulness (1-10):** Useful, clear, actionable information
2. **Product Knowledge (1-10):** Accurate pricing, process, delivery info
3. **Objection Handling (1-10):** Effectively addressed customer concerns
4. **Closing Effectiveness (1-10):** Clear CTAs, moved toward conversion

**Overall Score:** Average of all 4 dimensions

## Testing

```bash
# Run test suite
docker exec -it carboncraft_backend python scripts/test_llm_judge.py

# Test output example:
# ✅ Scoring successful!
# Scores:
#   Helpfulness:          8/10
#   Product Knowledge:    9/10
#   Objection Handling:   7/10
#   Closing Effectiveness: 8/10
#   Overall:              8.0/10
```

## Files Overview

| File | Purpose |
|------|---------|
| `app/models/rubric_score.py` | Database model (already exists) |
| `app/services/llm_judge_service.py` | Core service implementation |
| `app/api/admin/llm_judge.py` | API endpoints |
| `scripts/test_llm_judge.py` | Test script |
| `docs/LLM_JUDGE_SERVICE.md` | Full documentation |

## Cost

**$0 per conversation** (uses Claude CLI, not API)

Compare to Claude API: ~$150/month for 1000 scores

## Performance

- **Single conversation:** ~5-10 seconds
- **Batch (3 concurrent):** ~6 seconds each
- **Database write:** <100ms

## Common Use Cases

### Daily Quality Check
```python
# Cron job: Score yesterday's conversations
yesterday = datetime.utcnow() - timedelta(days=1)
conversations = await get_closed_conversations_after(yesterday)
scores = await llm_judge_service.score_conversations_batch(db, [c.id for c in conversations])
avg = sum(s.overall_score for s in scores) / len(scores)
if avg < 7.0:
    alert_team(f"Quality dropped to {avg:.1f}/10")
```

### Identify Best Conversations for Training
```python
# Get top 10 best conversations
top_scores = await db.execute(
    select(RubricScore)
    .order_by(RubricScore.overall_score.desc())
    .limit(10)
)
best_conversations = [s.conversation for s in top_scores]
```

### Measure Prompt Changes
```python
# Before vs after comparison
before_avg = await get_average_before_prompt_change()
after_avg = await get_average_after_prompt_change()
improvement = after_avg - before_avg
print(f"Improvement: {improvement:+.1f} points")
```

## Troubleshooting

### Claude CLI not found
```bash
which claude  # Should return /usr/bin/claude or similar
```

### Timeout errors
Increase timeout in `llm_judge_service.py` line 373:
```python
timeout=120  # Change from 60 to 120
```

### Debug logging
```python
import logging
logging.getLogger("app.services.llm_judge_service").setLevel(logging.DEBUG)
```

## Database

The `rubric_scores` table is already created via migration `04d4024bd777`.

Schema:
- `conversation_id` → Foreign key to conversations
- `helpfulness_score` → Integer 1-10
- `product_knowledge_score` → Integer 1-10
- `objection_handling_score` → Integer 1-10
- `closing_effectiveness_score` → Integer 1-10
- `rationale` → Text (detailed explanation)
- `judge_model` → String (e.g., "claude-cli")
- `scored_at` → Timestamp

## API Documentation

Full API docs available at: `http://localhost:8000/docs#/llm-judge`

## Support

- Full docs: `backend/docs/LLM_JUDGE_SERVICE.md`
- Test script: `backend/scripts/test_llm_judge.py`
- Logs: `docker logs carboncraft_backend | grep llm_judge`
