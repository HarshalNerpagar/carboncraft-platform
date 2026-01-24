# Teacher AI Service - Quick Start Guide

**Zero-cost conversation analysis using Claude Code CLI**

## Installation Check

```bash
# Verify Claude CLI is available
which claude
# Should output: /usr/bin/claude

# Test Claude CLI
claude --version
```

## Basic Usage

### 1. Import and Setup

```python
from app.services.teacher_ai_service import (
    TeacherAIService,
    analyze_conversation_cli,
    extract_patterns_cli,
    optimize_prompt_cli,
)
from app.core.database import async_session_maker
```

### 2. Analyze a Conversation

```python
# Using convenience function
async with async_session_maker() as db:
    analysis = await analyze_conversation_cli(
        db,
        conversation_id=uuid.UUID("your-conversation-id")
    )
    print(f"Quality: {analysis.handling_quality:.2f}")
    print(f"Patterns: {len(analysis.winning_patterns)}")
```

### 3. Extract Patterns

```python
# Extract patterns from all analyzed conversations
async with async_session_maker() as db:
    count = await extract_patterns_cli(db, min_confidence=0.6)
    print(f"Created {count} new patterns")
```

### 4. Optimize Prompt

```python
# Generate optimized Student AI prompt
async with async_session_maker() as db:
    performance = {
        "conversations_handled": 150,
        "conversion_rate": 25.5,
        "avg_satisfaction": 4.2
    }

    new_prompt = await optimize_prompt_cli(db, performance)
    if new_prompt:
        print(f"New version: {new_prompt.version}")
```

## CLI Test Script

```bash
# Test CLI availability
docker exec -it carboncraft_backend \
    python scripts/test_teacher_ai_cli.py test-cli

# Analyze a conversation
docker exec -it carboncraft_backend \
    python scripts/test_teacher_ai_cli.py analyze <conversation-id>

# Extract patterns (min confidence 0.7)
docker exec -it carboncraft_backend \
    python scripts/test_teacher_ai_cli.py extract-patterns 0.7

# Optimize prompt
docker exec -it carboncraft_backend \
    python scripts/test_teacher_ai_cli.py optimize-prompt

# Run full pipeline
docker exec -it carboncraft_backend \
    python scripts/test_teacher_ai_cli.py full-pipeline <conversation-id>
```

## Full Example Workflow

```python
import asyncio
from app.services.teacher_ai_service import TeacherAIService
from app.core.database import async_session_maker

async def daily_learning_cycle():
    """Run daily learning cycle"""
    async with async_session_maker() as db:
        service = TeacherAIService(db)

        # Step 1: Analyze new conversations
        print("Analyzing new conversations...")
        analyses = await service.analyze_batch(batch_size=20)
        print(f"Analyzed {len(analyses)} conversations")

        # Step 2: Extract patterns
        print("Extracting patterns...")
        pattern_count = await service.extract_patterns(min_confidence=0.7)
        print(f"Created {pattern_count} new patterns")

        # Step 3: Optimize prompt if needed
        print("Checking if prompt optimization needed...")
        new_prompt = await service.optimize_student_prompt()

        if new_prompt:
            print(f"✓ New prompt version: {new_prompt.version}")
            print(f"  Changes: {new_prompt.change_summary}")
        else:
            print("✓ Current prompt is optimal")

if __name__ == "__main__":
    asyncio.run(daily_learning_cycle())
```

## Error Handling

```python
from app.services.teacher_ai_service import ClaudeCLIError

try:
    analysis = await service.analyze_conversation(conv_id)
except ClaudeCLIError as e:
    print(f"CLI Error: {e.message}")
    print(f"Command: {e.command}")
    print(f"Return code: {e.returncode}")
    print(f"Error output: {e.stderr}")
except ValueError as e:
    print(f"Conversation not found: {e}")
except Exception as e:
    print(f"Unexpected error: {e}")
```

## Common Patterns

### Batch Processing with Progress

```python
conversation_ids = [...]  # List of UUIDs

for i, conv_id in enumerate(conversation_ids, 1):
    print(f"Processing {i}/{len(conversation_ids)}...")
    try:
        analysis = await service.analyze_conversation(conv_id)
        print(f"  ✓ Quality: {analysis.handling_quality:.2f}")
    except Exception as e:
        print(f"  ✗ Failed: {e}")
```

### Filtering Analyzed Conversations

```python
from sqlalchemy import select
from app.models.training import TrainingConversation, AnalysisStatus

# Get only converted conversations with high quality
query = select(TrainingConversation).join(
    ConversationAnalysis
).where(
    TrainingConversation.outcome == ConversationOutcome.CONVERTED
).where(
    ConversationAnalysis.handling_quality > 0.7
)

result = await db.execute(query)
high_quality_convs = result.scalars().all()
```

### Getting Active Prompt

```python
from sqlalchemy import select
from app.models.training import PromptVersion

query = select(PromptVersion).where(
    PromptVersion.is_active == True
).order_by(
    PromptVersion.created_at.desc()
).limit(1)

result = await db.execute(query)
active_prompt = result.scalar_one_or_none()

if active_prompt:
    print(f"Current version: {active_prompt.version}")
    print(f"Activated: {active_prompt.activated_at}")
```

## Integration with Scheduled Jobs

```python
from apscheduler.schedulers.asyncio import AsyncIOScheduler

scheduler = AsyncIOScheduler()

# Daily learning at 2 AM
scheduler.add_job(
    daily_learning_cycle,
    'cron',
    hour=2,
    minute=0
)

scheduler.start()
```

## Performance Tips

### 1. Use Appropriate Timeouts

```python
# For complex conversations
response = await claude.analyze(prompt, timeout=600)  # 10 min
```

### 2. Process in Chunks

```python
chunk_size = 10
for i in range(0, len(conversation_ids), chunk_size):
    chunk = conversation_ids[i:i + chunk_size]
    await service.analyze_batch(conversation_ids=chunk)
```

### 3. Skip Already Analyzed

```python
from app.models.training import AnalysisStatus

# Only get pending conversations
query = select(TrainingConversation).where(
    TrainingConversation.analysis_status == AnalysisStatus.PENDING
)
```

## Troubleshooting

### Issue: Claude CLI not found

**Solution:**
```bash
# Check installation
which claude

# Verify in Docker container
docker exec -it carboncraft_backend which claude
```

### Issue: Timeout errors

**Solution:** Increase timeout
```python
service = TeacherAIService(db)
# Override default timeout in ClaudeCLI
service.claude.analyze(prompt, timeout=900)  # 15 min
```

### Issue: Empty responses

**Check:**
1. Claude CLI authentication
2. Prompt format (must be valid)
3. stderr output in exception

### Issue: JSON parsing errors

**Solution:** The service handles markdown blocks automatically.
If still failing, check Claude's raw response in logs:
```python
logger.debug(f"Raw response: {response}")
```

## Next Steps

1. Read full documentation: `docs/TEACHER_AI_CLI_SERVICE.md`
2. Review database models: `app/models/training.py`
3. Check existing teacher service: `app/services/teacher_service.py`
4. Set up scheduled jobs for continuous learning

## Key Benefits

✅ **$0 API cost** - Uses Claude Code CLI
✅ **Async/await** - Non-blocking operations
✅ **Type-safe** - Full type hints throughout
✅ **Error handling** - Comprehensive exception handling
✅ **Logging** - Detailed logging at all levels
✅ **Clean API** - Simple convenience functions

## Support

For issues or questions:
1. Check logs: `docker logs carboncraft_backend`
2. Review documentation: `docs/TEACHER_AI_CLI_SERVICE.md`
3. Test CLI directly: `scripts/test_teacher_ai_cli.py test-cli`
