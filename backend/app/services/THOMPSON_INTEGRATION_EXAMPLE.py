"""
CarbonCraft - Thompson Sampling Integration Example

This file demonstrates how to integrate Thompson Sampling into the existing
AI conversation system for A/B testing prompt variants.

INTEGRATION POINTS:
-------------------
1. ai_service.py - Select variant on conversation start
2. Conversation close handler - Update variant performance
3. Admin API - Monitor A/B test progress
4. Scheduler - Check for winners daily

WORKFLOW:
---------
┌─────────────────────────────────────────────────────────────┐
│ 1. WhatsApp Message Arrives                                │
│    → webhooks/whatsapp.py                                   │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ 2. Thompson Sampling Selects Variant                       │
│    → ai_service.py: select_prompt_variant()                │
│    → Stores variant_id in conversation metadata            │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ 3. AI Handles Conversation with Selected Prompt            │
│    → Uses variant.system_prompt                            │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ 4. Conversation Closes with Outcome                        │
│    → conversation_service.py: close_conversation()         │
│    → Determines outcome (converted/lost/support)            │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ 5. Update Thompson Sampling                                │
│    → thompson_sampler.update_variant(variant_id, outcome)  │
│    → Bayesian update: α and β parameters                   │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ 6. Check for Winner (scheduled task)                       │
│    → scheduler.py: check_ab_test_winner()                  │
│    → If winner found: finalize_ab_test_winner()            │
└─────────────────────────────────────────────────────────────┘
"""

import logging
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, ConversationStatus
from app.models.training import ConversationOutcome, PromptVersion
from app.services.thompson_sampler import ThompsonSampler, finalize_ab_test_winner

logger = logging.getLogger(__name__)


# ============================================================================
# STEP 1: EXTEND CONVERSATION MODEL (add to app/models/conversation.py)
# ============================================================================

# Add to Conversation class:
# variant_id = Column(UUID(as_uuid=True), nullable=True)  # Selected PromptVersion
# variant_outcome = Column(SQLEnum(ConversationOutcome), nullable=True)


# ============================================================================
# STEP 2: MODIFY AI SERVICE (app/services/ai_service.py)
# ============================================================================

class AIServiceWithThompsonSampling:
    """
    Example modification to AIService to support Thompson Sampling.

    This shows how to integrate variant selection into the existing
    conversation handling flow.
    """

    def __init__(self, db: AsyncSession):
        self.db = db
        self.sampler = ThompsonSampler(
            db=db,
            min_samples=30,  # Need 30 conversations before declaring winner
            confidence_threshold=0.95,  # 95% confidence required
        )

    async def select_prompt_variant(self) -> Optional[PromptVersion]:
        """
        Select a prompt variant using Thompson Sampling.

        This is called when a new conversation starts.

        Returns:
            Selected PromptVersion or None if no variants active
        """
        variant = await self.sampler.select_variant()

        if variant:
            logger.info(
                f"Thompson Sampling selected variant {variant.version} "
                f"(conversations={variant.conversations_handled}, "
                f"conversion_rate={variant.conversion_rate or 0:.1%})"
            )
        else:
            logger.warning("No active prompt variants - using default prompt")

        return variant

    async def handle_message(
        self,
        conversation_id: uuid.UUID,
        message: str,
    ) -> str:
        """
        Handle incoming message with Thompson Sampling integration.

        Args:
            conversation_id: Conversation UUID
            message: User's message

        Returns:
            AI response
        """
        # Fetch conversation
        result = await self.db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()

        if not conversation:
            raise ValueError(f"Conversation {conversation_id} not found")

        # Select variant if not already selected
        if conversation.variant_id is None:
            variant = await self.select_prompt_variant()

            if variant:
                # Store selected variant
                conversation.variant_id = variant.id
                await self.db.commit()

                system_prompt = variant.system_prompt
                logger.info(f"Using variant {variant.version} for conversation {conversation_id}")
            else:
                # Fallback to default
                system_prompt = self._get_default_prompt()
                logger.info(f"Using default prompt for conversation {conversation_id}")
        else:
            # Use previously selected variant
            result = await self.db.execute(
                select(PromptVersion).where(PromptVersion.id == conversation.variant_id)
            )
            variant = result.scalar_one_or_none()
            system_prompt = variant.system_prompt if variant else self._get_default_prompt()

        # ... rest of message handling logic ...
        # response = await self.sarvam_client.chat(prompt=system_prompt, message=message)

        return "AI response here"

    def _get_default_prompt(self) -> str:
        """Get default system prompt as fallback."""
        return "You are a helpful sales assistant for CarbonCraft..."


# ============================================================================
# STEP 3: UPDATE CONVERSATION CLOSE HANDLER
# ============================================================================

async def close_conversation_with_variant_update(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    outcome: ConversationOutcome,
) -> None:
    """
    Close conversation and update Thompson Sampling.

    This should be called when:
    - Customer converts (places order)
    - Customer explicitly rejects
    - Conversation times out
    - Agent closes conversation

    Args:
        db: Database session
        conversation_id: Conversation UUID
        outcome: Conversation outcome
    """
    # Fetch conversation
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = result.scalar_one_or_none()

    if not conversation:
        logger.error(f"Conversation {conversation_id} not found")
        return

    # Update conversation status
    conversation.status = ConversationStatus.CLOSED
    conversation.variant_outcome = outcome

    # Update Thompson Sampling if variant was used
    if conversation.variant_id:
        sampler = ThompsonSampler(db)

        # Determine success
        success = (outcome == ConversationOutcome.CONVERTED)

        # Option 1: Binary reward
        await sampler.update_variant(
            variant_id=conversation.variant_id,
            success=success,
        )

        # Option 2: Partial reward (graduated scoring)
        # partial_reward = calculate_conversation_reward(conversation, outcome)
        # await sampler.update_variant(
        #     variant_id=conversation.variant_id,
        #     success=success,
        #     partial_reward=partial_reward,
        # )

        logger.info(
            f"Updated variant performance: "
            f"conversation={conversation_id}, "
            f"variant={conversation.variant_id}, "
            f"outcome={outcome.value}, "
            f"success={success}"
        )

    await db.commit()


def calculate_conversation_reward(
    conversation: Conversation,
    outcome: ConversationOutcome,
) -> float:
    """
    Calculate partial reward for graduated scoring.

    This enables more nuanced feedback than binary success/failure.

    Args:
        conversation: Conversation object
        outcome: Final outcome

    Returns:
        Reward score in [0.0, 1.0]
    """
    reward = 0.0

    # Base reward for engagement
    if conversation.message_count >= 5:
        reward += 0.2

    # Positive signals
    if conversation.message_count >= 10:
        reward += 0.1  # High engagement

    # Outcome-based reward
    if outcome == ConversationOutcome.CONVERTED:
        reward += 0.7  # Full conversion
    elif outcome == ConversationOutcome.SUPPORT:
        reward += 0.3  # At least they engaged
    elif outcome == ConversationOutcome.PENDING:
        reward += 0.2  # Still in progress
    # LOST gets 0 additional reward

    return min(1.0, reward)  # Cap at 1.0


# ============================================================================
# STEP 4: SCHEDULED TASK TO CHECK FOR WINNERS
# ============================================================================

async def check_ab_test_winner_task(db: AsyncSession) -> None:
    """
    Scheduled task to check if A/B test has a clear winner.

    Run this daily or after every 50 conversations.

    This should be added to app/services/scheduler.py
    """
    sampler = ThompsonSampler(db, min_samples=30, confidence_threshold=0.95)

    winner_result = await sampler.check_winner()

    if winner_result:
        winner, confidence = winner_result

        logger.info(
            f"A/B test winner detected: {winner.version} "
            f"(confidence={confidence:.1%}, "
            f"conversion_rate={winner.conversion_rate:.1%})"
        )

        # Optionally auto-finalize if confidence >= 99%
        if confidence >= 0.99:
            await finalize_ab_test_winner(db, winner)
            logger.info(f"A/B test auto-finalized: {winner.version} is now active")

            # Send notification to admin
            # await notification_service.send_ab_test_winner_notification(winner)


# ============================================================================
# STEP 5: ADMIN API ENDPOINTS (add to app/api/admin/)
# ============================================================================

from fastapi import APIRouter, Depends
from app.api.deps import get_db

router = APIRouter()


@router.get("/ab-test/status")
async def get_ab_test_status(db: AsyncSession = Depends(get_db)):
    """
    Get current A/B test status.

    Returns statistics for all active variants.
    """
    sampler = ThompsonSampler(db)
    variants = await sampler._get_active_variants()

    if not variants:
        return {"active": False, "message": "No A/B test running"}

    stats = []
    for variant in variants:
        variant_stats = await sampler.get_variant_stats(variant.id)
        stats.append({
            "version": variant.version,
            "conversations": variant.conversations_handled,
            "conversion_rate": variant.conversion_rate,
            "mean": variant_stats["mean"],
            "ci_lower": variant_stats["ci_lower"],
            "ci_upper": variant_stats["ci_upper"],
            "std": variant_stats["std"],
        })

    # Check for winner
    winner_result = await sampler.check_winner()
    if winner_result:
        winner, confidence = winner_result
        winner_info = {
            "version": winner.version,
            "confidence": confidence,
        }
    else:
        winner_info = None

    return {
        "active": True,
        "variants": stats,
        "winner": winner_info,
    }


@router.post("/ab-test/finalize/{variant_id}")
async def finalize_ab_test(
    variant_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """
    Manually finalize A/B test by promoting a variant to production.

    Args:
        variant_id: UUID of winning variant
    """
    result = await db.execute(
        select(PromptVersion).where(PromptVersion.id == variant_id)
    )
    variant = result.scalar_one_or_none()

    if not variant:
        return {"error": "Variant not found"}

    await finalize_ab_test_winner(db, variant)

    return {
        "success": True,
        "message": f"Variant {variant.version} is now active",
        "conversion_rate": variant.conversion_rate,
    }


# ============================================================================
# STEP 6: EXAMPLE USAGE - STARTING A NEW A/B TEST
# ============================================================================

async def start_new_ab_test_example(db: AsyncSession):
    """
    Complete example: Start a new A/B test comparing two prompts.
    """
    from app.services.thompson_sampler import create_variant_ab_test

    # Create variant A (current production prompt)
    variant_a = PromptVersion(
        version="4.0.0",
        system_prompt="""You are a sales assistant for CarbonCraft.
        Be professional and help customers customize their metal cards.
        Always ask about budget early and address price objections clearly.""",
        is_active=False,
        is_baseline=True,  # Mark as baseline for comparison
    )

    # Create variant B (new experimental prompt)
    variant_b = PromptVersion(
        version="4.1.0",
        system_prompt="""You are a sales assistant for CarbonCraft.
        Build rapport first, then discuss products naturally.
        Focus on value and craftsmanship, not just price.
        Use customer's language (Hindi/English/Hinglish) naturally.""",
        is_active=False,
        change_summary="Experiment: Rapport-first approach vs. direct sales",
    )

    db.add_all([variant_a, variant_b])
    await db.commit()

    # Start A/B test (activates both variants)
    await create_variant_ab_test(db, variant_a, variant_b)

    logger.info(
        f"Started A/B test: {variant_a.version} (baseline) vs {variant_b.version} (experiment)"
    )

    # From this point on, Thompson Sampling will:
    # 1. Select variants for new conversations
    # 2. Update performance after each conversation
    # 3. Gradually converge to the better variant
    # 4. Declare winner when confidence >= 95%


# ============================================================================
# MIGRATION GUIDE
# ============================================================================

"""
To integrate Thompson Sampling into CarbonCraft:

1. DATABASE MIGRATION
   -------------------
   Create migration: alembic revision -m "add variant tracking"

   Add to Conversation table:
   ```python
   variant_id = Column(UUID(as_uuid=True), nullable=True)
   variant_outcome = Column(SQLEnum(ConversationOutcome), nullable=True)
   ```

2. MODIFY ai_service.py
   ---------------------
   - Add ThompsonSampler initialization
   - Call select_prompt_variant() on new conversations
   - Store variant_id in conversation

3. MODIFY CONVERSATION CLOSE LOGIC
   --------------------------------
   - Determine outcome (CONVERTED/LOST/SUPPORT)
   - Call thompson_sampler.update_variant()

4. ADD SCHEDULER TASK
   -------------------
   - Add check_ab_test_winner_task() to daily schedule
   - Run every 24 hours or after every 50 conversations

5. ADD ADMIN API
   --------------
   - GET /admin/ab-test/status
   - POST /admin/ab-test/finalize/{variant_id}
   - Add dashboard UI to monitor progress

6. START FIRST TEST
   -----------------
   - Create two prompt variants
   - Call create_variant_ab_test()
   - Monitor progress via admin dashboard
   - Let Thompson Sampling find the winner
"""
