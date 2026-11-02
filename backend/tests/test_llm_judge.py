"""
Test Suite for LLM Judge Scoring System

This test suite covers:
- LLM judge service scoring functionality
- Credit assignment decay calculation
- RubricScore model storage and retrieval
- Claude API mocking for deterministic tests
- Score validation (1-10 range)
- Batch processing of multiple conversations
- Async operations

Run with: pytest tests/test_llm_judge.py -v
"""

import asyncio
import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

# Mock imports for LLM judge components (these would be actual imports in production)
# from app.services.llm_judge_service import LLMJudgeService
# from app.services.credit_assignment import CreditAssignmentService
# from app.models.rubric_score import RubricScore


# ============================================================================
# Mock Models and Services (Replace with actual imports when implemented)
# ============================================================================

class MockRubricScore:
    """Mock RubricScore model for testing"""

    def __init__(
        self,
        id: uuid.UUID = None,
        conversation_id: uuid.UUID = None,
        message_id: uuid.UUID = None,
        rubric_name: str = "sales_effectiveness",
        score: float = 7.5,
        reasoning: str = "",
        scored_at: datetime = None,
        model_version: str = "claude-opus-4-5-20251101",
        metadata: Dict[str, Any] = None
    ):
        self.id = id or uuid.uuid4()
        self.conversation_id = conversation_id or uuid.uuid4()
        self.message_id = message_id
        self.rubric_name = rubric_name
        self.score = score
        self.reasoning = reasoning
        self.scored_at = scored_at or datetime.utcnow()
        self.model_version = model_version
        self.metadata = metadata or {}


class MockLLMJudgeService:
    """Mock LLM Judge Service for testing"""

    def __init__(self, db: AsyncSession, anthropic_client=None):
        self.db = db
        self.anthropic_client = anthropic_client or Mock()

    async def score_conversation(
        self,
        conversation_id: uuid.UUID,
        rubric_name: str = "sales_effectiveness",
        context: Dict[str, Any] = None
    ) -> MockRubricScore:
        """Score a conversation using LLM judge"""

        # Mock Claude API call
        score_data = await self._call_claude_judge(
            conversation_id=conversation_id,
            rubric_name=rubric_name,
            context=context or {}
        )

        rubric_score = MockRubricScore(
            conversation_id=conversation_id,
            rubric_name=rubric_name,
            score=score_data["score"],
            reasoning=score_data["reasoning"],
            metadata=score_data.get("metadata", {})
        )

        return rubric_score

    async def _call_claude_judge(
        self,
        conversation_id: uuid.UUID,
        rubric_name: str,
        context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Mock Claude API call for judging"""

        # This would normally call Claude API
        # For testing, return mock data
        return {
            "score": 7.5,
            "reasoning": "Customer showed high interest and minimal objections. "
                        "Sales agent handled price discussion effectively. "
                        "Conversion successful.",
            "metadata": {
                "rubric": rubric_name,
                "conversation_id": str(conversation_id),
                "timestamp": datetime.utcnow().isoformat()
            }
        }

    async def batch_score_conversations(
        self,
        conversation_ids: List[uuid.UUID],
        rubric_name: str = "sales_effectiveness"
    ) -> List[MockRubricScore]:
        """Batch score multiple conversations"""

        scores = []
        for conv_id in conversation_ids:
            score = await self.score_conversation(conv_id, rubric_name)
            scores.append(score)

        return scores

    def validate_score(self, score: float) -> bool:
        """Validate score is within 1-10 range"""
        return 1.0 <= score <= 10.0


class MockCreditAssignmentService:
    """Mock Credit Assignment Service for testing decay calculations"""

    @staticmethod
    def calculate_decay(
        time_delta: timedelta,
        decay_rate: float = 0.1
    ) -> float:
        """
        Calculate exponential decay for credit assignment

        Args:
            time_delta: Time difference between action and outcome
            decay_rate: Decay rate (default 0.1 = 10% per day)

        Returns:
            Decay factor between 0 and 1
        """
        days = time_delta.total_seconds() / (24 * 3600)
        import math
        return math.exp(-decay_rate * days)

    @staticmethod
    def assign_credit(
        actions: List[Dict[str, Any]],
        outcome_score: float,
        outcome_time: datetime
    ) -> List[Dict[str, Any]]:
        """
        Assign credit to actions based on temporal decay

        Args:
            actions: List of actions with timestamps
            outcome_score: Final outcome score (1-10)
            outcome_time: When the outcome occurred

        Returns:
            List of actions with assigned credit scores
        """
        results = []

        for action in actions:
            time_delta = outcome_time - action["timestamp"]
            decay_factor = MockCreditAssignmentService.calculate_decay(time_delta)
            credit = outcome_score * decay_factor

            results.append({
                **action,
                "credit": credit,
                "decay_factor": decay_factor,
                "days_before_outcome": time_delta.total_seconds() / (24 * 3600)
            })

        return results


# ============================================================================
# Test Fixtures
# ============================================================================

@pytest.fixture
def mock_db():
    """Mock database session"""
    return Mock(spec=AsyncSession)


@pytest.fixture
def mock_anthropic_client():
    """Mock Anthropic client for Claude API calls"""
    client = Mock()
    client.messages = AsyncMock()
    return client


@pytest.fixture
def llm_judge_service(mock_db, mock_anthropic_client):
    """Create LLM Judge Service instance"""
    return MockLLMJudgeService(db=mock_db, anthropic_client=mock_anthropic_client)


@pytest.fixture
def credit_assignment_service():
    """Create Credit Assignment Service instance"""
    return MockCreditAssignmentService()


@pytest.fixture
def sample_conversation_id():
    """Sample conversation UUID"""
    return uuid.uuid4()


@pytest.fixture
def sample_actions():
    """Sample actions for credit assignment testing"""
    base_time = datetime.utcnow()
    return [
        {
            "id": uuid.uuid4(),
            "type": "greeting",
            "timestamp": base_time - timedelta(days=5),
            "content": "Hello! Welcome to CarbonCraft"
        },
        {
            "id": uuid.uuid4(),
            "type": "price_quote",
            "timestamp": base_time - timedelta(days=3),
            "content": "Our matte black card is ₹2,999"
        },
        {
            "id": uuid.uuid4(),
            "type": "objection_handling",
            "timestamp": base_time - timedelta(days=1),
            "content": "I understand the concern. We offer EMI options"
        },
        {
            "id": uuid.uuid4(),
            "type": "closing",
            "timestamp": base_time - timedelta(hours=2),
            "content": "Great! Let's proceed with your order"
        }
    ]


# ============================================================================
# LLM Judge Service Tests
# ============================================================================

class TestLLMJudgeService:
    """Test LLM Judge Service scoring functionality"""

    @pytest.mark.asyncio
    async def test_score_conversation_basic(
        self,
        llm_judge_service,
        sample_conversation_id
    ):
        """Test basic conversation scoring"""
        score = await llm_judge_service.score_conversation(
            conversation_id=sample_conversation_id,
            rubric_name="sales_effectiveness"
        )

        assert score is not None
        assert score.conversation_id == sample_conversation_id
        assert score.rubric_name == "sales_effectiveness"
        assert isinstance(score.score, (int, float))
        assert 1.0 <= score.score <= 10.0
        assert isinstance(score.reasoning, str)
        assert len(score.reasoning) > 0

    @pytest.mark.asyncio
    async def test_score_conversation_with_context(
        self,
        llm_judge_service,
        sample_conversation_id
    ):
        """Test scoring with additional context"""
        context = {
            "customer_profile": "high_value",
            "product_interest": "gold_card",
            "budget": 5000
        }

        score = await llm_judge_service.score_conversation(
            conversation_id=sample_conversation_id,
            rubric_name="sales_effectiveness",
            context=context
        )

        assert score is not None
        assert score.metadata["rubric"] == "sales_effectiveness"
        assert score.metadata["conversation_id"] == str(sample_conversation_id)

    @pytest.mark.asyncio
    async def test_score_validation_valid(self, llm_judge_service):
        """Test score validation with valid scores"""
        valid_scores = [1.0, 5.0, 7.5, 10.0, 3.14159]

        for score in valid_scores:
            assert llm_judge_service.validate_score(score) is True

    @pytest.mark.asyncio
    async def test_score_validation_invalid(self, llm_judge_service):
        """Test score validation with invalid scores"""
        invalid_scores = [0.0, 0.99, 10.01, 11.0, -1.0, 100.0]

        for score in invalid_scores:
            assert llm_judge_service.validate_score(score) is False

    @pytest.mark.asyncio
    async def test_different_rubrics(
        self,
        llm_judge_service,
        sample_conversation_id
    ):
        """Test scoring with different rubric types"""
        rubrics = [
            "sales_effectiveness",
            "customer_satisfaction",
            "objection_handling",
            "closing_technique",
            "product_knowledge"
        ]

        for rubric in rubrics:
            score = await llm_judge_service.score_conversation(
                conversation_id=sample_conversation_id,
                rubric_name=rubric
            )

            assert score.rubric_name == rubric
            assert 1.0 <= score.score <= 10.0

    @pytest.mark.asyncio
    async def test_score_has_model_version(
        self,
        llm_judge_service,
        sample_conversation_id
    ):
        """Test that score includes model version"""
        score = await llm_judge_service.score_conversation(
            conversation_id=sample_conversation_id
        )

        assert hasattr(score, "model_version")
        assert isinstance(score.model_version, str)
        assert "claude" in score.model_version.lower()

    @pytest.mark.asyncio
    async def test_score_has_timestamp(
        self,
        llm_judge_service,
        sample_conversation_id
    ):
        """Test that score includes timestamp"""
        before = datetime.utcnow()

        score = await llm_judge_service.score_conversation(
            conversation_id=sample_conversation_id
        )

        after = datetime.utcnow()

        assert hasattr(score, "scored_at")
        assert isinstance(score.scored_at, datetime)
        assert before <= score.scored_at <= after


# ============================================================================
# Batch Processing Tests
# ============================================================================

class TestBatchProcessing:
    """Test batch processing of multiple conversations"""

    @pytest.mark.asyncio
    async def test_batch_score_multiple_conversations(self, llm_judge_service):
        """Test batch scoring of multiple conversations"""
        conversation_ids = [uuid.uuid4() for _ in range(5)]

        scores = await llm_judge_service.batch_score_conversations(
            conversation_ids=conversation_ids,
            rubric_name="sales_effectiveness"
        )

        assert len(scores) == len(conversation_ids)

        for i, score in enumerate(scores):
            assert score.conversation_id == conversation_ids[i]
            assert 1.0 <= score.score <= 10.0

    @pytest.mark.asyncio
    async def test_batch_score_empty_list(self, llm_judge_service):
        """Test batch scoring with empty list"""
        scores = await llm_judge_service.batch_score_conversations(
            conversation_ids=[],
            rubric_name="sales_effectiveness"
        )

        assert len(scores) == 0
        assert isinstance(scores, list)

    @pytest.mark.asyncio
    async def test_batch_score_single_conversation(self, llm_judge_service):
        """Test batch scoring with single conversation"""
        conversation_id = uuid.uuid4()

        scores = await llm_judge_service.batch_score_conversations(
            conversation_ids=[conversation_id],
            rubric_name="sales_effectiveness"
        )

        assert len(scores) == 1
        assert scores[0].conversation_id == conversation_id


# ============================================================================
# Credit Assignment Tests
# ============================================================================

class TestCreditAssignment:
    """Test credit assignment decay calculations"""

    def test_decay_calculation_immediate(self, credit_assignment_service):
        """Test decay calculation for immediate action (no time delta)"""
        time_delta = timedelta(seconds=0)
        decay = credit_assignment_service.calculate_decay(time_delta)

        # Immediate action should have decay factor of 1.0 (no decay)
        assert abs(decay - 1.0) < 0.001

    def test_decay_calculation_one_day(self, credit_assignment_service):
        """Test decay calculation for action 1 day before outcome"""
        time_delta = timedelta(days=1)
        decay = credit_assignment_service.calculate_decay(
            time_delta,
            decay_rate=0.1
        )

        # e^(-0.1 * 1) ≈ 0.9048
        expected = 0.9048
        assert abs(decay - expected) < 0.001

    def test_decay_calculation_one_week(self, credit_assignment_service):
        """Test decay calculation for action 1 week before outcome"""
        time_delta = timedelta(days=7)
        decay = credit_assignment_service.calculate_decay(
            time_delta,
            decay_rate=0.1
        )

        # e^(-0.1 * 7) ≈ 0.4966
        expected = 0.4966
        assert abs(decay - expected) < 0.001

    def test_decay_calculation_custom_rate(self, credit_assignment_service):
        """Test decay calculation with custom decay rate"""
        time_delta = timedelta(days=1)

        # Higher decay rate (20% per day)
        decay_fast = credit_assignment_service.calculate_decay(
            time_delta,
            decay_rate=0.2
        )

        # Lower decay rate (5% per day)
        decay_slow = credit_assignment_service.calculate_decay(
            time_delta,
            decay_rate=0.05
        )

        # Fast decay should be lower than slow decay
        assert decay_fast < decay_slow
        assert 0 < decay_fast < 1
        assert 0 < decay_slow < 1

    def test_assign_credit_to_actions(
        self,
        credit_assignment_service,
        sample_actions
    ):
        """Test credit assignment to multiple actions"""
        outcome_score = 8.5
        outcome_time = datetime.utcnow()

        results = credit_assignment_service.assign_credit(
            actions=sample_actions,
            outcome_score=outcome_score,
            outcome_time=outcome_time
        )

        assert len(results) == len(sample_actions)

        # Check that all results have required fields
        for result in results:
            assert "credit" in result
            assert "decay_factor" in result
            assert "days_before_outcome" in result
            assert 0 <= result["credit"] <= outcome_score
            assert 0 <= result["decay_factor"] <= 1

    def test_credit_assignment_temporal_ordering(
        self,
        credit_assignment_service,
        sample_actions
    ):
        """Test that more recent actions get higher credit"""
        outcome_score = 10.0
        outcome_time = datetime.utcnow()

        results = credit_assignment_service.assign_credit(
            actions=sample_actions,
            outcome_score=outcome_score,
            outcome_time=outcome_time
        )

        # Sort results by timestamp (oldest to newest)
        sorted_results = sorted(results, key=lambda x: x["timestamp"])

        # Credit should generally increase as we get closer to outcome
        # (more recent actions should have higher credit)
        credits = [r["credit"] for r in sorted_results]

        # Last action (most recent) should have highest credit
        assert credits[-1] == max(credits)

        # First action (oldest) should have lowest credit
        assert credits[0] == min(credits)

    def test_credit_assignment_zero_score(self, credit_assignment_service):
        """Test credit assignment with zero outcome score"""
        actions = [
            {
                "id": uuid.uuid4(),
                "type": "greeting",
                "timestamp": datetime.utcnow() - timedelta(days=1)
            }
        ]
        outcome_score = 0.0
        outcome_time = datetime.utcnow()

        results = credit_assignment_service.assign_credit(
            actions=actions,
            outcome_score=outcome_score,
            outcome_time=outcome_time
        )

        # All credits should be zero if outcome score is zero
        for result in results:
            assert result["credit"] == 0.0


# ============================================================================
# RubricScore Model Tests
# ============================================================================

class TestRubricScoreModel:
    """Test RubricScore model storage and retrieval"""

    def test_create_rubric_score(self):
        """Test creating a RubricScore instance"""
        conversation_id = uuid.uuid4()
        score = MockRubricScore(
            conversation_id=conversation_id,
            rubric_name="sales_effectiveness",
            score=7.5,
            reasoning="Good performance overall",
            model_version="claude-opus-4-5-20251101"
        )

        assert score.id is not None
        assert score.conversation_id == conversation_id
        assert score.rubric_name == "sales_effectiveness"
        assert score.score == 7.5
        assert score.reasoning == "Good performance overall"
        assert score.model_version == "claude-opus-4-5-20251101"
        assert isinstance(score.scored_at, datetime)

    def test_rubric_score_with_message_id(self):
        """Test RubricScore with specific message ID"""
        conversation_id = uuid.uuid4()
        message_id = uuid.uuid4()

        score = MockRubricScore(
            conversation_id=conversation_id,
            message_id=message_id,
            rubric_name="response_quality",
            score=8.0
        )

        assert score.message_id == message_id
        assert score.conversation_id == conversation_id

    def test_rubric_score_metadata(self):
        """Test RubricScore with metadata"""
        metadata = {
            "rubric_version": "1.0",
            "evaluator": "claude-opus-4-5",
            "criteria": ["clarity", "relevance", "accuracy"],
            "weights": [0.3, 0.4, 0.3]
        }

        score = MockRubricScore(
            conversation_id=uuid.uuid4(),
            rubric_name="multi_criteria",
            score=7.8,
            metadata=metadata
        )

        assert score.metadata == metadata
        assert "rubric_version" in score.metadata
        assert score.metadata["criteria"] == ["clarity", "relevance", "accuracy"]

    def test_rubric_score_range_validation(self):
        """Test that score is within valid range"""
        valid_scores = [1.0, 5.5, 10.0]

        for score_value in valid_scores:
            score = MockRubricScore(
                conversation_id=uuid.uuid4(),
                score=score_value
            )
            assert 1.0 <= score.score <= 10.0

    def test_rubric_score_timestamp(self):
        """Test that scored_at timestamp is set correctly"""
        before = datetime.utcnow()

        score = MockRubricScore(
            conversation_id=uuid.uuid4(),
            score=7.0
        )

        after = datetime.utcnow()

        assert before <= score.scored_at <= after


# ============================================================================
# Claude API Mock Tests
# ============================================================================

class TestClaudeAPIMocking:
    """Test mocking of Claude API calls"""

    @pytest.mark.asyncio
    async def test_mock_claude_response_structure(
        self,
        llm_judge_service,
        sample_conversation_id
    ):
        """Test that mocked Claude API returns expected structure"""
        with patch.object(
            llm_judge_service,
            '_call_claude_judge',
            new_callable=AsyncMock
        ) as mock_call:
            mock_call.return_value = {
                "score": 8.5,
                "reasoning": "Excellent objection handling",
                "metadata": {"rubric": "sales_effectiveness"}
            }

            score = await llm_judge_service.score_conversation(
                conversation_id=sample_conversation_id
            )

            assert score.score == 8.5
            assert "objection handling" in score.reasoning.lower()
            mock_call.assert_called_once()

    @pytest.mark.asyncio
    async def test_mock_claude_with_different_scores(
        self,
        llm_judge_service,
        sample_conversation_id
    ):
        """Test mocking Claude API with different score values"""
        test_scores = [1.0, 3.5, 7.2, 9.8, 10.0]

        for test_score in test_scores:
            with patch.object(
                llm_judge_service,
                '_call_claude_judge',
                new_callable=AsyncMock
            ) as mock_call:
                mock_call.return_value = {
                    "score": test_score,
                    "reasoning": f"Score: {test_score}",
                    "metadata": {}
                }

                score = await llm_judge_service.score_conversation(
                    conversation_id=sample_conversation_id
                )

                assert score.score == test_score

    @pytest.mark.asyncio
    async def test_mock_claude_error_handling(
        self,
        llm_judge_service,
        sample_conversation_id
    ):
        """Test error handling when Claude API fails"""
        with patch.object(
            llm_judge_service,
            '_call_claude_judge',
            new_callable=AsyncMock
        ) as mock_call:
            mock_call.side_effect = Exception("API rate limit exceeded")

            with pytest.raises(Exception) as exc_info:
                await llm_judge_service.score_conversation(
                    conversation_id=sample_conversation_id
                )

            assert "rate limit" in str(exc_info.value).lower()


# ============================================================================
# Integration Tests
# ============================================================================

class TestIntegration:
    """Integration tests combining multiple components"""

    @pytest.mark.asyncio
    async def test_end_to_end_scoring_and_credit(
        self,
        llm_judge_service,
        credit_assignment_service,
        sample_actions
    ):
        """Test end-to-end flow: score conversation and assign credit"""
        # Step 1: Score the conversation
        conversation_id = uuid.uuid4()
        score = await llm_judge_service.score_conversation(
            conversation_id=conversation_id,
            rubric_name="sales_effectiveness"
        )

        assert score is not None
        assert 1.0 <= score.score <= 10.0

        # Step 2: Assign credit to actions based on score
        outcome_time = datetime.utcnow()
        credit_results = credit_assignment_service.assign_credit(
            actions=sample_actions,
            outcome_score=score.score,
            outcome_time=outcome_time
        )

        assert len(credit_results) == len(sample_actions)

        # Verify credit values
        total_credit = sum(r["credit"] for r in credit_results)
        assert total_credit > 0
        assert total_credit <= score.score * len(sample_actions)

    @pytest.mark.asyncio
    async def test_batch_scoring_with_credit_assignment(
        self,
        llm_judge_service,
        credit_assignment_service
    ):
        """Test batch scoring followed by credit assignment"""
        conversation_ids = [uuid.uuid4() for _ in range(3)]

        # Batch score conversations
        scores = await llm_judge_service.batch_score_conversations(
            conversation_ids=conversation_ids
        )

        assert len(scores) == 3

        # Assign credit for each scored conversation
        all_credits = []
        outcome_time = datetime.utcnow()

        for score in scores:
            # Mock actions for this conversation
            actions = [
                {
                    "id": uuid.uuid4(),
                    "type": "action",
                    "timestamp": outcome_time - timedelta(hours=i)
                }
                for i in range(1, 4)
            ]

            credits = credit_assignment_service.assign_credit(
                actions=actions,
                outcome_score=score.score,
                outcome_time=outcome_time
            )

            all_credits.extend(credits)

        assert len(all_credits) == 9  # 3 conversations × 3 actions each

        # All credits should be valid
        for credit in all_credits:
            assert credit["credit"] >= 0
            assert 0 <= credit["decay_factor"] <= 1


# ============================================================================
# Performance Tests
# ============================================================================

class TestPerformance:
    """Performance and stress tests"""

    @pytest.mark.asyncio
    async def test_batch_processing_performance(self, llm_judge_service):
        """Test batch processing with larger dataset"""
        # Generate 50 conversation IDs
        conversation_ids = [uuid.uuid4() for _ in range(50)]

        import time
        start_time = time.time()

        scores = await llm_judge_service.batch_score_conversations(
            conversation_ids=conversation_ids
        )

        end_time = time.time()
        duration = end_time - start_time

        assert len(scores) == 50

        # Should complete in reasonable time (adjust threshold as needed)
        # This is a mock test, so it should be very fast
        assert duration < 5.0  # 5 seconds for 50 items with mocking

    def test_credit_calculation_performance(self, credit_assignment_service):
        """Test credit assignment calculation performance"""
        # Generate 100 actions
        base_time = datetime.utcnow()
        actions = [
            {
                "id": uuid.uuid4(),
                "type": f"action_{i}",
                "timestamp": base_time - timedelta(hours=i)
            }
            for i in range(100)
        ]

        import time
        start_time = time.time()

        results = credit_assignment_service.assign_credit(
            actions=actions,
            outcome_score=8.0,
            outcome_time=base_time
        )

        end_time = time.time()
        duration = end_time - start_time

        assert len(results) == 100

        # Should be very fast for calculation
        assert duration < 0.1  # 100ms for 100 items
