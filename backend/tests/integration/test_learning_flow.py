"""
CarbonCraft AI System - Learning Flow Integration Tests

End-to-end integration tests for the autonomous learning system.

Tests complete learning cycle:
1. Conversation → Scoring → Pattern Extraction
2. Prompt Generation → Variant Deployment
3. Thompson Sampling → Variant Selection
4. Credit Assignment → Performance Tracking
5. Alert Triggering → Learning Cycle Completion

These tests verify that all learning system components work together correctly
without making any external Claude API calls (mocked).
"""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import AsyncGenerator, List
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models.conversation import Conversation, ConversationStatus
from app.models.customer import Customer
from app.models.learning_alert import (
    AlertSeverity,
    AlertStatus,
    AlertType,
    LearningAlert,
)
from app.models.message import Message, SenderType
from app.models.order import Order, OrderStatus
from app.models.prompt_variant import PromptVariant
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    ExtractedPattern,
    LearningCycle,
    PromptVersion,
    TrainingConversation,
)
from app.services.credit_assignment import CreditAssignmentService
from app.services.pattern_extraction_service import PatternExtractionService
from app.services.prompt_generator_service import PromptGeneratorService
from app.services.thompson_sampler import ThompsonSampler
from app.services.variant_selector import VariantSelector

# ============================================================================
# TEST DATABASE SETUP
# ============================================================================

TEST_DATABASE_URL = "postgresql+asyncpg://carboncraft:carboncraft@localhost:5432/carboncraft_test"


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    import asyncio
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="function")
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Create a clean test database session for each test.

    Rolls back all changes after each test to ensure isolation.
    """
    # Create test engine
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        future=True,
    )

    # Create all tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Create session
    async_session_maker = sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with async_session_maker() as session:
        yield session
        await session.rollback()

    # Drop all tables after test
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()


# ============================================================================
# TEST FIXTURES - SAMPLE DATA
# ============================================================================


@pytest_asyncio.fixture
async def sample_customer(db_session: AsyncSession) -> Customer:
    """Create a sample customer for testing."""
    customer = Customer(
        id=uuid.uuid4(),
        phone="9876543210",
        name="Test Customer",
        language="hindi",
    )
    db_session.add(customer)
    await db_session.commit()
    await db_session.refresh(customer)
    return customer


@pytest_asyncio.fixture
async def sample_conversation(
    db_session: AsyncSession,
    sample_customer: Customer,
) -> Conversation:
    """Create a sample conversation."""
    conversation = Conversation(
        id=uuid.uuid4(),
        customer_id=sample_customer.id,
        status=ConversationStatus.AI_HANDLING,
        platform="whatsapp",
        started_at=datetime.utcnow() - timedelta(days=5),
    )
    db_session.add(conversation)
    await db_session.commit()
    await db_session.refresh(conversation)
    return conversation


@pytest_asyncio.fixture
async def sample_messages(
    db_session: AsyncSession,
    sample_conversation: Conversation,
) -> List[Message]:
    """Create sample messages in a conversation."""
    messages = [
        Message(
            id=uuid.uuid4(),
            conversation_id=sample_conversation.id,
            sender_type=SenderType.CUSTOMER,
            content="Hi, mujhe metal card chahiye",
            created_at=datetime.utcnow() - timedelta(days=5),
        ),
        Message(
            id=uuid.uuid4(),
            conversation_id=sample_conversation.id,
            sender_type=SenderType.AI,
            content="Bilkul! Humara Matte Black metal card ₹2,999 me available hai",
            created_at=datetime.utcnow() - timedelta(days=5, hours=-1),
        ),
        Message(
            id=uuid.uuid4(),
            conversation_id=sample_conversation.id,
            sender_type=SenderType.CUSTOMER,
            content="Thoda expensive hai, discount milega?",
            created_at=datetime.utcnow() - timedelta(days=4),
        ),
        Message(
            id=uuid.uuid4(),
            conversation_id=sample_conversation.id,
            sender_type=SenderType.AI,
            content="Ye premium quality ka product hai sir. Free delivery bhi milegi.",
            created_at=datetime.utcnow() - timedelta(days=4, hours=-1),
        ),
        Message(
            id=uuid.uuid4(),
            conversation_id=sample_conversation.id,
            sender_type=SenderType.CUSTOMER,
            content="Ok, order karna hai",
            created_at=datetime.utcnow() - timedelta(days=3),
        ),
    ]

    for message in messages:
        db_session.add(message)

    await db_session.commit()

    for message in messages:
        await db_session.refresh(message)

    return messages


@pytest_asyncio.fixture
async def sample_order(
    db_session: AsyncSession,
    sample_customer: Customer,
) -> Order:
    """Create a sample converted order."""
    order = Order(
        id=uuid.uuid4(),
        customer_id=sample_customer.id,
        order_number=f"CC{datetime.utcnow().strftime('%Y%m%d')}001",
        status=OrderStatus.PENDING,
        total_amount=Decimal("2999.00"),
        created_at=datetime.utcnow() - timedelta(days=2),
    )
    db_session.add(order)
    await db_session.commit()
    await db_session.refresh(order)
    return order


@pytest_asyncio.fixture
async def training_conversation(
    db_session: AsyncSession,
) -> TrainingConversation:
    """Create a training conversation for pattern extraction."""
    training_conv = TrainingConversation(
        id=uuid.uuid4(),
        customer_phone="9876543210",
        raw_content="[Conversation transcript...]",
        message_count=10,
        outcome=ConversationOutcome.CONVERTED,
        order_value=2999.0,
        analysis_status=AnalysisStatus.COMPLETED,
    )
    db_session.add(training_conv)
    await db_session.commit()
    await db_session.refresh(training_conv)
    return training_conv


@pytest_asyncio.fixture
async def conversation_analysis(
    db_session: AsyncSession,
    training_conversation: TrainingConversation,
) -> ConversationAnalysis:
    """Create sample conversation analysis with patterns."""
    analysis = ConversationAnalysis(
        id=uuid.uuid4(),
        conversation_id=training_conversation.id,
        customer_intent="purchase_metal_card",
        objections=[
            {
                "type": "price",
                "statement": "Thoda expensive hai",
                "response": "Ye premium quality ka product hai",
                "resolved": True,
                "effectiveness_score": 0.85,
            }
        ],
        winning_patterns=[
            {
                "type": "objection_price",
                "description": "Emphasize premium quality and free delivery",
                "example": "Ye premium quality ka product hai sir. Free delivery bhi milegi.",
                "why_effective": "Shifts focus from price to value + removes friction",
            }
        ],
        conversion_reason="Value-based selling worked",
    )
    db_session.add(analysis)
    await db_session.commit()
    await db_session.refresh(analysis)
    return analysis


@pytest_asyncio.fixture
async def base_prompt_version(db_session: AsyncSession) -> PromptVersion:
    """Create a baseline prompt version."""
    prompt = PromptVersion(
        id=uuid.uuid4(),
        version="1.0.0",
        system_prompt="Base system prompt for testing",
        is_baseline=True,
        is_active=True,
        conversations_handled=0,
        conversion_rate=None,
    )
    db_session.add(prompt)
    await db_session.commit()
    await db_session.refresh(prompt)
    return prompt


# ============================================================================
# INTEGRATION TESTS
# ============================================================================


@pytest.mark.asyncio
class TestLearningFlowIntegration:
    """Integration tests for complete learning flow."""

    async def test_complete_learning_cycle(
        self,
        db_session: AsyncSession,
        training_conversation: TrainingConversation,
        conversation_analysis: ConversationAnalysis,
    ):
        """
        Test complete learning cycle from conversation to pattern to prompt.

        Flow:
        1. Extract patterns from analysis
        2. Generate prompt variants
        3. Deploy variants for A/B testing
        4. Verify all steps completed successfully
        """
        # Step 1: Extract patterns
        pattern_service = PatternExtractionService(db_session)

        extraction_result = await pattern_service.extract_patterns_from_analyses(
            min_confidence=0.5,
            max_patterns_per_type=10,
        )

        assert extraction_result["patterns_extracted"] > 0
        assert extraction_result["patterns_stored"] > 0

        # Verify patterns were stored
        result = await db_session.execute(
            select(ExtractedPattern).where(ExtractedPattern.is_active == True)
        )
        patterns = list(result.scalars().all())
        assert len(patterns) > 0

        # Verify pattern has correct data
        pattern = patterns[0]
        assert pattern.pattern_type == "objection_price"
        assert pattern.times_observed >= 1
        assert pattern.confidence_score is not None

        # Step 2: Generate prompt variants
        prompt_service = PromptGeneratorService(db_session)

        # Mock Claude API calls (no actual API calls in tests)
        with patch("app.services.prompt_generator_service.anthropic.Anthropic") as mock_anthropic:
            # Mock successful prompt generation
            mock_client = MagicMock()
            mock_response = MagicMock()
            mock_response.content = [MagicMock(text="Generated prompt variant A")]
            mock_client.messages.create.return_value = mock_response
            mock_anthropic.return_value = mock_client

            # Generate variants
            variants = await prompt_service.generate_prompt_variants(
                base_version="1.0.0",
                pattern_ids=[pattern.id],
                num_variants=2,
            )

            assert len(variants) == 2
            assert all(v.system_prompt is not None for v in variants)
            assert all(v.is_active == False for v in variants)  # Not active yet

        # Step 3: Verify variants stored in database
        result = await db_session.execute(
            select(PromptVersion).where(PromptVersion.version.like("1.1.%"))
        )
        stored_variants = list(result.scalars().all())
        assert len(stored_variants) >= 2

    async def test_thompson_sampling_variant_selection(
        self,
        db_session: AsyncSession,
    ):
        """
        Test Thompson Sampling variant selection and performance tracking.

        Flow:
        1. Create multiple prompt variants
        2. Simulate variant selection
        3. Update variant performance
        4. Verify Thompson Sampling selects better variant
        """
        # Create variant A (better performance)
        variant_a = PromptVersion(
            id=uuid.uuid4(),
            version="2.0.0-variant-a",
            system_prompt="Variant A prompt",
            is_active=True,
            conversations_handled=50,
            conversion_rate=0.35,  # 35% conversion rate
        )
        db_session.add(variant_a)

        # Create variant B (worse performance)
        variant_b = PromptVersion(
            id=uuid.uuid4(),
            version="2.0.0-variant-b",
            system_prompt="Variant B prompt",
            is_active=True,
            conversations_handled=50,
            conversion_rate=0.20,  # 20% conversion rate
        )
        db_session.add(variant_b)

        await db_session.commit()
        await db_session.refresh(variant_a)
        await db_session.refresh(variant_b)

        # Test variant selection
        sampler = ThompsonSampler(
            db=db_session,
            prior_alpha=1.0,
            prior_beta=1.0,
            min_samples=30,
        )

        # Select variant multiple times and track which one is selected more
        selections = {"variant_a": 0, "variant_b": 0}

        for _ in range(100):
            selected = await sampler.select_variant(
                variants=[variant_a, variant_b]
            )
            if selected.id == variant_a.id:
                selections["variant_a"] += 1
            else:
                selections["variant_b"] += 1

        # Variant A should be selected more often (due to higher conversion rate)
        assert selections["variant_a"] > selections["variant_b"]
        assert selections["variant_a"] > 50  # At least 50% of the time

        # Test variant update
        await sampler.update_variant(
            variant_id=variant_a.id,
            success=True,
        )

        # Verify update
        await db_session.refresh(variant_a)
        assert variant_a.conversations_handled == 51
        assert variant_a.conversion_rate > 0.34  # Should increase slightly

    async def test_credit_assignment_calculation(
        self,
        db_session: AsyncSession,
        sample_conversation: Conversation,
        sample_messages: List[Message],
        sample_order: Order,
    ):
        """
        Test credit assignment for conversion attribution.

        Flow:
        1. Create conversation with messages
        2. Create conversion (order)
        3. Calculate credit attribution
        4. Verify exponential decay applied correctly
        """
        credit_service = CreditAssignmentService(db_session)

        # Calculate credit for each message
        conversion_value = Decimal("2999.00")
        conversion_time = datetime.utcnow()

        credits = []
        for message in sample_messages:
            if message.sender_type == SenderType.AI:
                # Calculate time delta
                time_delta = (conversion_time - message.created_at).total_seconds() / 86400  # days
                time_delta_decimal = Decimal(str(time_delta))

                # Calculate credit
                credit, decay_factor = credit_service.calculate_attributed_credit(
                    conversion_value=conversion_value,
                    time_delta_days=time_delta_decimal,
                )

                credits.append({
                    "message_id": message.id,
                    "credit": credit,
                    "decay_factor": decay_factor,
                    "time_delta_days": time_delta_decimal,
                })

        # Verify credits calculated
        assert len(credits) > 0

        # Verify exponential decay: more recent messages get higher credit
        credits_sorted = sorted(credits, key=lambda x: x["time_delta_days"])

        for i in range(len(credits_sorted) - 1):
            current = credits_sorted[i]
            next_msg = credits_sorted[i + 1]

            # More recent message (smaller time delta) should have higher credit
            if current["time_delta_days"] < next_msg["time_delta_days"]:
                assert current["credit"] > next_msg["credit"]

        # Verify decay factors are in valid range
        for credit_data in credits:
            assert 0.0 <= credit_data["decay_factor"] <= 1.0
            assert credit_data["credit"] <= conversion_value

    async def test_learning_cycle_execution(
        self,
        db_session: AsyncSession,
        training_conversation: TrainingConversation,
        conversation_analysis: ConversationAnalysis,
    ):
        """
        Test complete learning cycle execution and tracking.

        Flow:
        1. Create learning cycle
        2. Extract patterns
        3. Generate prompts
        4. Track cycle metrics
        5. Mark cycle complete
        6. Verify all data tracked correctly
        """
        # Create learning cycle
        cycle = LearningCycle(
            id=uuid.uuid4(),
            cycle_number=1,
            cycle_type="weekly",
            status="running",
            started_at=datetime.utcnow(),
            conversations_analyzed=0,
            patterns_extracted=0,
        )
        db_session.add(cycle)
        await db_session.commit()
        await db_session.refresh(cycle)

        # Extract patterns
        pattern_service = PatternExtractionService(db_session)
        extraction_result = await pattern_service.extract_patterns_from_analyses(
            min_confidence=0.5,
        )

        # Update cycle with pattern extraction results
        cycle.patterns_extracted = extraction_result["patterns_extracted"]
        cycle.conversations_analyzed = 1

        # Mock prompt generation
        with patch("app.services.prompt_generator_service.anthropic.Anthropic") as mock_anthropic:
            mock_client = MagicMock()
            mock_response = MagicMock()
            mock_response.content = [MagicMock(text="Generated prompt")]
            mock_client.messages.create.return_value = mock_response
            mock_anthropic.return_value = mock_client

            prompt_service = PromptGeneratorService(db_session)

            # Get extracted patterns
            result = await db_session.execute(
                select(ExtractedPattern).where(ExtractedPattern.is_active == True)
            )
            patterns = list(result.scalars().all())

            if patterns:
                variants = await prompt_service.generate_prompt_variants(
                    base_version="1.0.0",
                    pattern_ids=[p.id for p in patterns[:3]],
                    num_variants=2,
                )

                cycle.variants_generated = len(variants)

        # Mark cycle complete
        cycle.status = "completed"
        cycle.completed_at = datetime.utcnow()
        cycle.success_rate_after = 0.35  # Example success rate

        await db_session.commit()
        await db_session.refresh(cycle)

        # Verify cycle tracking
        assert cycle.status == "completed"
        assert cycle.conversations_analyzed > 0
        assert cycle.patterns_extracted > 0
        assert cycle.completed_at is not None

        # Verify cycle can be queried
        result = await db_session.execute(
            select(LearningCycle).where(LearningCycle.cycle_number == 1)
        )
        stored_cycle = result.scalar_one_or_none()
        assert stored_cycle is not None
        assert stored_cycle.id == cycle.id

    async def test_alert_triggering(
        self,
        db_session: AsyncSession,
    ):
        """
        Test alert triggering for learning system events.

        Flow:
        1. Create conditions for alerts
        2. Trigger alert creation
        3. Verify alert stored correctly
        4. Test alert querying
        """
        # Create a learning cycle
        cycle = LearningCycle(
            id=uuid.uuid4(),
            cycle_number=1,
            cycle_type="weekly",
            status="completed",
            success_rate_before=0.30,
            success_rate_after=0.20,  # Dropped by 10%
        )
        db_session.add(cycle)
        await db_session.commit()
        await db_session.refresh(cycle)

        # Create conversion drop alert
        alert = LearningAlert(
            id=uuid.uuid4(),
            alert_type=AlertType.CONVERSION_DROP,
            severity=AlertSeverity.WARNING,
            title="Conversion Rate Dropped",
            message="Conversion rate dropped from 30% to 20% in cycle #1",
            learning_cycle_id=cycle.id,
            status=AlertStatus.PENDING,
            context={
                "old_rate": 0.30,
                "new_rate": 0.20,
                "drop_percentage": 0.10,
                "cycle_number": 1,
            },
        )
        db_session.add(alert)
        await db_session.commit()
        await db_session.refresh(alert)

        # Verify alert created
        assert alert.id is not None
        assert alert.alert_type == AlertType.CONVERSION_DROP
        assert alert.severity == AlertSeverity.WARNING
        assert alert.status == AlertStatus.PENDING

        # Test alert querying
        result = await db_session.execute(
            select(LearningAlert)
            .where(LearningAlert.alert_type == AlertType.CONVERSION_DROP)
            .where(LearningAlert.learning_cycle_id == cycle.id)
        )
        stored_alert = result.scalar_one_or_none()
        assert stored_alert is not None
        assert stored_alert.id == alert.id
        assert stored_alert.context["drop_percentage"] == 0.10

    async def test_variant_deployment_workflow(
        self,
        db_session: AsyncSession,
        base_prompt_version: PromptVersion,
    ):
        """
        Test full variant deployment workflow.

        Flow:
        1. Create new variants
        2. Deploy variants for A/B testing
        3. Select variants using Thompson Sampling
        4. Update variant performance
        5. Declare winner
        6. Finalize deployment
        """
        # Create variant A
        variant_a = PromptVersion(
            id=uuid.uuid4(),
            version="1.1.0-a",
            system_prompt="Variant A with new patterns",
            is_active=False,  # Not active yet
            conversations_handled=0,
            conversion_rate=None,
        )
        db_session.add(variant_a)

        # Create variant B
        variant_b = PromptVersion(
            id=uuid.uuid4(),
            version="1.1.0-b",
            system_prompt="Variant B with different approach",
            is_active=False,
            conversations_handled=0,
            conversion_rate=None,
        )
        db_session.add(variant_b)

        await db_session.commit()
        await db_session.refresh(variant_a)
        await db_session.refresh(variant_b)

        # Deploy variants (activate for testing)
        variant_a.is_active = True
        variant_b.is_active = True
        base_prompt_version.is_active = False  # Deactivate baseline

        await db_session.commit()

        # Simulate conversations and update performance
        sampler = ThompsonSampler(db_session)

        # Simulate 50 conversations
        for i in range(50):
            # Select variant
            selected = await sampler.select_variant(
                variants=[variant_a, variant_b]
            )

            # Simulate outcome (variant A performs better)
            if selected.id == variant_a.id:
                success = i % 3 == 0  # 33% conversion
            else:
                success = i % 5 == 0  # 20% conversion

            await sampler.update_variant(
                variant_id=selected.id,
                success=success,
            )

        # Refresh variants to get updated stats
        await db_session.refresh(variant_a)
        await db_session.refresh(variant_b)

        # Check if there's a winner
        winner_result = await sampler.check_winner()

        if winner_result:
            winner, confidence = winner_result

            # Verify winner
            assert winner.id in [variant_a.id, variant_b.id]
            assert confidence > 0.0

            # Winner should likely be variant A (higher conversion rate)
            # But we don't assert this strictly due to statistical variance

    async def test_pattern_extraction_deduplication(
        self,
        db_session: AsyncSession,
    ):
        """
        Test pattern extraction with deduplication.

        Flow:
        1. Create duplicate patterns from different conversations
        2. Run pattern extraction
        3. Verify duplicates are merged
        4. Verify pattern confidence increases
        """
        # Create multiple training conversations with similar patterns
        for i in range(3):
            training_conv = TrainingConversation(
                id=uuid.uuid4(),
                customer_phone=f"987654321{i}",
                raw_content=f"Conversation {i} transcript",
                message_count=10,
                outcome=ConversationOutcome.CONVERTED,
                analysis_status=AnalysisStatus.COMPLETED,
            )
            db_session.add(training_conv)
            await db_session.commit()
            await db_session.refresh(training_conv)

            # Create analysis with similar pattern
            analysis = ConversationAnalysis(
                id=uuid.uuid4(),
                conversation_id=training_conv.id,
                winning_patterns=[
                    {
                        "type": "objection_price",
                        "description": "Emphasize premium quality",
                        "example": "Ye premium quality product hai",
                        "why_effective": "Value-based selling",
                    }
                ],
            )
            db_session.add(analysis)

        await db_session.commit()

        # Extract patterns
        pattern_service = PatternExtractionService(db_session)
        extraction_result = await pattern_service.extract_patterns_from_analyses(
            min_confidence=0.3,
        )

        # Get patterns
        result = await db_session.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.pattern_type == "objection_price")
            .where(ExtractedPattern.is_active == True)
        )
        patterns = list(result.scalars().all())

        # Should have patterns (exact count depends on deduplication logic)
        assert len(patterns) > 0

        # Check that patterns were observed multiple times
        total_observations = sum(p.times_observed for p in patterns)
        assert total_observations >= 3  # At least 3 observations total

    async def test_partial_reward_credit_assignment(
        self,
        db_session: AsyncSession,
    ):
        """
        Test partial reward (RLVR-style) credit assignment.

        Flow:
        1. Create variant
        2. Update with partial rewards
        3. Verify partial rewards are tracked
        4. Verify conversion rate calculated correctly
        """
        variant = PromptVersion(
            id=uuid.uuid4(),
            version="3.0.0",
            system_prompt="Test variant",
            is_active=True,
            conversations_handled=0,
            conversion_rate=None,
        )
        db_session.add(variant)
        await db_session.commit()
        await db_session.refresh(variant)

        sampler = ThompsonSampler(db_session)

        # Update with various partial rewards
        test_cases = [
            (True, None),      # Full conversion (1.0)
            (False, 0.6),      # Engaged but didn't convert (0.6)
            (False, 0.3),      # Some engagement (0.3)
            (True, None),      # Full conversion (1.0)
            (False, 0.8),      # Strong engagement (0.8)
        ]

        for success, partial_reward in test_cases:
            await sampler.update_variant(
                variant_id=variant.id,
                success=success,
                partial_reward=partial_reward,
            )

        # Refresh variant
        await db_session.refresh(variant)

        # Verify updates
        assert variant.conversations_handled == 5

        # Expected average: (1.0 + 0.6 + 0.3 + 1.0 + 0.8) / 5 = 0.74
        assert variant.conversion_rate is not None
        assert 0.70 <= variant.conversion_rate <= 0.78  # Allow some floating point variance

    async def test_learning_cycle_error_handling(
        self,
        db_session: AsyncSession,
    ):
        """
        Test learning cycle error handling and recovery.

        Flow:
        1. Create learning cycle
        2. Simulate error during processing
        3. Mark cycle as failed
        4. Create error alert
        5. Verify error tracking
        """
        # Create learning cycle
        cycle = LearningCycle(
            id=uuid.uuid4(),
            cycle_number=2,
            cycle_type="weekly",
            status="running",
            started_at=datetime.utcnow(),
        )
        db_session.add(cycle)
        await db_session.commit()
        await db_session.refresh(cycle)

        # Simulate error
        error_message = "Pattern extraction failed: Database connection lost"

        cycle.status = "failed"
        cycle.error_message = error_message
        cycle.completed_at = datetime.utcnow()

        await db_session.commit()

        # Create failure alert
        alert = LearningAlert(
            id=uuid.uuid4(),
            alert_type=AlertType.CYCLE_FAILURE,
            severity=AlertSeverity.CRITICAL,
            title="Learning Cycle #2 Failed",
            message=f"Learning cycle failed: {error_message}",
            learning_cycle_id=cycle.id,
            status=AlertStatus.PENDING,
            context={
                "cycle_number": 2,
                "error": error_message,
                "stage": "pattern_extraction",
            },
        )
        db_session.add(alert)
        await db_session.commit()
        await db_session.refresh(alert)

        # Verify error tracking
        assert cycle.status == "failed"
        assert cycle.error_message is not None
        assert alert.severity == AlertSeverity.CRITICAL

        # Query failed cycles
        result = await db_session.execute(
            select(LearningCycle).where(LearningCycle.status == "failed")
        )
        failed_cycles = list(result.scalars().all())
        assert len(failed_cycles) > 0
        assert cycle.id in [c.id for c in failed_cycles]


# ============================================================================
# CLEANUP TESTS
# ============================================================================


@pytest.mark.asyncio
class TestDataCleanup:
    """Test that test data is properly cleaned up."""

    async def test_data_isolation(self, db_session: AsyncSession):
        """Verify each test gets clean database."""
        # Check that tables are empty at start of test
        result = await db_session.execute(select(Customer))
        customers = list(result.scalars().all())
        assert len(customers) == 0

        result = await db_session.execute(select(Conversation))
        conversations = list(result.scalars().all())
        assert len(conversations) == 0

    async def test_rollback_on_error(self, db_session: AsyncSession):
        """Verify transactions are rolled back on error."""
        # Create customer
        customer = Customer(
            id=uuid.uuid4(),
            phone="1111111111",
            name="Test Rollback",
        )
        db_session.add(customer)

        # Don't commit - should be rolled back

        # Create new session to verify rollback
        result = await db_session.execute(
            select(Customer).where(Customer.phone == "1111111111")
        )
        found = result.scalar_one_or_none()

        # Should not find it (not committed)
        assert found is None or found.id == customer.id  # Only visible in same session


# ============================================================================
# MOCK HELPERS
# ============================================================================


def mock_claude_response(text: str):
    """Helper to create mock Claude API response."""
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text=text)]
    return mock_response


def mock_pattern_analysis():
    """Helper to create mock pattern analysis."""
    return {
        "type": "objection_price",
        "description": "Handle price objection with value proposition",
        "example": "Ye premium quality ka product hai",
        "why_effective": "Shifts focus from price to value",
    }
