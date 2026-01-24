# Prompt Generator - Quick Start Guide

**Generate optimized AI prompts from conversation patterns in 5 minutes.**

---

## Installation

No installation needed - pure Python service using existing dependencies.

```bash
# Verify service is available
cd /opt/carboncraft/backend
python -c "from app.services.prompt_generator_service import PromptGeneratorService; print('✅ Service ready')"
```

---

## Quick Start (3 Steps)

### Step 1: Generate Your First Variant

```python
from app.services.prompt_generator_service import PromptGeneratorService
from app.core.database import get_async_session

async for db in get_async_session():
    generator = PromptGeneratorService(db)

    # Generate 3 balanced variants
    variants = await generator.generate_prompt_variants(
        num_variants=3,
        variant_strategy="balanced"
    )

    print(f"Generated {len(variants)} variants!")
    break
```

### Step 2: Save to Database

```python
async for db in get_async_session():
    generator = PromptGeneratorService(db)

    # Save variants and activate first one
    versions = await generator.generate_and_save_variants(
        num_variants=2,
        strategy="balanced",
        activate_first=True
    )

    print(f"Created versions: {[v.version for v in versions]}")
    break
```

### Step 3: Use in Production

```python
async for db in get_async_session():
    generator = PromptGeneratorService(db)

    # Get active prompt for AI service
    active_prompt = await generator.get_active_prompt()

    # Use in your AI service
    response = await ai_service.chat(
        messages=[{"role": "user", "content": "Hello"}],
        system_prompt=active_prompt
    )
    break
```

---

## CLI Test Script

```bash
# Run all tests
docker exec -it carboncraft_backend python scripts/test_prompt_generator.py --test all

# Interactive menu
docker exec -it carboncraft_backend python scripts/test_prompt_generator.py --interactive

# Specific tests
docker exec -it carboncraft_backend python scripts/test_prompt_generator.py --test variants
docker exec -it carboncraft_backend python scripts/test_prompt_generator.py --test save
docker exec -it carboncraft_backend python scripts/test_prompt_generator.py --test history
```

---

## Common Use Cases

### 1. Generate Think Mode Prompt

```python
async for db in get_async_session():
    generator = PromptGeneratorService(db)

    versions = await generator.generate_and_save_variants(
        num_variants=1,
        strategy="think_mode",
        activate_first=True
    )

    print(f"Think Mode prompt: v{versions[0].version}")
    break
```

### 2. A/B Test Two Variants

```python
async for db in get_async_session():
    generator = PromptGeneratorService(db)

    # Create variant A (aggressive)
    version_a = await generator.generate_and_save_variants(
        num_variants=1,
        strategy="aggressive",
        activate_first=True
    )

    # Track performance for 1 week...

    # Then switch to variant B (conservative)
    version_b = await generator.generate_and_save_variants(
        num_variants=1,
        strategy="conservative",
        activate_first=True  # This deactivates version_a
    )

    # Track performance for 1 week...

    # Compare results
    comparison = await generator.compare_prompts(
        version_a[0].version,
        version_b[0].version
    )
    print(comparison)
    break
```

### 3. View Version Performance

```python
async for db in get_async_session():
    generator = PromptGeneratorService(db)

    history = await generator.get_version_history(limit=10)

    for v in history:
        if v['conversion_rate']:
            print(f"v{v['version']}: {v['conversion_rate']:.1%} conversion")
    break
```

### 4. Create Custom Seasonal Prompt

```python
async for db in get_async_session():
    generator = PromptGeneratorService(db)

    diwali_prompt = """
    You are CarbonCraft's AI - Diwali Special! 🪔
    [custom prompt here]
    """

    version = await generator.create_prompt_version(
        system_prompt=diwali_prompt,
        version_type="minor",
        change_summary="Diwali special with festive greetings",
        activate=True
    )

    print(f"Diwali prompt: v{version.version}")
    break
```

---

## Strategy Selection Guide

| Strategy | Best For | When to Use |
|----------|----------|-------------|
| `balanced` | General use | Default, well-rounded |
| `aggressive` | High-intent leads | Performance campaigns |
| `conservative` | Premium customers | Relationship building |
| `think_mode` | Maximum quality | Sarvam-M optimization |

---

## Quick Reference

### Generate Variants

```python
variants = await generator.generate_prompt_variants(
    num_variants=3,           # How many variants
    variant_strategy="balanced"  # balanced/aggressive/conservative/think_mode
)
```

### Save to Database

```python
versions = await generator.generate_and_save_variants(
    num_variants=2,
    strategy="balanced",
    activate_first=True       # Activate first variant
)
```

### Create Custom Version

```python
version = await generator.create_prompt_version(
    system_prompt="Your prompt...",
    version_type="minor",     # major/minor/patch
    change_summary="What changed",
    activate=True             # Make active
)
```

### Get Active Prompt

```python
active = await generator.get_active_prompt()
```

### Compare Versions

```python
comparison = await generator.compare_prompts("1.0.0", "1.1.0")
```

### View History

```python
history = await generator.get_version_history(limit=10)
```

---

## Integration Points

### 1. With Teacher AI

```python
# After Teacher AI extracts patterns
from app.services.teacher_service import TeacherService
from app.services.prompt_generator_service import PromptGeneratorService

async for db in get_async_session():
    # Step 1: Teacher extracts patterns
    teacher = TeacherService(db)
    cycle = await teacher.run_learning_cycle()

    # Step 2: Generate optimized prompts from patterns
    generator = PromptGeneratorService(db)
    versions = await generator.generate_and_save_variants(
        num_variants=2,
        strategy="think_mode"
    )

    print(f"New patterns → {len(versions)} prompt variants")
    break
```

### 2. With AI Service

```python
from app.services.ai_service import AIService
from app.services.prompt_generator_service import PromptGeneratorService

async for db in get_async_session():
    # Get active prompt
    generator = PromptGeneratorService(db)
    active_prompt = await generator.get_active_prompt()

    # Use in AI service
    ai = AIService()
    response = await ai.chat(
        messages=[{"role": "user", "content": customer_message}],
        system_prompt=active_prompt
    )

    break
```

### 3. With Training API

```python
from fastapi import APIRouter, Depends
from app.services.prompt_generator_service import PromptGeneratorService

router = APIRouter()

@router.post("/training/generate-prompts")
async def generate_prompts(
    strategy: str = "balanced",
    db: AsyncSession = Depends(get_db)
):
    generator = PromptGeneratorService(db)

    versions = await generator.generate_and_save_variants(
        num_variants=3,
        strategy=strategy,
        activate_first=False  # Manual activation
    )

    return {"versions": [v.version for v in versions]}
```

---

## Troubleshooting

### No patterns found

```python
# Check if patterns exist
async for db in get_async_session():
    generator = PromptGeneratorService(db)
    patterns = await generator._get_patterns_by_type()

    print(f"Patterns: {sum(len(p) for p in patterns.values())}")

    # If 0, run Teacher AI first:
    # teacher = TeacherService(db)
    # await teacher.run_learning_cycle()
    break
```

### No few-shot examples

```python
# Check if training conversations exist
async for db in get_async_session():
    from app.models.training import TrainingConversation
    from sqlalchemy import select, func

    result = await db.execute(select(func.count(TrainingConversation.id)))
    count = result.scalar()

    print(f"Training conversations: {count}")

    # If 0, import conversations first
    break
```

### Version not activating

```python
# Manually activate a version
async for db in get_async_session():
    from app.models.training import PromptVersion
    from sqlalchemy import select

    # Get version
    result = await db.execute(
        select(PromptVersion).where(PromptVersion.version == "1.2.0")
    )
    version = result.scalar_one_or_none()

    if version:
        # Deactivate all others
        all_result = await db.execute(
            select(PromptVersion).where(PromptVersion.is_active == True)
        )
        for v in all_result.scalars().all():
            v.is_active = False

        # Activate this one
        version.is_active = True
        version.activated_at = datetime.utcnow()
        await db.commit()

        print(f"Activated v{version.version}")
    break
```

---

## Performance Tips

### 1. Cache Active Prompt

```python
# Instead of fetching every time
active_prompt = await generator.get_active_prompt()

# Cache it (e.g., Redis)
await redis.set("active_prompt", active_prompt, ex=3600)  # 1 hour

# Use cached version
prompt = await redis.get("active_prompt") or await generator.get_active_prompt()
```

### 2. Batch Version Creation

```python
# Generate multiple strategies at once
strategies = ["balanced", "aggressive", "conservative"]

all_versions = []
for strategy in strategies:
    versions = await generator.generate_and_save_variants(
        num_variants=1,
        strategy=strategy,
        activate_first=False
    )
    all_versions.extend(versions)

print(f"Created {len(all_versions)} versions")
```

### 3. Async Pattern Fetching

```python
# Already async - patterns are fetched in parallel
# No additional optimization needed
variants = await generator.generate_prompt_variants(num_variants=3)
```

---

## Next Steps

1. **Run the test script** to verify everything works
2. **Generate your first variant** with balanced strategy
3. **Activate it** and monitor performance
4. **A/B test** different strategies
5. **Iterate** based on conversion metrics

---

**Need Help?**

- 📖 Full documentation: `PROMPT_GENERATOR_README.md`
- 🧪 Test script: `scripts/test_prompt_generator.py`
- 💬 Teacher AI integration: `app/services/teacher_service.py`

---

**Created:** 2025-01-20
**Status:** Production Ready ✅
