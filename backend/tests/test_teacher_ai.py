"""
Comprehensive Test Suite for Teacher AI Components

Tests the Teacher-Student AI learning system including:
- Pattern extraction from conversations
- Pattern consolidation and deduplication
- Prompt generation and optimization
- Learning cycle execution
- Think Mode analysis
- Cost tracking and optimization

Run with: pytest tests/test_teacher_ai.py -v
"""

import json
import uuid
from datetime import datetime, timedelta
from typing import Dict, List
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    ExtractedPattern,
    LearningCycle,
    PromptVersion,
    TrainingConversation,
)
from app.services.teacher_service import TeacherService


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture(scope="session")
def test_db_engine():
    """Create test database engine."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False
    )
    return engine


@pytest_asyncio.fixture
async def db_session(test_db_engine):
    """Create fresh database session for each test."""
    # Create tables
    async with test_db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Create session
    async_session = sessionmaker(
        test_db_engine, class_=AsyncSession, expire_on_commit=False
    )

    async with async_session() as session:
        yield session

    # Drop tables after test
    async with test_db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
def sample_whatsapp_conversation() -> str:
    """Sample WhatsApp conversation export."""
    return """[12/15/24, 10:30:45 AM] Customer: Hi, metal card mein interested hoon
[12/15/24, 10:31:12 AM] CarbonCraft: Hello! Thank you for your interest 😊
Hum aapka plastic debit/credit card ko premium metal card mein convert karte hain.
Kaun sa card convert karna hai?
[12/15/24, 10:32:00 AM] Customer: HDFC credit card hai. Kitna cost hoga?
[12/15/24, 10:32:30 AM] CarbonCraft: Perfect! HDFC card ke liye humara most popular Matte Black Metal Card hai - ₹2,999 only
Features:
✅ Premium stainless steel
✅ Lifetime durability
✅ Scratch-proof matte finish
✅ Free delivery
Interest hai?
[12/15/24, 10:33:15 AM] Customer: Thoda expensive lag raha hai
[12/15/24, 10:34:00 AM] CarbonCraft: Main samajh sakta hoon! Par dekhiye:
- Plastic cards har 2-3 saal mein kharab ho jate hain
- Metal card lifetime chalega - no replacement needed
- Premium feel aur status symbol
- Total 1000+ customers ne already order kiya hai

Agar budget concern hai, toh hum ₹1,000 advance mein start kar sakte hain. Baaki delivery se pehle. Comfortable?
[12/15/24, 10:35:30 AM] Customer: Okay sounds good. Kaise proceed karun?
[12/15/24, 10:36:00 AM] CarbonCraft: Great! Simple process hai:
1. ₹1,000 advance payment (UPI/Paytm/PhonePe)
2. Card ki front photo bhejiye (CVV hide karke)
3. Hum design confirm karenge
4. Production start - 7-10 days delivery

Payment details bhej raha hoon. Ready?
[12/15/24, 10:37:00 AM] Customer: Yes, send details
[12/15/24, 10:37:30 AM] CarbonCraft: Perfect!
UPI: carboncraft@paytm
Amount: ₹1,000
Reference: HDFC-METAL

Payment ke baad screenshot bhejna. Thanks! 🙏"""


@pytest.fixture
def sample_analysis_response() -> Dict:
    """Sample Teacher AI analysis response."""
    return {
        "customer_profile": {
            "intent": "purchase",
            "budget_mentioned": "₹2,999",
            "budget_flexibility": "medium",
            "urgency": "medium",
            "language": "hinglish",
            "style": "casual"
        },
        "journey": {
            "stages": ["inquiry", "interest", "objection", "negotiation", "closing"],
            "touchpoints": 8,
            "days_to_outcome": 0
        },
        "objections": [
            {
                "type": "price",
                "customer_said": "Thoda expensive lag raha hai",
                "response_given": "Main samajh sakta hoon! Par dekhiye: - Plastic cards har 2-3 saal mein kharab ho jate hain - Metal card lifetime chalega",
                "resolved": True,
                "effectiveness": 8,
                "better_response": None
            }
        ],
        "patterns": {
            "winning": [
                {
                    "type": "price_reveal",
                    "description": "Direct price with features list",
                    "example": {
                        "customer": "Kitna cost hoga?",
                        "business": "Perfect! HDFC card ke liye humara most popular Matte Black Metal Card hai - ₹2,999 only"
                    },
                    "why_effective": "Immediate transparency with value proposition"
                },
                {
                    "type": "objection_handling",
                    "description": "Acknowledge concern then reframe value",
                    "example": {
                        "customer": "Thoda expensive lag raha hai",
                        "business": "Main samajh sakta hoon! Par dekhiye: Plastic cards har 2-3 saal mein kharab ho jate hain"
                    },
                    "why_effective": "Empathy + long-term value calculation"
                }
            ],
            "losing": []
        },
        "training_recommendations": [
            {
                "trigger": "customer mentions price concern",
                "response": "acknowledge + reframe as long-term investment",
                "reasoning": "reduces friction, builds trust"
            }
        ],
        "scores": {
            "price_sensitivity": 0.6,
            "urgency": 0.5,
            "trust": 0.8,
            "engagement": 0.9,
            "handling_quality": 0.85
        },
        "outcome_analysis": {
            "outcome": "converted",
            "order_value": 2999,
            "conversion_reason": "Good objection handling + flexible payment",
            "turning_point": "Advance payment offer reduced friction",
            "missed_opportunities": []
        }
    }


@pytest.fixture
def sample_patterns() -> List[Dict]:
    """Sample extracted patterns for consolidation."""
    return [
        {
            "type": "greeting",
            "description": "Friendly Hindi greeting with value prop",
            "example": {"customer": "Hi", "business": "Hello! Hum aapka card metal mein convert karte hain"},
            "why_effective": "Establishes tone and sets expectations",
            "source_id": str(uuid.uuid4())
        },
        {
            "type": "price_reveal",
            "description": "Direct price with feature list",
            "example": {"customer": "Kitna cost?", "business": "₹2,999 with premium features"},
            "why_effective": "Transparency builds trust",
            "source_id": str(uuid.uuid4())
        }
    ]


@pytest.fixture
def sample_consolidation_response() -> Dict:
    """Sample pattern consolidation response."""
    return {
        "new_patterns": [
            {
                "type": "objection_handling",
                "name": "Price objection with lifetime value",
                "description": "Reframe price as long-term investment",
                "trigger_phrases": ["expensive", "costly", "zyada hai"],
                "recommended_response": "Main samajh sakta hoon! Par metal card lifetime chalega - plastic toh har 2-3 saal replace karna padta hai",
                "confidence": 0.85,
                "source_count": 5
            }
        ],
        "reinforced_patterns": [],
        "deprecated_patterns": [],
        "merged_patterns": []
    }


@pytest.fixture
def sample_prompt_optimization_response() -> Dict:
    """Sample prompt optimization response."""
    return {
        "should_update": True,
        "update_reasoning": "New objection handling patterns identified, need to incorporate price reframing strategy",
        "change_type": "minor",
        "changes_summary": "Added price objection handling with lifetime value reframe",
        "new_system_prompt": """You are CarbonCraft's AI Sales Assistant.

## PRICE OBJECTION HANDLING
When customer says price is high:
1. Acknowledge: "Main samajh sakta hoon!"
2. Reframe: Compare to plastic card replacement cycle
3. Social proof: "1000+ customers already ordered"

## RESPONSE STYLE
- Language: Hinglish (40% English, 40% Hindi, 20% mix)
- Tone: Friendly, patient, not pushy
- Always end with question or next step""",
        "new_knowledge_additions": [
            "Price objection → Lifetime value comparison",
            "Flexible payment reduces friction"
        ],
        "expected_improvements": [
            "Better price objection handling",
            "Higher conversion rate on premium products"
        ]
    }


@pytest.fixture
def mock_anthropic_client():
    """Mock Anthropic client."""
    client = MagicMock()
    client.reset_cost_tracking = MagicMock()
    client.get_cost_summary = MagicMock(return_value={
        "total_input_tokens": 5000,
        "total_output_tokens": 1000,
        "total_cost_usd": 0.05
    })
    return client


@pytest.fixture
def mock_whatsapp_parser():
    """Mock WhatsApp parser."""
    parser = MagicMock()

    # Mock parsed data
    parsed_data = MagicMock()
    parsed_data.customer_phone = "8149804558"
    parsed_data.total_messages = 10
    parsed_data.customer_messages = 5
    parsed_data.business_messages = 5
    parsed_data.first_message = datetime.now() - timedelta(hours=2)
    parsed_data.last_message = datetime.now()
    parsed_data.duration_days = 0
    parsed_data.get_summary_for_compression = MagicMock(return_value="Compressed summary")
    parsed_data.get_conversation_text = MagicMock(return_value="Full conversation text")

    parser.parse_content = MagicMock(return_value=parsed_data)

    return parser


# ============================================================================
# PATTERN EXTRACTION TESTS
# ============================================================================

@pytest.mark.asyncio
class TestPatternExtraction:
    """Test pattern extraction from conversation analyses."""

    async def test_extract_winning_patterns(self, db_session: AsyncSession, sample_analysis_response):
        """Test extraction of winning patterns from analysis."""
        # Create training conversation
        conv = TrainingConversation(
            customer_phone="8149804558",
            import_batch_id=uuid.uuid4(),
            raw_content="test content",
            message_count=10,
            outcome=ConversationOutcome.CONVERTED,
            analysis_status=AnalysisStatus.COMPLETED
        )
        db_session.add(conv)
        await db_session.commit()

        # Create analysis with winning patterns
        analysis = ConversationAnalysis(
            conversation_id=conv.id,
            winning_patterns=sample_analysis_response["patterns"]["winning"],
            handling_quality=0.85
        )
        db_session.add(analysis)
        await db_session.commit()

        # Create teacher service
        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(return_value={
                "parsed_content": {
                    "new_patterns": [
                        {
                            "type": "price_reveal",
                            "name": "Direct price with features",
                            "description": "Transparent pricing with immediate value",
                            "trigger_phrases": ["kitna", "cost", "price"],
                            "recommended_response": "₹2,999 with premium features",
                            "confidence": 0.8,
                            "source_count": 1
                        }
                    ],
                    "reinforced_patterns": [],
                    "deprecated_patterns": [],
                    "merged_patterns": []
                }
            })
            mock_client_class.return_value = mock_client

            service = TeacherService(db_session)
            count = await service.extract_patterns_from_analyses(min_confidence=0.6)

        assert count == 1

        # Verify pattern was created
        result = await db_session.execute(select(ExtractedPattern))
        patterns = list(result.scalars().all())
        assert len(patterns) == 1
        assert patterns[0].pattern_type == "price_reveal"
        assert patterns[0].is_active is True
        assert patterns[0].success_rate == 0.8

    async def test_pattern_deduplication(self, db_session: AsyncSession):
        """Test that duplicate patterns are properly merged."""
        # Create existing pattern
        existing = ExtractedPattern(
            pattern_type="greeting",
            pattern_name="Hindi greeting",
            description="Friendly greeting in Hindi",
            trigger_phrases=["hi", "hello"],
            times_observed=5,
            success_rate=0.7
        )
        db_session.add(existing)
        await db_session.commit()

        # Create analysis with similar pattern
        conv = TrainingConversation(
            customer_phone="8149804558",
            import_batch_id=uuid.uuid4(),
            raw_content="test",
            message_count=5,
            analysis_status=AnalysisStatus.COMPLETED
        )
        db_session.add(conv)
        await db_session.commit()

        analysis = ConversationAnalysis(
            conversation_id=conv.id,
            winning_patterns=[{
                "type": "greeting",
                "description": "Friendly Hindi greeting",
                "example": {"customer": "hi", "business": "hello"},
                "why_effective": "Sets friendly tone"
            }]
        )
        db_session.add(analysis)
        await db_session.commit()

        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(return_value={
                "parsed_content": {
                    "new_patterns": [],
                    "reinforced_patterns": [{
                        "pattern_id": str(existing.id),
                        "additional_evidence": "Seen again in new conversation",
                        "confidence_boost": 0.05
                    }],
                    "deprecated_patterns": [],
                    "merged_patterns": []
                }
            })
            mock_client_class.return_value = mock_client

            service = TeacherService(db_session)
            await service.extract_patterns_from_analyses()

        # Verify pattern was reinforced, not duplicated
        result = await db_session.execute(select(ExtractedPattern).where(ExtractedPattern.is_active == True))
        patterns = list(result.scalars().all())
        assert len(patterns) == 1
        assert patterns[0].times_observed == 6
        assert patterns[0].success_rate == 0.75  # 0.7 + 0.05

    async def test_pattern_confidence_filtering(self, db_session: AsyncSession):
        """Test that low confidence patterns are filtered out."""
        conv = TrainingConversation(
            customer_phone="8149804558",
            import_batch_id=uuid.uuid4(),
            raw_content="test",
            message_count=3,
            analysis_status=AnalysisStatus.COMPLETED
        )
        db_session.add(conv)
        await db_session.commit()

        analysis = ConversationAnalysis(
            conversation_id=conv.id,
            winning_patterns=[{"type": "test", "description": "test pattern"}]
        )
        db_session.add(analysis)
        await db_session.commit()

        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(return_value={
                "parsed_content": {
                    "new_patterns": [
                        {
                            "type": "low_confidence",
                            "name": "Uncertain pattern",
                            "description": "Not enough data",
                            "trigger_phrases": ["maybe"],
                            "recommended_response": "unsure",
                            "confidence": 0.3,
                            "source_count": 1
                        }
                    ],
                    "reinforced_patterns": [],
                    "deprecated_patterns": [],
                    "merged_patterns": []
                }
            })
            mock_client_class.return_value = mock_client

            service = TeacherService(db_session)
            count = await service.extract_patterns_from_analyses(min_confidence=0.6)

        # Low confidence pattern should be filtered
        assert count == 0
        result = await db_session.execute(select(ExtractedPattern))
        patterns = list(result.scalars().all())
        assert len(patterns) == 0


# ============================================================================
# PROMPT GENERATION TESTS
# ============================================================================

@pytest.mark.asyncio
class TestPromptGeneration:
    """Test prompt generation and optimization."""

    async def test_create_first_prompt_version(self, db_session: AsyncSession):
        """Test creating the first prompt version."""
        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(return_value={
                "parsed_content": {
                    "should_update": True,
                    "update_reasoning": "Initial prompt creation",
                    "change_type": "major",
                    "changes_summary": "Initial system prompt",
                    "new_system_prompt": "You are CarbonCraft AI Assistant",
                    "new_knowledge_additions": [],
                    "expected_improvements": ["Better customer interactions"]
                }
            })
            mock_client_class.return_value = mock_client

            service = TeacherService(db_session)
            new_prompt = await service.optimize_student_prompt(force_update=True)

        assert new_prompt is not None
        assert new_prompt.version == "1.0.0"
        assert new_prompt.is_active is True
        assert new_prompt.generated_by == "teacher_ai"

    async def test_prompt_version_increment_patch(self, db_session: AsyncSession):
        """Test patch version increment."""
        # Create existing prompt
        current = PromptVersion(
            version="1.2.3",
            system_prompt="Old prompt",
            is_active=True
        )
        db_session.add(current)
        await db_session.commit()

        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(return_value={
                "parsed_content": {
                    "should_update": True,
                    "update_reasoning": "Minor bug fix",
                    "change_type": "patch",
                    "changes_summary": "Fixed typo",
                    "new_system_prompt": "Updated prompt",
                    "new_knowledge_additions": [],
                    "expected_improvements": []
                }
            })
            mock_client_class.return_value = mock_client

            service = TeacherService(db_session)
            new_prompt = await service.optimize_student_prompt()

        assert new_prompt.version == "1.2.4"
        assert new_prompt.is_active is True

        # Old prompt should be deactivated
        await db_session.refresh(current)
        assert current.is_active is False
        assert current.deactivated_at is not None

    async def test_prompt_no_update_needed(self, db_session: AsyncSession):
        """Test when Teacher AI determines no update is needed."""
        current = PromptVersion(
            version="1.0.0",
            system_prompt="Current prompt",
            is_active=True
        )
        db_session.add(current)
        await db_session.commit()

        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(return_value={
                "parsed_content": {
                    "should_update": False,
                    "update_reasoning": "Current prompt is performing well",
                    "change_type": None,
                    "changes_summary": None,
                    "new_system_prompt": None,
                    "new_knowledge_additions": [],
                    "expected_improvements": []
                }
            })
            mock_client_class.return_value = mock_client

            service = TeacherService(db_session)
            new_prompt = await service.optimize_student_prompt()

        assert new_prompt is None

        # Current prompt should still be active
        await db_session.refresh(current)
        assert current.is_active is True

    async def test_force_update_overrides_decision(self, db_session: AsyncSession):
        """Test force_update parameter overrides Teacher AI decision."""
        current = PromptVersion(
            version="1.0.0",
            system_prompt="Current prompt",
            is_active=True
        )
        db_session.add(current)
        await db_session.commit()

        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(return_value={
                "parsed_content": {
                    "should_update": False,
                    "update_reasoning": "No changes needed",
                    "change_type": "patch",
                    "changes_summary": "Forced update",
                    "new_system_prompt": "Force updated prompt",
                    "new_knowledge_additions": [],
                    "expected_improvements": []
                }
            })
            mock_client_class.return_value = mock_client

            service = TeacherService(db_session)
            new_prompt = await service.optimize_student_prompt(force_update=True)

        # Should create new version despite should_update=False
        assert new_prompt is not None
        assert new_prompt.version == "1.0.1"


# ============================================================================
# THINK MODE TESTS
# ============================================================================

@pytest.mark.asyncio
class TestThinkMode:
    """Test Think Mode specific functionality."""

    async def test_reasoning_effort_determination(self, db_session: AsyncSession):
        """Test reasoning effort level assignment."""
        service = TeacherService(db_session)

        # High effort patterns
        assert service._determine_reasoning_effort("objection_handling") == "high"
        assert service._determine_reasoning_effort("negotiation") == "high"

        # Low effort patterns
        assert service._determine_reasoning_effort("greeting") == "low"
        assert service._determine_reasoning_effort("follow_up") == "low"

        # Medium effort patterns
        assert service._determine_reasoning_effort("inquiry") == "medium"
        assert service._determine_reasoning_effort("pricing") == "medium"

    async def test_think_mode_pattern_extraction(self, db_session: AsyncSession):
        """Test Think Mode specific pattern extraction."""
        # Create conversation
        conv = TrainingConversation(
            customer_phone="8149804558",
            import_batch_id=uuid.uuid4(),
            raw_content="Sample conversation",
            message_count=10,
            outcome=ConversationOutcome.CONVERTED
        )
        db_session.add(conv)
        await db_session.commit()

        think_mode_response = {
            "thinking_patterns": [
                {
                    "pattern_type": "objection_handling",
                    "situation": "Customer says price is high",
                    "thinking_steps": [
                        "Identify the real concern (budget vs value perception)",
                        "Consider customer's context",
                        "Choose empathy + reframe approach",
                        "Formulate response"
                    ],
                    "trigger_phrases": ["expensive", "costly", "zyada hai"],
                    "example": {
                        "customer": "Thoda expensive hai",
                        "thinking": "Customer is price-sensitive but interested. Need to reframe value.",
                        "response": "Main samajh sakta hoon! Par metal card lifetime chalega"
                    },
                    "why_effective": "Builds trust through empathy then reframes value",
                    "success_indicator": "Customer continues conversation"
                }
            ],
            "response_patterns": [],
            "objection_handlers": [],
            "closing_techniques": [],
            "language_insights": {
                "preferred_language": "hinglish",
                "effective_phrases": ["Main samajh sakta hoon"],
                "phrases_to_avoid": [],
                "tone_that_worked": "casual"
            },
            "conversation_quality": {
                "overall_score": 0.85,
                "strengths": ["Good empathy", "Clear value proposition"],
                "weaknesses": [],
                "key_learning": "Empathy + reframing works well"
            }
        }

        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class, \
             patch('app.services.teacher_service.WhatsAppParser') as mock_parser_class, \
             patch('app.services.teacher_service.ProgressEmitter') as mock_emitter_class:

            # Mock Anthropic client
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(return_value={
                "parsed_content": think_mode_response
            })
            mock_client_class.return_value = mock_client

            # Mock parser
            mock_parser = MagicMock()
            parsed_data = MagicMock()
            parsed_data.get_conversation_text = MagicMock(return_value="Conversation text")
            mock_parser.parse_content = MagicMock(return_value=parsed_data)
            mock_parser_class.return_value = mock_parser

            # Mock emitter
            mock_emitter = MagicMock()
            mock_emitter.emit = AsyncMock()
            mock_emitter_class.get_or_create = MagicMock(return_value=mock_emitter)

            service = TeacherService(db_session)
            result = await service.analyze_for_think_mode(str(conv.id))

        assert result["patterns_created"] > 0

        # Verify pattern has Think Mode fields
        pattern_result = await db_session.execute(select(ExtractedPattern))
        patterns = list(pattern_result.scalars().all())
        assert len(patterns) > 0
        assert patterns[0].thinking_steps is not None
        assert patterns[0].reasoning_effort in ["low", "medium", "high"]


# ============================================================================
# LEARNING CYCLE TESTS
# ============================================================================

@pytest.mark.asyncio
class TestLearningCycle:
    """Test complete learning cycle execution."""

    async def test_learning_cycle_with_no_conversations(self, db_session: AsyncSession):
        """Test learning cycle when no conversations to process."""
        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class, \
             patch('app.services.teacher_service.WhatsAppParser') as mock_parser_class, \
             patch('app.services.teacher_service.ProgressEmitter') as mock_emitter_class:

            mock_client = MagicMock()
            mock_client.reset_cost_tracking = MagicMock()
            mock_client.get_cost_summary = MagicMock(return_value={
                "total_input_tokens": 0,
                "total_output_tokens": 0,
                "total_cost_usd": 0.0
            })
            mock_client_class.return_value = mock_client

            mock_parser = MagicMock()
            mock_parser_class.return_value = mock_parser

            mock_emitter = MagicMock()
            mock_emitter.emit = AsyncMock()
            mock_emitter.emit_complete = AsyncMock()
            mock_emitter_class.get_or_create = MagicMock(return_value=mock_emitter)

            service = TeacherService(db_session)
            cycle = await service.run_learning_cycle(cycle_type="weekly")

        assert cycle.status == "completed"
        assert cycle.conversations_analyzed == 0
        assert "No new conversations" in cycle.cycle_summary

    async def test_drift_detection_high_severity(self, db_session: AsyncSession):
        """Test drift detection triggers prompt update."""
        # Create analyses with poor handling quality
        conv = TrainingConversation(
            customer_phone="8149804558",
            import_batch_id=uuid.uuid4(),
            raw_content="test",
            message_count=5,
            analysis_status=AnalysisStatus.COMPLETED
        )
        db_session.add(conv)
        await db_session.commit()

        for i in range(15):
            analysis = ConversationAnalysis(
                conversation_id=conv.id,
                handling_quality=0.3,  # Very poor
                trust_score=0.3
            )
            db_session.add(analysis)
        await db_session.commit()

        service = TeacherService(db_session)
        drift_info = await service._detect_drift()

        assert drift_info["detected"] is True
        assert drift_info["severity"] == "high"
        assert "Handling quality" in drift_info["reason"]


# ============================================================================
# COST TRACKING TESTS
# ============================================================================

@pytest.mark.asyncio
class TestCostTracking:
    """Test cost tracking and optimization."""

    async def test_cost_summary_tracking(self, db_session: AsyncSession):
        """Test that costs are properly tracked during learning cycle."""
        conv = TrainingConversation(
            customer_phone="8149804558",
            import_batch_id=uuid.uuid4(),
            raw_content="test",
            message_count=5,
            analysis_status=AnalysisStatus.PENDING,
            summary="Test summary"
        )
        db_session.add(conv)
        await db_session.commit()

        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class, \
             patch('app.services.teacher_service.WhatsAppParser') as mock_parser_class, \
             patch('app.services.teacher_service.ProgressEmitter') as mock_emitter_class:

            # Mock client with cost tracking
            mock_client = MagicMock()
            mock_client.reset_cost_tracking = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(return_value={
                "parsed_content": {
                    "new_patterns": [],
                    "reinforced_patterns": [],
                    "deprecated_patterns": [],
                    "merged_patterns": []
                },
                "usage": {"input_tokens": 1000, "output_tokens": 500}
            })
            mock_client.get_cost_summary = MagicMock(return_value={
                "total_input_tokens": 5000,
                "total_output_tokens": 2000,
                "total_cost_usd": 0.25
            })
            mock_client_class.return_value = mock_client

            # Mock parser
            mock_parser = MagicMock()
            parsed_data = MagicMock()
            parsed_data.get_conversation_text = MagicMock(return_value="Text")
            mock_parser.parse_content = MagicMock(return_value=parsed_data)
            mock_parser_class.return_value = mock_parser

            # Mock emitter
            mock_emitter = MagicMock()
            mock_emitter.emit = AsyncMock()
            mock_emitter.emit_complete = AsyncMock()
            mock_emitter.emit_thinking = AsyncMock()
            mock_emitter_class.get_or_create = MagicMock(return_value=mock_emitter)

            service = TeacherService(db_session)
            cycle = await service.run_learning_cycle(conversation_id=str(conv.id))

        assert cycle.total_tokens_used == 7000  # 5000 + 2000
        assert cycle.total_cost_usd == 0.25


# ============================================================================
# HELPER METHOD TESTS
# ============================================================================

@pytest.mark.asyncio
class TestHelperMethods:
    """Test utility and helper methods."""

    async def test_version_increment_major(self, db_session: AsyncSession):
        """Test major version increment."""
        service = TeacherService(db_session)
        new_version = service._increment_version("1.2.3", "major")
        assert new_version == "2.0.0"

    async def test_version_increment_minor(self, db_session: AsyncSession):
        """Test minor version increment."""
        service = TeacherService(db_session)
        new_version = service._increment_version("1.2.3", "minor")
        assert new_version == "1.3.0"

    async def test_version_increment_patch(self, db_session: AsyncSession):
        """Test patch version increment."""
        service = TeacherService(db_session)
        new_version = service._increment_version("1.2.3", "patch")
        assert new_version == "1.2.4"

    async def test_objection_success_rate_calculation(self, db_session: AsyncSession):
        """Test objection success rate calculation."""
        service = TeacherService(db_session)

        # All resolved
        objections = [
            {"resolved": True},
            {"resolved": True},
            {"resolved": True}
        ]
        rate = service._calc_objection_success_rate(objections)
        assert rate == 1.0

        # Partial resolution
        objections = [
            {"resolved": True},
            {"resolved": False},
            {"resolved": True}
        ]
        rate = service._calc_objection_success_rate(objections)
        assert rate == pytest.approx(0.666, rel=0.01)

        # No objections
        rate = service._calc_objection_success_rate([])
        assert rate == 1.0

    async def test_parse_json_response_with_markdown(self, db_session: AsyncSession):
        """Test JSON parsing with markdown code blocks."""
        service = TeacherService(db_session)

        # JSON in markdown code block
        content = """```json
{
    "test": "value",
    "number": 123
}
```"""
        result = service._parse_json_response(content)
        assert result["test"] == "value"
        assert result["number"] == 123

        # Plain JSON
        content = '{"test": "value"}'
        result = service._parse_json_response(content)
        assert result["test"] == "value"


# ============================================================================
# INTEGRATION TESTS
# ============================================================================

@pytest.mark.asyncio
class TestIntegration:
    """Integration tests for complete workflows."""

    async def test_full_pattern_extraction_workflow(
        self,
        db_session: AsyncSession,
        sample_analysis_response,
        sample_consolidation_response
    ):
        """Test complete pattern extraction from analysis to storage."""
        # Create conversation and analysis
        conv = TrainingConversation(
            customer_phone="8149804558",
            import_batch_id=uuid.uuid4(),
            raw_content="Sample conversation",
            message_count=10,
            outcome=ConversationOutcome.CONVERTED,
            analysis_status=AnalysisStatus.COMPLETED
        )
        db_session.add(conv)
        await db_session.commit()

        analysis = ConversationAnalysis(
            conversation_id=conv.id,
            winning_patterns=sample_analysis_response["patterns"]["winning"],
            training_recommendations=sample_analysis_response["training_recommendations"],
            handling_quality=0.85
        )
        db_session.add(analysis)
        await db_session.commit()

        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(
                return_value={"parsed_content": sample_consolidation_response}
            )
            mock_client_class.return_value = mock_client

            service = TeacherService(db_session)
            count = await service.extract_patterns_from_analyses()

        # Verify pattern creation
        assert count == 1

        result = await db_session.execute(select(ExtractedPattern))
        patterns = list(result.scalars().all())
        assert len(patterns) == 1

        pattern = patterns[0]
        assert pattern.pattern_type == "objection_handling"
        assert pattern.is_active is True
        assert "expensive" in pattern.trigger_phrases
        assert pattern.success_rate == 0.85

    async def test_prompt_optimization_with_patterns(
        self,
        db_session: AsyncSession,
        sample_prompt_optimization_response
    ):
        """Test prompt optimization uses extracted patterns."""
        # Create current prompt
        current = PromptVersion(
            version="1.0.0",
            system_prompt="Basic prompt",
            is_active=True
        )
        db_session.add(current)

        # Create some patterns
        pattern1 = ExtractedPattern(
            pattern_type="objection_handling",
            pattern_name="Price objection",
            trigger_phrases=["expensive", "costly"],
            response_template="Lifetime value comparison",
            success_rate=0.85,
            times_observed=10
        )
        pattern2 = ExtractedPattern(
            pattern_type="closing",
            pattern_name="Flexible payment",
            trigger_phrases=["ready", "proceed"],
            response_template="Advance payment option",
            success_rate=0.9,
            times_observed=8
        )
        db_session.add(pattern1)
        db_session.add(pattern2)
        await db_session.commit()

        with patch('app.services.teacher_service.AnthropicClient') as mock_client_class:
            mock_client = MagicMock()
            mock_client.chat_with_structured_output = AsyncMock(
                return_value={"parsed_content": sample_prompt_optimization_response}
            )
            mock_client_class.return_value = mock_client

            service = TeacherService(db_session)
            new_prompt = await service.optimize_student_prompt()

        assert new_prompt is not None
        assert new_prompt.version == "1.1.0"
        assert "PRICE OBJECTION HANDLING" in new_prompt.system_prompt
        assert new_prompt.is_active is True

        # Old prompt should be deactivated
        await db_session.refresh(current)
        assert current.is_active is False
