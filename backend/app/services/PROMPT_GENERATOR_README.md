# Prompt Generator Service

**Pure Python service for generating optimized AI prompt variants from extracted conversation patterns.**

## Overview

The `PromptGeneratorService` combines:
1. **Base prompt template** (CarbonCraft identity, products, safety rules)
2. **Extracted patterns** (successful responses from real conversations)
3. **Few-shot examples** (real conversation snippets)
4. **Think Mode instructions** (for Sarvam-M reasoning)

To create optimized, versioned prompts for the Student AI (Sarvam-M).

## Key Features

- ✅ **Pure Python** - No API calls, deterministic template assembly
- ✅ **A/B Testing** - Generate 2-3 variants per cycle with different emphases
- ✅ **Version Control** - Automatic semantic versioning (major.minor.patch)
- ✅ **Few-Shot Learning** - Includes real conversation examples
- ✅ **Think Mode Support** - Optimized for Sarvam-M reasoning patterns
- ✅ **Pattern Integration** - Incorporates winning patterns from Teacher AI analysis

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                 PROMPT GENERATOR SERVICE                     │
│                                                              │
│  Input:                                                      │
│  ├─ ExtractedPattern (from Teacher AI)                     │
│  ├─ TrainingConversation (few-shot examples)               │
│  ├─ ConversationAnalysis (learning insights)               │
│  └─ Strategy (aggressive/conservative/balanced/think_mode)  │
│                                                              │
│  Process:                                                    │
│  ├─ Fetch top patterns by type                             │
│  ├─ Group patterns by emphasis                             │
│  ├─ Extract few-shot examples                              │
│  ├─ Assemble template sections                             │
│  └─ Apply style adjustments                                │
│                                                              │
│  Output:                                                     │
│  └─ PromptVersion (versioned, trackable, A/B testable)     │
└─────────────────────────────────────────────────────────────┘
```

## Usage Examples

### 1. Generate 3 Balanced Variants

```python
from app.services.prompt_generator_service import PromptGeneratorService
from app.core.database import get_db

async with get_db() as db:
    generator = PromptGeneratorService(db)

    # Generate 3 variants with balanced strategy
    variants = await generator.generate_prompt_variants(
        num_variants=3,
        variant_strategy="balanced"
    )

    for i, variant in enumerate(variants, 1):
        print(f"\n=== VARIANT {i} ===")
        print(f"Patterns used: {variant['metadata']['num_patterns']}")
        print(f"Examples included: {variant['metadata']['num_examples']}")
        print(f"Emphasis: {', '.join(variant['metadata']['emphasis_types'])}")
        print(f"\nPrompt preview:\n{variant['prompt'][:500]}...")
```

### 2. Generate and Save Think Mode Variants

```python
async with get_db() as db:
    generator = PromptGeneratorService(db)

    # Generate Think Mode optimized variants and save to DB
    versions = await generator.generate_and_save_variants(
        num_variants=2,
        strategy="think_mode",
        activate_first=True  # Activate first variant immediately
    )

    print(f"Created {len(versions)} Think Mode variants")
    for v in versions:
        print(f"- v{v.version}: {v.change_summary}")
```

### 3. Create Custom Prompt Version

```python
async with get_db() as db:
    generator = PromptGeneratorService(db)

    # Create a custom prompt version
    custom_prompt = """
    You are CarbonCraft's AI...
    [your custom prompt here]
    """

    version = await generator.create_prompt_version(
        system_prompt=custom_prompt,
        version_type="minor",
        change_summary="Added custom greeting for festival season",
        generated_by="manual",
        activate=True
    )

    print(f"Created version {version.version}")
```

### 4. Compare Two Versions

```python
async with get_db() as db:
    generator = PromptGeneratorService(db)

    comparison = await generator.compare_prompts("1.5.0", "1.6.0")

    print(f"Length change: {comparison['diff']['length_change']} chars")
    print(f"Patterns added: {comparison['diff']['patterns_added']}")
    print(f"Patterns removed: {comparison['diff']['patterns_removed']}")
```

### 5. Get Active Prompt

```python
async with get_db() as db:
    generator = PromptGeneratorService(db)

    active_prompt = await generator.get_active_prompt()

    if active_prompt:
        print(f"Active prompt length: {len(active_prompt)} chars")
    else:
        print("No active prompt - using default")
```

## Generation Strategies

### 1. `balanced` (Default)
- **Emphasis**: objection_handling, closing, greeting, price_reveal
- **Tone**: Friendly and helpful
- **Use case**: General-purpose, well-rounded approach
- **Best for**: Initial deployment, stable performance

### 2. `aggressive`
- **Emphasis**: closing, price_reveal, objection_handling
- **Tone**: Confident and decisive
- **Length**: Brief and action-oriented
- **Use case**: High-intent customers, conversion optimization
- **Best for**: Performance marketing campaigns

### 3. `conservative`
- **Emphasis**: trust_building, greeting, follow_up
- **Tone**: Warm and patient
- **Length**: Detailed and reassuring
- **Use case**: Trust-sensitive segments, premium customers
- **Best for**: High-value leads, relationship building

### 4. `think_mode` (Sarvam-M Optimized)
- **Emphasis**: objection_handling, closing, price_reveal
- **Special**: Includes explicit thinking instructions
- **Format**: Uses `<think>` tags for reasoning
- **Use case**: Sarvam-M Think Mode optimization
- **Best for**: Maximum response quality, complex situations

## Pattern Section Structure

Each generated prompt includes:

### 1. Base Identity
```markdown
## YOUR IDENTITY
- You represent CarbonCraft
- Website: carboncraft.in
- Friendly Hindi/Hinglish with English
```

### 2. Products & Pricing
```markdown
## PRODUCTS & PRICING
| Product | Price |
| Matte Black | ₹2,999 |
...
```

### 3. Safety Rules
```markdown
## SAFETY RULES (CRITICAL)
❌ NEVER ask for: CVV, PIN, OTP
✅ ALLOWED: Card front photo (CVV hidden)
```

### 4. Pattern Sections (Dynamic)
Generated from `ExtractedPattern` database:
```markdown
## GREETING & INITIAL CONTACT

### Warm Hindi Greeting
**When customer says:**
- "Hello"
- "Hi"
- "Kya hai ye?"

**Best response approach:**
"Namaste! 😊 Main CarbonCraft se bol raha hoon..."

**Why this works:** Creates immediate rapport in customer's language

**Example:**
Customer: "Hello"
You: "Namaste! Main CarbonCraft se bol raha hoon..."
```

### 5. Think Mode Instructions (if strategy=think_mode)
```markdown
## HOW TO THINK (Sarvam-M Think Mode)

### 1. UNDERSTAND THE CUSTOMER
<think>
- What is the customer really asking?
- What stage are they in?
...
</think>
```

### 6. Few-Shot Examples
```markdown
## REAL CONVERSATION EXAMPLES

### Example 1: ✅ CONVERTED (purchase)
**Customer:** "Metal card kitne ka hai?"
**CarbonCraft:** "Matte Black ₹2,999 hai sir..."

**Outcome:** Converted - ₹2,999
**Key Success Factor:** Quick price reveal + value highlight
```

## Version Management

### Semantic Versioning

- **Major** (X.0.0): Breaking changes, complete prompt overhaul
- **Minor** (x.X.0): New patterns added, strategy changes
- **Patch** (x.x.X): Small tweaks, bug fixes

### Auto-Increment Rules

```python
# Increment from 1.5.3
_increment_version("1.5.3", "major")   # → 2.0.0
_increment_version("1.5.3", "minor")   # → 1.6.0
_increment_version("1.5.3", "patch")   # → 1.5.4
```

### Version Tracking

Each `PromptVersion` record stores:
- `version`: Semantic version string
- `system_prompt`: Full prompt text
- `patterns_added`: UUIDs of patterns included
- `patterns_removed`: UUIDs of patterns removed
- `change_summary`: Human-readable summary
- `generation_reasoning`: Why this prompt was created
- `is_active`: Currently active flag
- `conversations_handled`: Performance metrics
- `conversion_rate`: A/B test results

## Pattern Selection Logic

### Pattern Fetching

```python
async def _get_patterns_by_type(
    min_success_rate=0.6,  # Only high-performing patterns
    limit_per_type=10      # Top 10 per category
) -> Dict[str, List[ExtractedPattern]]
```

Patterns are:
1. Filtered by `is_active=True` and `success_rate >= 0.6`
2. Grouped by `pattern_type` (greeting, objection_handling, closing, etc.)
3. Sorted by `success_rate` descending
4. Limited to top N per type

### Pattern Types Used

| Type | Description | Emphasis In |
|------|-------------|-------------|
| `greeting` | Initial contact, introductions | ALL strategies |
| `price_reveal` | Pricing discussions | aggressive, balanced |
| `objection_handling` | Addressing concerns | ALL strategies |
| `closing` | Converting to sale | aggressive, balanced |
| `trust_building` | Building confidence | conservative |
| `follow_up` | Nurturing leads | conservative |

## Few-Shot Example Selection

### Selection Criteria

```python
# Winners: Top 3 converted conversations by order_value
converted_conversations = (
    filter(outcome=CONVERTED)
    .order_by(order_value DESC)
    .limit(3)
)

# Learnings: 1-2 lost conversations with low handling_quality
lost_conversations = (
    filter(outcome=LOST, handling_quality < 0.6)
    .order_by(created_at DESC)
    .limit(2)
)
```

### Example Format

```python
{
    "outcome": "converted",
    "type": "purchase",  # From ConversationAnalysis.customer_intent
    "exchanges": [
        {"customer": "...", "business": "..."},
        {"customer": "...", "business": "..."}
    ],
    "outcome_description": "Converted - ₹2,999",
    "key_learning": "Successfully handled price objection with value focus"
}
```

## Think Mode Optimization

### What is Think Mode?

Sarvam-M's Think Mode allows the AI to:
1. **Reason before responding** in `<think>` tags
2. **Use structured thinking** for complex situations
3. **Adjust reasoning effort** (low/medium/high)

### Think Mode Prompt Structure

```markdown
## HOW TO THINK (Sarvam-M Think Mode)

Before responding, use <think> tags to reason through:

### 1. UNDERSTAND THE CUSTOMER
<think>
- What is the customer really asking? (intent)
- What stage are they in? (inquiry/interest/objection/ready)
- What's their emotional state? (excited/hesitant/confused/frustrated)
- What language are they using? (hindi/hinglish/english)
</think>

### 2. CHOOSE APPROACH
<think>
- Which pattern applies here?
- What's the best response strategy?
- How direct/detailed should I be?
- What reassurance might they need?
</think>

### 3. FORMULATE RESPONSE
<think>
- Start with acknowledgment
- Provide value/answer
- Add reassurance if needed
- End with clear next step
</think>
```

### Reasoning Effort Levels

Automatically determined based on pattern type:

| Effort | Pattern Types | Use Case |
|--------|--------------|----------|
| **high** | objection_handling, negotiation, complaint, trust_building | Complex situations requiring deep reasoning |
| **medium** | price_reveal, inquiry, general | Standard customer interactions |
| **low** | greeting, follow_up, status | Simple, routine responses |

## Integration with Teacher AI

### Workflow

```
1. Teacher AI analyzes conversations
   ↓
2. Extracts patterns → ExtractedPattern table
   ↓
3. Prompt Generator fetches patterns
   ↓
4. Generates optimized variants
   ↓
5. Saves to PromptVersion table
   ↓
6. A/B test in production
   ↓
7. Track performance metrics
   ↓
8. Repeat cycle
```

### Teacher AI → Prompt Generator Data Flow

```python
# Teacher AI extracts pattern
pattern = ExtractedPattern(
    pattern_type="objection_handling",
    pattern_name="Handle: price_high",
    trigger_phrases=["bahut mehenga", "too expensive"],
    response_template="Sir, quality dekho...",
    thinking_steps="1. Acknowledge concern\n2. Shift to value",
    why_effective="Focuses on value, not price",
    success_rate=0.85
)

# Prompt Generator includes it
variants = await generator.generate_prompt_variants(
    strategy="balanced"
)
# Pattern automatically included if success_rate >= 0.6
```

## Performance Tracking

### Metrics Stored Per Version

Each `PromptVersion` tracks:

```python
{
    "conversations_handled": 1247,
    "conversion_rate": 0.28,  # 28% conversion
    "avg_customer_satisfaction": 0.82,
    "avg_response_quality": 0.75
}
```

### A/B Testing Workflow

```python
# 1. Generate 2 variants
versions = await generator.generate_and_save_variants(
    num_variants=2,
    strategy="balanced"
)

# 2. Activate first variant
versions[0].is_active = True
await db.commit()

# 3. Track performance (in production)
# After 1 week:
versions[0].conversations_handled = 856
versions[0].conversion_rate = 0.31

# 4. Compare with second variant
versions[1].is_active = True
versions[0].is_active = False
# Repeat tracking

# 5. Select winner
if versions[1].conversion_rate > versions[0].conversion_rate:
    keep_active(versions[1])
else:
    keep_active(versions[0])
```

## API Integration

### Example: Training API Endpoint

```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.services.prompt_generator_service import PromptGeneratorService

router = APIRouter()

@router.post("/training/generate-prompts")
async def generate_prompts(
    strategy: str = "balanced",
    num_variants: int = 3,
    activate: bool = False,
    db: AsyncSession = Depends(get_db)
):
    """Generate prompt variants for A/B testing."""
    generator = PromptGeneratorService(db)

    versions = await generator.generate_and_save_variants(
        num_variants=num_variants,
        strategy=strategy,
        activate_first=activate
    )

    return {
        "status": "success",
        "variants_created": len(versions),
        "versions": [
            {
                "version": v.version,
                "strategy": strategy,
                "patterns_count": len(v.patterns_added or []),
                "is_active": v.is_active
            }
            for v in versions
        ]
    }
```

## Configuration

### Default Settings

```python
# Pattern selection
MIN_SUCCESS_RATE = 0.6  # Only use patterns with 60%+ success
LIMIT_PER_TYPE = 10     # Top 10 patterns per type

# Few-shot examples
MAX_EXAMPLES = 5        # Max examples in prompt
CONVERTED_EXAMPLES = 3  # Winning conversations
LOST_EXAMPLES = 2       # Learning from failures

# Variant generation
DEFAULT_NUM_VARIANTS = 3
DEFAULT_STRATEGY = "balanced"
```

### Customization

Override defaults when calling:

```python
patterns = await generator._get_patterns_by_type(
    min_success_rate=0.7,   # Stricter filtering
    limit_per_type=5        # Fewer patterns per type
)

examples = await generator._get_few_shot_examples(
    limit=3  # Only 3 examples
)
```

## Best Practices

### 1. **Start with Balanced Strategy**
```python
# First deployment
versions = await generator.generate_and_save_variants(
    strategy="balanced",
    activate_first=True
)
```

### 2. **A/B Test Variants**
```python
# Generate 2 variants, test both
versions = await generator.generate_and_save_variants(
    num_variants=2,
    strategy="balanced"
)

# Activate first, track for 1 week
# Then activate second, compare results
```

### 3. **Use Think Mode for Quality**
```python
# For maximum response quality
versions = await generator.generate_and_save_variants(
    strategy="think_mode",
    num_variants=1
)
```

### 4. **Version Control Discipline**
```python
# Always provide clear change summaries
version = await generator.create_prompt_version(
    system_prompt=custom_prompt,
    version_type="minor",
    change_summary="Added Diwali festival greeting patterns",
    generation_reasoning="Festival season - added culturally relevant greetings"
)
```

### 5. **Monitor Performance**
```python
# Check version history regularly
history = await generator.get_version_history(limit=10)

for v in history:
    if v['conversion_rate']:
        print(f"v{v['version']}: {v['conversion_rate']:.1%} conversion")
```

## Troubleshooting

### Issue: No patterns found
```python
# Check pattern count
patterns = await generator._get_patterns_by_type()
print(f"Patterns by type: {[(k, len(v)) for k, v in patterns.items()]}")

# Lower success_rate threshold if needed
patterns = await generator._get_patterns_by_type(min_success_rate=0.4)
```

### Issue: Empty few-shot examples
```python
# Check conversation count
examples = await generator._get_few_shot_examples()
print(f"Examples found: {len(examples)}")

# Ensure TrainingConversation table has data
```

### Issue: Version conflict
```python
# Check current active version
current = await generator._get_prompt_version()
print(f"Current active: v{current.version if current else 'None'}")

# Deactivate all and start fresh
result = await db.execute(
    select(PromptVersion).where(PromptVersion.is_active == True)
)
for v in result.scalars().all():
    v.is_active = False
await db.commit()
```

## Future Enhancements

### Planned Features

1. **Automatic A/B Testing**
   - Auto-rotate variants based on time
   - Statistical significance testing
   - Winner selection algorithm

2. **Pattern Decay Detection**
   - Track pattern performance over time
   - Auto-deprecate underperforming patterns

3. **Language Distribution Optimization**
   - Analyze language mix in responses
   - Adjust to target: 40% EN, 40% HI, 20% Hinglish

4. **Embeddings for Pattern Similarity**
   - Use vector similarity to merge duplicate patterns
   - Cluster similar patterns for deduplication

5. **Dynamic Prompt Adjustment**
   - Real-time prompt tweaking based on live metrics
   - Adaptive pattern weighting

---

**Created:** 2025-01-20
**Version:** 1.0.0
**Status:** Production Ready ✅
