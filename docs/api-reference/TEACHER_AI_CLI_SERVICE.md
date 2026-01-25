# Teacher AI Service - Claude CLI Implementation

**$0 Cost Architecture for Conversation Analysis and Prompt Optimization**

## Overview

The Teacher AI Service uses the Claude Code CLI to analyze conversation transcripts and extract patterns for prompt optimization **without incurring any API costs**. This is a production-grade implementation that follows CarbonCraft's NO PATCH FIX philosophy with comprehensive error handling and logging.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Teacher AI Service                       │
│                  (teacher_ai_service.py)                    │
└─────────────────────────────────────────────────────────────┘
                            │
                            │ subprocess calls
                            ▼
                   ┌─────────────────┐
                   │  Claude CLI     │
                   │  (/usr/bin/claude)
                   └─────────────────┘
                            │
                            │ analysis
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                    PostgreSQL Database                       │
│  - TrainingConversation                                     │
│  - ConversationAnalysis                                     │
│  - ExtractedPattern                                         │
│  - PromptVersion                                            │
└─────────────────────────────────────────────────────────────┘
```

## Key Features

### 1. Zero API Cost
- Uses Claude Code CLI instead of Anthropic API
- No API keys required (beyond Claude CLI authentication)
- Unlimited analysis at $0 cost

### 2. Comprehensive Error Handling
- Custom `ClaudeCLIError` exception with detailed context
- Automatic CLI availability verification on startup
- Timeout protection for long-running analyses
- Proper cleanup of temporary files

### 3. Async/Await Support
- Fully async implementation using `asyncio.create_subprocess_exec`
- Non-blocking subprocess execution
- Database operations use AsyncSession

### 4. Structured Analysis
- JSON-based prompt engineering for reliable parsing
- Extracts successful and unsuccessful patterns
- Identifies objection handling techniques
- Generates actionable AI training recommendations

## Components

### ClaudeCLI Class

Wrapper for Claude Code CLI interactions.

**Methods:**
- `_verify_cli_available()`: Checks if Claude CLI is available at startup
- `analyze(prompt, context, timeout)`: Executes analysis via CLI
- `parse_json_response(response)`: Parses JSON from Claude's response

**Error Handling:**
- Raises `ClaudeCLIError` with command, stderr, and return code
- Handles timeouts with automatic process cleanup
- Manages temporary files with proper cleanup in finally block

### TeacherAIService Class

Main service for conversation analysis and prompt optimization.

**Core Methods:**

#### `analyze_conversation(conversation_id)`
Analyzes a single conversation and creates ConversationAnalysis record.

**Returns:**
- `ConversationAnalysis` with:
  - Customer intent and profile
  - Winning/losing patterns
  - Objection handling analysis
  - Training recommendations
  - Quality scores

**Example:**
```python
from app.services.teacher_ai_service import TeacherAIService

async with async_session_maker() as db:
    service = TeacherAIService(db)
    analysis = await service.analyze_conversation(conversation_id)
    print(f"Quality: {analysis.handling_quality:.2f}")
```

#### `analyze_batch(conversation_ids, batch_size)`
Analyzes multiple conversations in batch.

**Example:**
```python
analyses = await service.analyze_batch(
    conversation_ids=[id1, id2, id3],
    batch_size=10
)
```

#### `extract_patterns(min_confidence, limit)`
Consolidates patterns from analyzed conversations.

**Returns:** Number of new patterns created

**Example:**
```python
count = await service.extract_patterns(min_confidence=0.7)
print(f"Created {count} new patterns")
```

#### `optimize_student_prompt(force_update, performance_data)`
Generates optimized prompt for Student AI.

**Returns:** `PromptVersion` if updated, `None` if no update needed

**Example:**
```python
perf_data = {
    "conversations_handled": 150,
    "conversion_rate": 25.5,
    "avg_satisfaction": 4.2
}

new_prompt = await service.optimize_student_prompt(
    performance_data=perf_data
)
```

## Database Models

### TrainingConversation
Stores imported WhatsApp conversations for training.

**Key Fields:**
- `raw_content`: Original WhatsApp export
- `outcome`: CONVERTED, LOST, PENDING, SUPPORT
- `order_value`: For converted conversations
- `analysis_status`: PENDING, PROCESSING, COMPLETED, FAILED

### ConversationAnalysis
Stores Teacher AI analysis results.

**Key Fields:**
- `winning_patterns`: JSONB array of successful patterns
- `losing_patterns`: JSONB array of unsuccessful patterns
- `objections`: JSONB array of objection handling analysis
- `training_recommendations`: JSONB array of AI training insights
- `trust_score`, `handling_quality`: Float scores 0.0-1.0

### ExtractedPattern
Consolidated patterns from multiple conversations.

**Key Fields:**
- `pattern_type`: greeting, objection_handling, pricing, closing, etc.
- `trigger_phrases`: Array of customer phrases that trigger this pattern
- `response_template`: Recommended AI response
- `success_rate`: Effectiveness score 0.0-1.0
- `times_observed`: Number of times seen in conversations

### PromptVersion
Version control for Student AI prompts.

**Key Fields:**
- `version`: Semantic version (e.g., "1.2.3")
- `system_prompt`: Complete prompt text
- `change_summary`: What changed
- `generated_by`: "teacher_ai_cli" or "manual"
- `is_active`: Only one prompt should be active

## Usage Examples

### 1. Analyze a Single Conversation

```python
from app.services.teacher_ai_service import analyze_conversation_cli
from app.core.database import async_session_maker

async with async_session_maker() as db:
    analysis = await analyze_conversation_cli(
        db,
        conversation_id=uuid.UUID("...")
    )

    print(f"Trust score: {analysis.trust_score}")
    print(f"Winning patterns: {len(analysis.winning_patterns)}")
```

### 2. Extract Patterns from All Analyzed Conversations

```python
from app.services.teacher_ai_service import extract_patterns_cli

async with async_session_maker() as db:
    count = await extract_patterns_cli(db, min_confidence=0.6)
    print(f"Created {count} new patterns")
```

### 3. Optimize Student AI Prompt

```python
from app.services.teacher_ai_service import optimize_prompt_cli

performance_data = {
    "conversations_handled": 200,
    "conversion_rate": 28.0,
    "avg_satisfaction": 4.3,
    "common_failures": ["Price objections", "Trust concerns"]
}

async with async_session_maker() as db:
    new_prompt = await optimize_prompt_cli(db, performance_data)
    if new_prompt:
        print(f"New version: {new_prompt.version}")
```

### 4. Full Pipeline with Custom Service

```python
from app.services.teacher_ai_service import TeacherAIService

async with async_session_maker() as db:
    service = TeacherAIService(db)

    # Step 1: Analyze conversations
    analyses = await service.analyze_batch(batch_size=20)

    # Step 2: Extract patterns
    pattern_count = await service.extract_patterns(min_confidence=0.7)

    # Step 3: Optimize prompt
    new_prompt = await service.optimize_student_prompt(force_update=True)
```

## CLI Test Script

The test script demonstrates all functionality:

```bash
# Test Claude CLI availability
docker exec -it carboncraft_backend python scripts/test_teacher_ai_cli.py test-cli

# Analyze a conversation
docker exec -it carboncraft_backend python scripts/test_teacher_ai_cli.py analyze <conversation_id>

# Extract patterns
docker exec -it carboncraft_backend python scripts/test_teacher_ai_cli.py extract-patterns

# Optimize prompt
docker exec -it carboncraft_backend python scripts/test_teacher_ai_cli.py optimize-prompt

# Run full pipeline
docker exec -it carboncraft_backend python scripts/test_teacher_ai_cli.py full-pipeline <conversation_id>
```

## Prompt Engineering

### Conversation Analysis Prompt

The analysis prompt extracts:

1. **Successful Patterns**
   - Pattern type (greeting, objection_handling, pricing, closing, trust_building)
   - Trigger phrase (what customer said)
   - Effective response
   - Why it worked
   - Confidence score

2. **Unsuccessful Patterns**
   - What didn't work
   - Why it failed
   - Better approach suggestion

3. **Objection Handling**
   - Objection type (price, trust, delivery, nfc, process)
   - Customer objection quote
   - Response given
   - Success status
   - Effectiveness score
   - Improvement suggestion

4. **Closing Techniques**
   - Technique name
   - When used
   - Success status
   - Customer readiness signals

5. **Customer Profile**
   - Intent, budget sensitivity, urgency
   - Language preference, communication style
   - Trust level score

### Pattern Consolidation Prompt

Consolidates patterns into:

1. **Novel Patterns**: Completely new insights
2. **Reinforced Patterns**: Validates existing patterns
3. **Conflicting Patterns**: Contradicts existing data
4. **Merged Patterns**: Similar patterns to combine

### Prompt Optimization Prompt

Generates optimized Student AI prompt using:

1. Current prompt
2. Performance metrics
3. Top performing patterns
4. Problem patterns
5. Newly discovered patterns

Returns:
- Should update decision
- Change type (major/minor/patch)
- New system prompt
- Expected impact metrics
- Rollback criteria

## Error Handling

### ClaudeCLIError

Custom exception that captures:
- Error message
- Command that failed
- stderr output
- Return code

**Example:**
```python
try:
    result = await service.analyze_conversation(conv_id)
except ClaudeCLIError as e:
    logger.error(f"CLI failed: {e.message}")
    logger.error(f"Command: {e.command}")
    logger.error(f"stderr: {e.stderr}")
```

### Analysis Failure Handling

If analysis fails:
1. Conversation marked as `AnalysisStatus.FAILED`
2. Exception logged with full traceback
3. Database transaction rolled back
4. Original exception re-raised for caller handling

## Performance Considerations

### Timeouts

Default timeouts:
- CLI availability check: 5 seconds
- Conversation analysis: 300 seconds (5 minutes)
- Pattern extraction: 300 seconds
- Prompt optimization: 300 seconds

**Adjust as needed:**
```python
response = await claude.analyze(prompt, timeout=600)  # 10 minutes
```

### Batch Processing

For large batches, process in chunks:

```python
chunk_size = 10
for i in range(0, len(conversations), chunk_size):
    chunk = conversations[i:i + chunk_size]
    await service.analyze_batch(
        conversation_ids=[c.id for c in chunk]
    )
```

### Temporary File Cleanup

Temporary files are automatically cleaned up in `finally` blocks:

```python
try:
    # Create temp file
    with tempfile.NamedTemporaryFile(...) as f:
        temp_file = f.name

    # Use temp file
    result = await process(temp_file)
finally:
    # Cleanup
    Path(temp_file).unlink()
```

## Logging

All operations are logged with appropriate levels:

```python
logger.info(f"Analyzing conversation {conversation_id}")
logger.warning(f"Analysis returned empty patterns")
logger.error(f"Failed to parse JSON: {e}")
```

**Log output includes:**
- Conversation IDs
- Pattern counts
- Scores and metrics
- Error details and tracebacks

## Security Considerations

### No API Key Exposure

The service uses Claude CLI which handles authentication separately. No API keys are stored in code or environment variables for this service.

### Temporary File Security

Temporary files:
- Created in system temp directory
- Deleted after use
- Not world-readable

### Database Security

All database operations use parameterized queries via SQLAlchemy ORM, preventing SQL injection.

## Troubleshooting

### Claude CLI Not Found

**Error:**
```
ClaudeCLIError: Claude CLI executable not found in PATH
```

**Solution:**
```bash
# Check if installed
which claude

# Install if needed
# (Installation method depends on your environment)
```

### Timeout Errors

**Error:**
```
ClaudeCLIError: Claude CLI timed out after 300 seconds
```

**Solution:**
Increase timeout for complex analyses:
```python
response = await claude.analyze(prompt, timeout=600)
```

### JSON Parsing Errors

**Error:**
```
json.JSONDecodeError: Expecting value
```

**Solution:**
The service automatically handles markdown code blocks. If this fails, check Claude's response format in logs.

### Empty Response

**Error:**
```
ClaudeCLIError: Claude CLI returned empty response
```

**Solution:**
- Check Claude CLI authentication
- Verify prompt is well-formed
- Check stderr output in exception

## Integration with Existing System

### With Existing Teacher Service

The new CLI-based service can coexist with the API-based `teacher_service.py`:

```python
# Use CLI version for cost savings
from app.services.teacher_ai_service import TeacherAIService as TeacherCLI

# Use API version for batch processing with caching
from app.services.teacher_service import TeacherService as TeacherAPI
```

### Migration Path

1. **Test Phase**: Use CLI version for new analyses
2. **Comparison Phase**: Run both and compare results
3. **Migration Phase**: Gradually switch to CLI version
4. **Cleanup Phase**: Deprecate API version when confident

## Future Enhancements

### 1. Parallel Processing
Use `asyncio.gather()` for multiple conversations:
```python
analyses = await asyncio.gather(*[
    service.analyze_conversation(cid)
    for cid in conversation_ids
])
```

### 2. Caching
Cache Claude CLI responses to avoid re-analysis:
```python
cache_key = f"analysis:{conversation_id}"
cached = await redis.get(cache_key)
if cached:
    return json.loads(cached)
```

### 3. Progressive Learning
Update patterns incrementally as new conversations arrive:
```python
# Daily job
async def daily_learning():
    yesterday = datetime.utcnow() - timedelta(days=1)
    new_conversations = get_conversations_since(yesterday)
    await service.analyze_batch(new_conversations)
    await service.extract_patterns()
```

### 4. A/B Testing
Test new prompts before full rollout:
```python
# Create new version but don't activate
new_prompt = await service.optimize_student_prompt()
new_prompt.is_active = False  # Keep old prompt active
await db.commit()

# Route 10% of traffic to new prompt for testing
# If metrics improve, activate it
```

## Cost Comparison

### API-Based Approach (Original)
- Haiku summarization: $0.50/M tokens (with batch discount)
- Opus analysis: $7.50/M tokens (with batch discount)
- Estimated cost for 100 conversations: **$15-25**

### CLI-Based Approach (This Implementation)
- Claude CLI: **$0** (uses existing Claude Code subscription)
- Estimated cost for 100 conversations: **$0**

**Savings: 100% for unlimited analyses**

## Conclusion

The Teacher AI Service CLI implementation provides:

✅ **Zero API costs** while maintaining high-quality analysis
✅ **Production-grade error handling** following NO PATCH FIX philosophy
✅ **Async/await architecture** for non-blocking operations
✅ **Comprehensive logging** for debugging and monitoring
✅ **Clean API** with convenience functions
✅ **Database integration** with proper transaction handling
✅ **Type safety** with proper type hints throughout

This implementation enables CarbonCraft to continuously improve their AI system through conversation analysis without incurring API costs, making it sustainable for long-term use.
