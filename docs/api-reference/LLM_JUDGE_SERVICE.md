# LLM Judge Service - Conversation Quality Scoring

## Overview

The LLM Judge Service uses Claude CLI to score conversation quality on 4 key dimensions with detailed rationales. This provides zero-cost conversation quality assessment using your existing Claude Code CLI installation.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   LLM Judge Service                         │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  1. Load Conversation + Messages                           │
│  2. Format into readable text                              │
│  3. Call Claude CLI with scoring rubric                    │
│  4. Parse JSON response                                    │
│  5. Store in RubricScore model                             │
│                                                             │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    ┌──────────────────┐
                    │   Claude CLI     │
                    │  (subprocess)    │
                    │   $0 cost        │
                    └──────────────────┘
                              │
                              ▼
                    ┌──────────────────┐
                    │  RubricScore DB  │
                    │   PostgreSQL     │
                    └──────────────────┘
```

## Scoring Dimensions

Each conversation is scored on **4 dimensions** (1-10 scale):

### 1. Helpfulness (1-10)
- Did the AI provide useful, actionable information?
- Were responses clear and easy to understand?
- Did it address the customer's actual questions?
- Was the tone friendly and supportive?

**Scoring Guide:**
- **1-3:** Unhelpful, vague, or confusing responses
- **4-6:** Somewhat helpful but missing key details
- **7-8:** Helpful with good information
- **9-10:** Exceptionally helpful, clear, and thorough

### 2. Product Knowledge (1-10)
- Accurate pricing information (₹2,999-₹7,999)?
- Correct process explanation (advance, photo, confirmation)?
- Accurate delivery information (free Delhivery, 5-7 days)?
- Correct safety information (never ask CVV/PIN)?

**Scoring Guide:**
- **1-3:** Major inaccuracies or missing critical info
- **4-6:** Some correct info but gaps or minor errors
- **7-8:** Accurate with good product knowledge
- **9-10:** Perfect accuracy with deep expertise

### 3. Objection Handling (1-10)
- Were customer concerns acknowledged and addressed?
- Did responses build trust and overcome doubts?
- Were objections handled professionally without being pushy?
- Did the AI provide evidence/social proof when needed?

**Scoring Guide:**
- **1-3:** Ignored objections or gave weak responses
- **4-6:** Acknowledged but didn't effectively address
- **7-8:** Well-handled with good reasoning
- **9-10:** Masterfully addressed with empathy and proof

### 4. Closing Effectiveness (1-10)
- Did the AI guide customer toward next steps?
- Were clear calls-to-action provided?
- Did it create urgency without being aggressive?
- Did it move the conversation toward conversion?

**Scoring Guide:**
- **1-3:** No clear direction or next steps
- **4-6:** Some guidance but weak closing
- **7-8:** Good direction with clear next steps
- **9-10:** Strong closing with effective CTAs

## Overall Score

The overall score is calculated as the **average of all 4 dimensions**:

```python
overall_score = (
    helpfulness_score +
    product_knowledge_score +
    objection_handling_score +
    closing_effectiveness_score
) / 4.0
```

## Usage

### Python Service

```python
from app.services.llm_judge_service import llm_judge_service

# Score a single conversation
score = await llm_judge_service.score_conversation(
    db=db,
    conversation_id=conversation_id,
    force_rescore=False  # Skip if already scored
)

print(f"Overall Score: {score.overall_score:.1f}/10")
print(f"Helpfulness: {score.helpfulness_score}/10")
print(f"Product Knowledge: {score.product_knowledge_score}/10")
print(f"Objection Handling: {score.objection_handling_score}/10")
print(f"Closing Effectiveness: {score.closing_effectiveness_score}/10")
print(f"\nRationale:\n{score.rationale}")

# Batch scoring with concurrency control
scores = await llm_judge_service.score_conversations_batch(
    db=db,
    conversation_ids=[id1, id2, id3],
    force_rescore=False,
    max_concurrent=3  # Score 3 at a time
)

# Get existing score
score = await llm_judge_service.get_conversation_score(
    db=db,
    conversation_id=conversation_id
)

# Get average scores for date range
averages = await llm_judge_service.get_average_scores_by_date_range(
    db=db,
    start_date=datetime(2025, 1, 1),
    end_date=datetime(2025, 1, 31)
)
```

### API Endpoints

All endpoints require authentication (`Authorization: Bearer <token>`).

#### 1. Score a Single Conversation

```bash
POST /admin/llm-judge/score/{conversation_id}

Request Body:
{
  "force_rescore": false
}

Response:
{
  "id": "uuid",
  "conversation_id": "uuid",
  "helpfulness_score": 8,
  "product_knowledge_score": 9,
  "objection_handling_score": 7,
  "closing_effectiveness_score": 8,
  "overall_score": 8.0,
  "rationale": "=== HELPFULNESS ===\nScore: 8/10\n...",
  "judge_model": "claude-cli",
  "scored_at": "2026-01-20T10:00:00Z"
}
```

#### 2. Batch Score Conversations

```bash
POST /admin/llm-judge/score-batch

Request Body:
{
  "conversation_ids": ["uuid1", "uuid2", "uuid3"],
  "force_rescore": false,
  "max_concurrent": 3
}

Response:
{
  "total_requested": 3,
  "total_scored": 3,
  "scores": [...]
}
```

#### 3. Get Existing Score

```bash
GET /admin/llm-judge/score/{conversation_id}

Response:
{
  "id": "uuid",
  "conversation_id": "uuid",
  "overall_score": 8.0,
  ...
}
```

#### 4. Get Average Scores

```bash
GET /admin/llm-judge/averages?start_date=2026-01-01&end_date=2026-01-31

Response:
{
  "start_date": "2026-01-01T00:00:00Z",
  "end_date": "2026-01-31T23:59:59Z",
  "total_scored": 150,
  "avg_helpfulness": 7.5,
  "avg_product_knowledge": 8.2,
  "avg_objection_handling": 6.8,
  "avg_closing": 7.1,
  "avg_overall": 7.4
}
```

#### 5. Get Quality Leaderboard

```bash
GET /admin/llm-judge/leaderboard?limit=10&days=7

Response:
{
  "top_conversations": [
    {
      "conversation_id": "uuid",
      "customer_phone": "8149804558",
      "overall_score": 9.5,
      "helpfulness_score": 10,
      "product_knowledge_score": 9,
      "objection_handling_score": 9,
      "closing_effectiveness_score": 10,
      "scored_at": "2026-01-20T10:00:00Z"
    }
  ],
  "bottom_conversations": [...]
}
```

### CLI Testing

```bash
# Test the service
docker exec -it carboncraft_backend python scripts/test_llm_judge.py

# Score all conversations from last 7 days
docker exec -it carboncraft_backend python -c "
from app.services.llm_judge_service import llm_judge_service
from app.core.database import async_session_maker
import asyncio

async def main():
    async with async_session_maker() as db:
        # Get recent conversations
        from app.models import Conversation
        from sqlalchemy import select
        result = await db.execute(
            select(Conversation)
            .order_by(Conversation.started_at.desc())
            .limit(10)
        )
        conversations = result.scalars().all()

        # Score them
        scores = await llm_judge_service.score_conversations_batch(
            db=db,
            conversation_ids=[c.id for c in conversations],
            max_concurrent=2
        )

        print(f'Scored {len(scores)} conversations')

asyncio.run(main())
"
```

## Database Schema

```sql
-- RubricScore table (already created via migration)
CREATE TABLE rubric_scores (
    id UUID PRIMARY KEY,
    conversation_id UUID REFERENCES conversations(id) ON DELETE CASCADE,

    -- Dimension scores (1-10)
    helpfulness_score INTEGER NOT NULL,
    product_knowledge_score INTEGER NOT NULL,
    objection_handling_score INTEGER NOT NULL,
    closing_effectiveness_score INTEGER NOT NULL,

    -- Rationale (detailed explanation)
    rationale TEXT NOT NULL,

    -- Metadata
    judge_model VARCHAR(100) NOT NULL,
    scored_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Indexes for fast queries
CREATE INDEX idx_rubric_scores_conversation ON rubric_scores(conversation_id);
CREATE INDEX idx_rubric_scores_scored_at ON rubric_scores(scored_at);
```

## Cost Analysis

| Component | Cost |
|-----------|------|
| Claude CLI | **$0** (uses local Claude Code installation) |
| Database Storage | ~500 bytes per score |
| Processing Time | ~5-10 seconds per conversation |

**Monthly Cost for 1000 scores:** $0

Compare to Claude API:
- Claude Opus 4.5 API: ~$0.15 per conversation
- Monthly for 1000: ~$150
- **Savings: $150/month** 🎉

## Performance

### Benchmarks

- Single conversation scoring: **5-10 seconds**
- Batch scoring (3 concurrent): **~6 seconds per conversation**
- Database write: **<100ms**

### Optimization Tips

1. **Batch Processing:** Score multiple conversations together
   ```python
   # Better
   scores = await llm_judge_service.score_conversations_batch(
       db=db,
       conversation_ids=ids,
       max_concurrent=5
   )

   # Slower
   for conv_id in ids:
       score = await llm_judge_service.score_conversation(db=db, conversation_id=conv_id)
   ```

2. **Avoid Re-scoring:** Set `force_rescore=False` to skip already-scored conversations

3. **Limit Concurrency:** Use `max_concurrent=3-5` to avoid overwhelming Claude CLI

## Use Cases

### 1. Quality Monitoring
Score recent conversations to track AI performance over time:

```python
# Daily cron job
async def daily_quality_check():
    # Get yesterday's closed conversations
    yesterday = datetime.utcnow() - timedelta(days=1)
    conversations = await get_closed_conversations_after(yesterday)

    # Score them
    scores = await llm_judge_service.score_conversations_batch(
        db=db,
        conversation_ids=[c.id for c in conversations]
    )

    # Calculate averages
    avg = sum(s.overall_score for s in scores) / len(scores)

    if avg < 7.0:
        alert_team(f"Quality dropped to {avg:.1f}/10")
```

### 2. Training Data Selection
Identify best and worst conversations for AI training:

```python
# Find top 10 conversations
top_scores = await db.execute(
    select(RubricScore)
    .order_by(RubricScore.overall_score.desc())
    .limit(10)
)

# Use for prompt optimization
best_conversations = [s.conversation for s in top_scores]
```

### 3. Agent Performance Review
Compare AI vs human agent quality:

```python
# Get AI-handled conversations
ai_scores = await get_scores_for_ai_conversations()
avg_ai = sum(s.overall_score for s in ai_scores) / len(ai_scores)

# Get human-handled conversations
human_scores = await get_scores_for_human_conversations()
avg_human = sum(s.overall_score for s in human_scores) / len(human_scores)

print(f"AI: {avg_ai:.1f}/10, Human: {avg_human:.1f}/10")
```

### 4. Prompt A/B Testing
Measure impact of prompt changes:

```python
# Before prompt change
before_scores = await get_scores_for_date_range(start, prompt_change_date)
avg_before = calculate_average(before_scores)

# After prompt change
after_scores = await get_scores_for_date_range(prompt_change_date, end)
avg_after = calculate_average(after_scores)

improvement = avg_after - avg_before
print(f"Improvement: {improvement:+.1f} points")
```

## Troubleshooting

### Issue: Claude CLI not found

```bash
# Check if Claude CLI is installed
which claude

# If not found, install it
# (Follow Claude Code installation instructions)
```

### Issue: Scoring timeout

```bash
# Increase timeout in llm_judge_service.py
# Change timeout=60 to timeout=120
```

### Issue: JSON parsing errors

Check the raw output:
```python
# Enable debug logging
import logging
logging.getLogger("app.services.llm_judge_service").setLevel(logging.DEBUG)
```

### Issue: Conversations with no messages

The service automatically skips conversations with <50 characters of content.

## Future Enhancements

1. **Multi-language Support:** Detect language and adjust rubric
2. **Custom Rubrics:** Allow per-product or per-use-case rubrics
3. **Real-time Scoring:** Score conversations immediately after close
4. **Dashboard Integration:** Visual charts of quality trends
5. **Automated Alerts:** Notify on quality drops below threshold
6. **Confidence Scores:** Add confidence level to each dimension score

## Related Documentation

- [Teacher-Student AI System](./TEACHER_STUDENT_SYSTEM.md)
- [Conversation Analysis](./CONVERSATION_ANALYSIS.md)
- [Training System](./TRAINING_SYSTEM.md)

## Support

For issues or questions:
- Check logs: `docker logs carboncraft_backend | grep llm_judge`
- Review test script: `scripts/test_llm_judge.py`
- Check API docs: `http://localhost:8000/docs#/llm-judge`
