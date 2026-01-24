# Teacher AI Test Suite

Comprehensive test coverage for the CarbonCraft Teacher-Student AI learning system.

## Overview

This test suite validates the entire Teacher AI workflow:
- Pattern extraction from conversation analyses
- Pattern consolidation and deduplication
- Prompt generation and optimization
- Learning cycle execution
- Think Mode analysis
- Cost tracking

## Test Statistics

- **Total Tests**: 19 test functions
- **Test Classes**: 6 test classes
- **Lines of Code**: 1,042 lines
- **Coverage Areas**: Pattern extraction, prompt optimization, Think Mode, learning cycles, cost tracking

## Test Structure

### 1. Pattern Extraction Tests (3 tests)
Tests the core pattern extraction and consolidation logic:
- `test_extract_winning_patterns` - Extract patterns from analysis data
- `test_pattern_deduplication` - Ensure duplicate patterns are merged
- `test_pattern_confidence_filtering` - Filter low-confidence patterns

### 2. Prompt Generation Tests (4 tests)
Tests prompt versioning and optimization:
- `test_create_first_prompt_version` - Initial prompt creation
- `test_prompt_version_increment_patch` - Semantic versioning
- `test_prompt_no_update_needed` - Teacher AI decides no update
- `test_force_update_overrides_decision` - Force update parameter

### 3. Think Mode Tests (2 tests)
Tests Sarvam-M Think Mode specific functionality:
- `test_reasoning_effort_determination` - Assigns reasoning effort levels
- `test_think_mode_pattern_extraction` - Extract thinking patterns

### 4. Learning Cycle Tests (2 tests)
Tests complete learning cycle execution:
- `test_learning_cycle_with_no_conversations` - Empty batch handling
- `test_drift_detection_high_severity` - Detect performance drift

### 5. Cost Tracking Tests (1 test)
Tests Claude API cost optimization:
- `test_cost_summary_tracking` - Track token usage and costs

### 6. Helper Method Tests (5 tests)
Tests utility functions:
- `test_version_increment_major/minor/patch` - Semantic versioning
- `test_objection_success_rate_calculation` - Rate calculations
- `test_parse_json_response_with_markdown` - JSON parsing

### 7. Integration Tests (2 tests)
Tests complete end-to-end workflows:
- `test_full_pattern_extraction_workflow` - Analysis → Patterns → Storage
- `test_prompt_optimization_with_patterns` - Patterns → Prompt update

## Fixtures

### Database Fixtures
- `test_db_engine` - In-memory SQLite for fast tests
- `db_session` - Fresh database session per test

### Sample Data Fixtures
- `sample_whatsapp_conversation` - Real WhatsApp export format
- `sample_analysis_response` - Teacher AI analysis JSON
- `sample_patterns` - Extracted pattern data
- `sample_consolidation_response` - Pattern consolidation result
- `sample_prompt_optimization_response` - Prompt update result

### Mock Fixtures
- `mock_anthropic_client` - Mocked Claude API client
- `mock_whatsapp_parser` - Mocked WhatsApp parser

## Running Tests

### Run All Tests
```bash
# Inside Docker container
docker exec -it carboncraft_backend pytest tests/test_teacher_ai.py -v

# On host (requires test dependencies)
cd /opt/carboncraft/backend
pytest tests/test_teacher_ai.py -v
```

### Run Specific Test Class
```bash
docker exec -it carboncraft_backend pytest tests/test_teacher_ai.py::TestPatternExtraction -v
```

### Run Single Test
```bash
docker exec -it carboncraft_backend pytest tests/test_teacher_ai.py::TestPatternExtraction::test_extract_winning_patterns -v
```

### Run with Coverage
```bash
docker exec -it carboncraft_backend pytest tests/test_teacher_ai.py --cov=app.services.teacher_service --cov-report=html
```

### Run with Output
```bash
docker exec -it carboncraft_backend pytest tests/test_teacher_ai.py -v -s
```

## Test Dependencies

Required packages (already in requirements.txt):
- `pytest` - Test framework
- `pytest-asyncio` - Async test support
- `pytest-cov` - Coverage reporting
- `sqlalchemy[asyncio]` - Async database
- `aiosqlite` - SQLite async driver

## Mocking Strategy

Tests use extensive mocking to avoid:
- Real API calls to Claude (expensive)
- Real database operations (slow)
- External dependencies

Key mocked components:
- `AnthropicClient` - All Claude API calls
- `WhatsAppParser` - WhatsApp message parsing
- `ProgressEmitter` - Real-time progress updates

## Test Data

### Sample Conversation
Tests use a realistic WhatsApp conversation in Hindi/Hinglish:
- Customer inquiry about metal card
- Price objection handling
- Successful conversion
- Payment process

### Sample Analysis
Teacher AI analysis includes:
- Customer profile (intent, budget, language)
- Journey stages and touchpoints
- Objection analysis with effectiveness scores
- Winning/losing patterns
- Training recommendations
- Outcome analysis

## CI/CD Integration

### GitHub Actions
```yaml
- name: Run Teacher AI Tests
  run: |
    docker exec carboncraft_backend pytest tests/test_teacher_ai.py -v --junitxml=test-results.xml
```

### Pre-commit Hook
```bash
#!/bin/bash
docker exec carboncraft_backend pytest tests/test_teacher_ai.py -q
if [ $? -ne 0 ]; then
  echo "Teacher AI tests failed! Fix before committing."
  exit 1
fi
```

## Test Coverage Goals

Current coverage areas:
- ✅ Pattern extraction and consolidation
- ✅ Prompt versioning and optimization
- ✅ Think Mode analysis
- ✅ Learning cycle execution
- ✅ Cost tracking
- ✅ Helper utilities
- ✅ Integration workflows

Future coverage (TODO):
- ⬜ Batch API processing
- ⬜ Prompt caching optimization
- ⬜ Error recovery and retries
- ⬜ Performance benchmarks

## Debugging Tests

### Enable Debug Logging
```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

### Print Mock Call Arguments
```python
print(mock_client.chat_with_structured_output.call_args_list)
```

### Inspect Database State
```python
async with db_session as session:
    result = await session.execute(select(ExtractedPattern))
    patterns = result.scalars().all()
    print(f"Patterns in DB: {len(patterns)}")
```

## Common Issues

### Issue: "No module named 'app'"
**Solution**: Run tests inside Docker container or set PYTHONPATH:
```bash
export PYTHONPATH=/opt/carboncraft/backend:$PYTHONPATH
```

### Issue: "Database connection error"
**Solution**: Tests use in-memory SQLite, no external DB needed.

### Issue: "AsyncMock not found"
**Solution**: Update Python to 3.11+ or use `unittest.mock.AsyncMock`

### Issue: "Fixture not found"
**Solution**: Ensure pytest-asyncio is installed and fixtures are in conftest.py or test file

## Best Practices

### Writing New Tests
1. Use descriptive test names: `test_<what>_<when>_<expected>`
2. One assertion per test (when possible)
3. Mock external dependencies
4. Use fixtures for reusable data
5. Clean up database after each test

### Async Tests
```python
@pytest.mark.asyncio
async def test_my_async_function(db_session: AsyncSession):
    result = await my_async_function(db_session)
    assert result is not None
```

### Mocking Claude API
```python
with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
    mock_client = MagicMock()
    mock_client.chat_with_structured_output = AsyncMock(return_value={
        "parsed_content": {"test": "data"}
    })
    mock_client_class.return_value = mock_client

    service = TeacherService(db_session)
    result = await service.analyze_conversations_batch(batch_id)
```

## Performance

Test execution times (approximate):
- Single test: ~0.1-0.5 seconds
- Test class: ~1-3 seconds
- Full suite: ~10-15 seconds

All tests use in-memory SQLite for speed.

## Contributing

When adding new Teacher AI features:
1. Write tests FIRST (TDD approach)
2. Ensure >80% code coverage
3. Include integration tests for workflows
4. Update this README with new test info

## Resources

- Teacher AI Service: `app/services/teacher_service.py`
- Training Models: `app/models/training.py`
- Anthropic Client: `app/integrations/anthropic_client.py`
- Main Test File: `tests/test_teacher_ai.py`

---

**Last Updated**: January 2026
**Test Suite Version**: 1.0
**Maintained By**: CarbonCraft AI Team
