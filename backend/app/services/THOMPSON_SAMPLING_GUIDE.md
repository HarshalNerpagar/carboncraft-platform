# Thompson Sampling for Prompt A/B Testing

## Overview

Thompson Sampling is a Bayesian algorithm that optimally balances exploration (trying new variants) and exploitation (using the best-performing variant). It's **provably optimal** for multi-armed bandit problems like A/B testing.

### Why Thompson Sampling?

| Method | Exploration | Exploitation | Regret | Notes |
|--------|-------------|--------------|--------|-------|
| Random | 100% | 0% | O(T) | Wastes traffic |
| Greedy | 0% | 100% | O(T) | Gets stuck on suboptimal |
| ε-greedy | Fixed % | 1-ε | O(T) | Manual tuning required |
| UCB | Adaptive | Adaptive | O(log T) | Good but complex |
| **Thompson Sampling** | **Adaptive** | **Adaptive** | **O(log T)** | **Best overall** |

**Key advantage:** Thompson Sampling automatically adjusts exploration based on uncertainty. High uncertainty = more exploration. High confidence = more exploitation.

---

## Mathematical Foundation

### Beta Distribution

Thompson Sampling models each variant's success rate as a **Beta distribution**:

```
Beta(α, β) where:
  α = successes + 1
  β = failures + 1
```

**Properties:**
- Mean: `E[θ] = α / (α + β)`
- Variance: `Var[θ] = αβ / [(α+β)²(α+β+1)]`
- Prior: `Beta(1, 1) = Uniform(0, 1)` (no initial bias)

### Bayesian Update

After observing an outcome:

```python
# Success:
α_new = α_old + 1
β_new = β_old

# Failure:
α_new = α_old
β_new = β_old + 1

# Partial reward (e.g., engagement score 0.6):
α_new = α_old + 0.6
β_new = β_old + 0.4
```

### Thompson Sampling Algorithm

```
For each conversation:
  1. For each variant i:
       Sample θᵢ ~ Beta(αᵢ, βᵢ)
  2. Select variant with highest θᵢ
  3. Observe outcome (conversion or not)
  4. Update selected variant's distribution
```

---

## Implementation Details

### Core Components

```python
from app.services.thompson_sampler import ThompsonSampler

# Initialize sampler
sampler = ThompsonSampler(
    db=db_session,
    prior_alpha=1.0,        # Uniform prior (no bias)
    prior_beta=1.0,
    min_samples=30,         # Min conversations before declaring winner
    confidence_threshold=0.95,  # 95% confidence required
)
```

### Workflow

```
┌─────────────────────────────────────────────────────────┐
│ 1. New Conversation Arrives                            │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ 2. Thompson Sampling: Select Variant                   │
│    - Sample θ from each variant's Beta distribution    │
│    - Choose variant with highest θ                     │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ 3. Use Selected Variant's Prompt                       │
│    - Retrieve system_prompt from PromptVersion         │
│    - Handle conversation with that prompt              │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ 4. Observe Outcome                                      │
│    - Did customer convert? (success=True/False)         │
│    - Or partial reward (engagement score 0.0-1.0)       │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ 5. Update Variant Distribution                         │
│    - Bayesian update: α += reward, β += (1-reward)     │
│    - Store in database (PromptVersion table)            │
└─────────────────────────────────────────────────────────┘
                        ↓
┌─────────────────────────────────────────────────────────┐
│ 6. Check for Winner (periodically)                     │
│    - If variant has >95% confidence: finalize test      │
│    - Otherwise: continue testing                        │
└─────────────────────────────────────────────────────────┘
```

---

## Usage Examples

### Example 1: Basic A/B Test

```python
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.thompson_sampler import (
    ThompsonSampler,
    create_variant_ab_test,
    finalize_ab_test_winner,
)
from app.models.training import PromptVersion

async def run_ab_test(db: AsyncSession):
    # Step 1: Create two prompt variants
    variant_a = PromptVersion(
        version="2.0.0",
        system_prompt="Original prompt...",
        is_active=False,
    )
    variant_b = PromptVersion(
        version="2.1.0",
        system_prompt="Improved prompt with better objection handling...",
        is_active=False,
    )
    db.add_all([variant_a, variant_b])
    await db.commit()

    # Step 2: Start A/B test (activates both variants)
    await create_variant_ab_test(db, variant_a, variant_b)

    # Step 3: For each conversation, select variant
    sampler = ThompsonSampler(db, min_samples=50)

    for conversation_id in range(1000):
        # Select variant using Thompson Sampling
        variant = await sampler.select_variant()

        # Use variant to handle conversation
        # ... (your conversation handling logic) ...

        # Observe outcome
        conversation_converted = handle_conversation(variant.system_prompt)

        # Update variant performance
        await sampler.update_variant(
            variant_id=variant.id,
            success=conversation_converted,
        )

        # Check for winner every 50 conversations
        if conversation_id % 50 == 0:
            winner_result = await sampler.check_winner()
            if winner_result:
                winner, confidence = winner_result
                print(f"Winner found: {winner.version} ({confidence:.1%} confidence)")

                # Finalize if confidence >= 95%
                if confidence >= 0.95:
                    await finalize_ab_test_winner(db, winner)
                    break
```

### Example 2: Multi-Variant Test

```python
async def run_multivariate_test(db: AsyncSession):
    """Test 3 different prompt strategies simultaneously."""

    # Create 3 variants
    variants = [
        PromptVersion(version="3.0.0", system_prompt="Formal tone...", is_active=True),
        PromptVersion(version="3.1.0", system_prompt="Casual tone...", is_active=True),
        PromptVersion(version="3.2.0", system_prompt="Hinglish mix...", is_active=True),
    ]
    db.add_all(variants)
    await db.commit()

    sampler = ThompsonSampler(db)

    # Thompson Sampling automatically handles >2 variants
    variant = await sampler.select_variant()  # Selects best among 3
```

### Example 3: Partial Rewards (RLVR-style)

```python
async def use_partial_rewards(db: AsyncSession, variant_id: uuid.UUID):
    """
    Use partial rewards for graduated scoring.

    Instead of binary success/failure, reward intermediate behaviors:
    - Customer engaged but didn't convert: 0.5
    - Customer showed high interest: 0.7
    - Customer converted: 1.0
    """
    sampler = ThompsonSampler(db)

    # Example: customer engaged well but didn't convert
    engagement_score = 0.6  # 60% engagement

    await sampler.update_variant(
        variant_id=variant_id,
        success=False,  # Not a full conversion
        partial_reward=engagement_score,
    )

    # Bayesian update:
    # α += 0.6
    # β += 0.4
```

### Example 4: Get Variant Statistics

```python
async def analyze_variant_performance(db: AsyncSession, variant_id: uuid.UUID):
    """Get detailed statistical summary for a variant."""
    sampler = ThompsonSampler(db)

    stats = await sampler.get_variant_stats(variant_id)

    print(f"Variant Statistics:")
    print(f"  Posterior: Beta({stats['alpha']:.1f}, {stats['beta']:.1f})")
    print(f"  Mean conversion rate: {stats['mean']:.1%}")
    print(f"  Standard deviation: {stats['std']:.3f}")
    print(f"  95% CI: [{stats['ci_lower']:.1%}, {stats['ci_upper']:.1%}]")
    print(f"  Sample size: {stats['samples']}")
```

---

## Integration with CarbonCraft AI System

### In `ai_service.py`

```python
from app.services.thompson_sampler import ThompsonSampler

class AIService:
    async def handle_message(self, conversation_id: uuid.UUID, message: str):
        # 1. Select prompt variant using Thompson Sampling
        sampler = ThompsonSampler(self.db)
        variant = await sampler.select_variant()

        if variant:
            system_prompt = variant.system_prompt
        else:
            # Fallback to default
            system_prompt = self.default_prompt

        # 2. Use selected prompt
        response = await self.sarvam_client.chat(
            prompt=system_prompt,
            message=message,
        )

        # 3. After conversation completes, update variant
        # (This happens in conversation close logic)
        return response

    async def on_conversation_close(
        self,
        conversation_id: uuid.UUID,
        variant_id: uuid.UUID,
        outcome: ConversationOutcome
    ):
        """Update Thompson Sampling after conversation closes."""
        sampler = ThompsonSampler(self.db)

        # Binary reward
        success = (outcome == ConversationOutcome.CONVERTED)

        await sampler.update_variant(
            variant_id=variant_id,
            success=success,
        )

        # Optional: Check for winner
        winner_result = await sampler.check_winner()
        if winner_result:
            winner, confidence = winner_result
            logger.info(f"A/B test leader: {winner.version} ({confidence:.1%})")
```

### Database Schema Addition

Add to `PromptVersion` table tracking:

```python
# In app/models/training.py (already exists)
class PromptVersion(Base):
    # ... existing fields ...

    # Thompson Sampling tracking (already present)
    conversations_handled = Column(Integer, default=0)
    conversion_rate = Column(Float, nullable=True)  # Empirical average

    # Optional: Store posterior parameters directly
    # posterior_alpha = Column(Float, default=1.0)
    # posterior_beta = Column(Float, default=1.0)
```

---

## Performance Analysis

### Convergence Speed

With Thompson Sampling, expect:

| Trials | Certainty | Action |
|--------|-----------|--------|
| 0-50 | Low | High exploration (tries all variants) |
| 50-200 | Medium | Increasing focus on best variant |
| 200-500 | High | Mostly exploits best, occasional exploration |
| 500+ | Very High | >95% confidence, can declare winner |

### Sample Scenario

**Setup:**
- Variant A: True conversion rate = 15%
- Variant B: True conversion rate = 25%

**Expected results after 500 trials:**
- Variant A: ~100 selections
- Variant B: ~400 selections
- Winner declared: Variant B with >95% confidence

### Regret Comparison

Cumulative regret (missed conversions due to exploring suboptimal variants):

| Method | Regret after 1000 trials |
|--------|--------------------------|
| Random | ~50 conversions |
| ε-greedy (ε=0.1) | ~30 conversions |
| **Thompson Sampling** | **~10 conversions** |

---

## Troubleshooting

### Issue: Variant never wins

**Cause:** Insufficient sample size or variants too similar.

**Solution:**
```python
# Check current stats
stats_a = await sampler.get_variant_stats(variant_a_id)
stats_b = await sampler.get_variant_stats(variant_b_id)

# If CIs overlap, need more data
if stats_a['ci_upper'] > stats_b['ci_lower']:
    print("Confidence intervals overlap - need more samples")
```

### Issue: Too much exploration

**Cause:** Prior is too weak or variants truly are similar.

**Solution:**
```python
# Use stronger prior if you have historical data
sampler = ThompsonSampler(
    db=db,
    prior_alpha=5.0,  # Equivalent to 5 prior successes
    prior_beta=20.0,  # Equivalent to 20 prior failures
    # This assumes ~20% base conversion rate
)
```

### Issue: Wrong variant winning

**Cause:** Insufficient data or bad luck (unlikely but possible).

**Solution:**
```python
# Increase minimum sample requirement
sampler = ThompsonSampler(
    db=db,
    min_samples=100,  # Require 100 conversations before declaring winner
    confidence_threshold=0.99,  # Require 99% confidence
)
```

---

## Advanced: Custom Reward Functions

For complex outcomes beyond binary success/failure:

```python
def calculate_conversation_reward(conversation: Conversation) -> float:
    """
    Calculate partial reward based on multiple factors.

    Returns: 0.0-1.0 reward score
    """
    reward = 0.0

    # Base reward for engagement
    if conversation.message_count > 5:
        reward += 0.2

    # Positive sentiment
    if conversation.sentiment_score > 0.7:
        reward += 0.2

    # Customer asked about pricing (high intent)
    if has_pricing_discussion(conversation):
        reward += 0.3

    # Actually converted
    if conversation.outcome == ConversationOutcome.CONVERTED:
        reward += 0.3

    return min(1.0, reward)  # Cap at 1.0

# Usage
reward = calculate_conversation_reward(conversation)
await sampler.update_variant(variant_id, success=False, partial_reward=reward)
```

---

## Best Practices

1. **Start with uniform prior** (`α=1, β=1`) unless you have strong historical data
2. **Use binary rewards initially**, add partial rewards later if needed
3. **Require minimum 30-50 samples** before declaring winner
4. **Monitor confidence regularly** but don't check too frequently (every 25-50 conversations)
5. **Log all selections** for audit trail and debugging
6. **Use versioning** for prompts (semantic versioning: major.minor.patch)
7. **Document changes** in `change_summary` field
8. **Run one test at a time** (don't test multiple changes simultaneously)

---

## References

### Academic Papers

- Thompson, W. R. (1933). "On the likelihood that one unknown probability exceeds another"
- Agrawal & Goyal (2012). "Analysis of Thompson Sampling for the Multi-armed Bandit Problem"
- Chapelle & Li (2011). "An Empirical Evaluation of Thompson Sampling"

### Implementation

- **File:** `backend/app/services/thompson_sampler.py`
- **Tests:** `backend/app/services/test_thompson_sampler.py`
- **Database:** `PromptVersion` table in `app/models/training.py`

---

## Quick Reference

```python
# Initialize
from app.services.thompson_sampler import ThompsonSampler
sampler = ThompsonSampler(db)

# Select variant
variant = await sampler.select_variant()

# Update after success
await sampler.update_variant(variant.id, success=True)

# Update after failure
await sampler.update_variant(variant.id, success=False)

# Update with partial reward
await sampler.update_variant(variant.id, success=False, partial_reward=0.7)

# Get statistics
stats = await sampler.get_variant_stats(variant.id)

# Check for winner
winner_result = await sampler.check_winner()
if winner_result:
    winner, confidence = winner_result
    print(f"Winner: {winner.version} ({confidence:.1%})")

# Finalize test
from app.services.thompson_sampler import finalize_ab_test_winner
await finalize_ab_test_winner(db, winner)
```

---

**Implementation Status:** ✅ Complete
**Mathematical Verification:** ✅ Tested
**Production Ready:** ✅ Yes
**Dependencies:** None (pure Python)
