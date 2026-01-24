"""
CarbonCraft AI System - Teacher-Student Training Models

Database models for the autonomous learning system:
- TrainingConversation: Imported WhatsApp conversations for training
- ConversationAnalysis: Teacher AI analysis results
- ExtractedPattern: Patterns extracted from conversations
- PromptVersion: Version control for Student (Sarvam-M) prompts
- LearningCycle: Weekly learning cycle tracking
"""

import enum
import uuid
from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum as SQLEnum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class ConversationOutcome(str, enum.Enum):
    """Outcome of a training conversation"""
    CONVERTED = "converted"
    LOST = "lost"
    PENDING = "pending"
    SUPPORT = "support"


class AnalysisStatus(str, enum.Enum):
    """Status of conversation analysis.

    IMPORTANT: Values must be UPPERCASE to match PostgreSQL enum values.
    The database enum was created with UPPERCASE labels (PENDING, PROCESSING, etc.)
    """
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class LearningCycleStatus(str, enum.Enum):
    """Status of a learning cycle - standardized vocabulary"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class TrainingConversation(Base):
    """
    Stores imported WhatsApp conversations for training.

    These are real customer conversations that the Teacher AI
    will analyze to extract patterns and improve the Student AI.
    """
    __tablename__ = "training_conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Source identification
    source_file = Column(String(255), nullable=True)
    customer_phone = Column(String(20), index=True)
    import_batch_id = Column(UUID(as_uuid=True), index=True)  # Group imports together

    # Conversation data
    raw_content = Column(Text, nullable=False)  # Original WhatsApp export
    message_count = Column(Integer, default=0)
    customer_message_count = Column(Integer, default=0)
    business_message_count = Column(Integer, default=0)

    # Timeline
    first_message_at = Column(DateTime(timezone=True), nullable=True)
    last_message_at = Column(DateTime(timezone=True), nullable=True)
    duration_days = Column(Integer, default=0)

    # Outcome (for training)
    outcome = Column(
        SQLEnum(ConversationOutcome),
        default=ConversationOutcome.PENDING,
        index=True
    )
    order_value = Column(Float, nullable=True)

    # Window-based attribution fields (added by extend_training_20260121)
    order_id = Column(UUID(as_uuid=True), nullable=True, index=True)  # Link to attributed order
    order_created_at = Column(DateTime(timezone=True), nullable=True)  # When order was created
    conversion_window_days = Column(Integer, default=7, nullable=True)  # Attribution window used
    attributed_value = Column(Numeric(10, 2), nullable=True)  # Order value attributed to this conversation

    # Processing status
    analysis_status = Column(
        SQLEnum(AnalysisStatus),
        default=AnalysisStatus.PENDING,
        index=True
    )
    summary = Column(Text, nullable=True)  # Compressed summary for efficient analysis
    summary_tokens = Column(Integer, nullable=True)  # Track token usage

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    analyzed_at = Column(DateTime(timezone=True), nullable=True)

    # Processing heartbeat fields (for stuck PROCESSING detection)
    processing_started_at = Column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    processing_worker_id = Column(String(64), nullable=True)

    # Relationships
    analysis = relationship(
        "ConversationAnalysis",
        back_populates="conversation",
        uselist=False,
        cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<TrainingConversation {self.customer_phone} - {self.outcome.value}>"


class ConversationAnalysis(Base):
    """
    Stores Teacher AI (Claude Opus 4.5) analysis results.

    Contains deep insights extracted from each conversation:
    - Customer psychology and behavior
    - Objection handling effectiveness
    - Winning/losing patterns
    - Training recommendations for the Student AI
    """
    __tablename__ = "conversation_analyses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("training_conversations.id", ondelete="CASCADE"),
        unique=True,
        index=True
    )

    # Customer profile extracted
    # NOTE: Column sizes expanded in migration fix_analysis_column_sizes to prevent truncation
    customer_intent = Column(String(500), nullable=True)  # Was String(200)
    customer_budget = Column(String(100), nullable=True)
    budget_flexibility = Column(Text, nullable=True)  # Was String(200) - TEXT for detailed explanations
    urgency_level = Column(String(100), nullable=True)  # Was String(50)
    language_preference = Column(String(200), nullable=True)  # Was String(50)
    communication_style = Column(String(100), nullable=True)

    # Journey analysis
    journey_stages = Column(JSONB, default=list)  # [{stage, timestamp, trigger, response, effectiveness}]
    touchpoints_count = Column(Integer, default=0)
    days_to_convert = Column(Integer, nullable=True)

    # Objection analysis
    objections = Column(JSONB, default=list)  # [{type, statement, response, resolved, effectiveness_score}]
    objection_success_rate = Column(Float, nullable=True)

    # Pattern extraction
    winning_patterns = Column(JSONB, default=list)  # [{type, description, example, why_effective}]
    losing_patterns = Column(JSONB, default=list)

    # Psychological insights
    # NOTE: Column sizes expanded in migration fix_analysis_column_sizes to prevent truncation
    customer_psychology = Column(Text, nullable=True)  # Was String(500) - TEXT for detailed analysis
    trust_progression = Column(Text, nullable=True)  # Was String(500) - TEXT for detailed analysis
    decision_factors = Column(ARRAY(String), default=list)
    missed_opportunities = Column(ARRAY(String), default=list)

    # AI training recommendations
    training_recommendations = Column(JSONB, default=list)  # [{trigger, response, reasoning}]
    knowledge_base_additions = Column(ARRAY(String), default=list)

    # Scores (0.0 - 1.0)
    price_sensitivity = Column(Float, nullable=True)
    urgency_score = Column(Float, nullable=True)
    trust_score = Column(Float, nullable=True)
    engagement_score = Column(Float, nullable=True)
    handling_quality = Column(Float, nullable=True)  # Numeric score (0.0 - 1.0)
    # NOTE: Column sizes expanded in migration fix_analysis_column_sizes to prevent truncation
    handling_quality_notes = Column(Text, nullable=True)  # Was String(500) - TEXT for detailed notes

    # Conversion analysis
    # NOTE: Column sizes expanded in migration fix_analysis_column_sizes to prevent truncation
    conversion_reason = Column(Text, nullable=True)  # Was String(500) - TEXT for detailed analysis
    key_turning_point = Column(Text, nullable=True)  # Was String(500) - TEXT for detailed analysis
    conversion_blockers = Column(ARRAY(String), default=list)
    conversion_drivers = Column(ARRAY(String), default=list)

    # Token tracking
    analysis_tokens_used = Column(Integer, default=0)

    # ULTRATHINK MODE: Extended reasoning and deep analysis
    ultrathink_analysis = Column(JSONB, nullable=True)  # Deep multi-layered analysis with chain-of-thought

    # ULTRATHINK+ Step 7: Hard Negatives for contrastive learning
    hard_negatives = Column(JSONB, default=list)  # [{negative_response, why_fails, failure_type, ...}]

    # ULTRATHINK+ Step 8: Reasoning Traces for causal understanding
    reasoning_traces = Column(JSONB, default=list)  # [{reasoning_chain, causal_mechanism, principle, ...}]

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    conversation = relationship("TrainingConversation", back_populates="analysis")

    def __repr__(self) -> str:
        return f"<ConversationAnalysis conv_id={self.conversation_id}>"


class ExtractedPattern(Base):
    """
    Patterns extracted from multiple conversation analyses.

    These patterns are consolidated from individual analyses and
    used to improve the Student AI's system prompt.
    """
    __tablename__ = "extracted_patterns"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Pattern identification
    pattern_type = Column(String(50), index=True)  # objection_handling, closing, greeting, follow_up, price_reveal
    pattern_name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)

    # Pattern content - simple text representation
    pattern_text = Column(Text, nullable=True)  # Human-readable text version of the pattern

    # Pattern content - structured
    trigger_phrases = Column(ARRAY(String), default=list)  # What customer says to trigger this
    trigger_intents = Column(ARRAY(String), default=list)  # Detected intents that trigger this
    response_template = Column(Text, nullable=True)
    response_variations = Column(ARRAY(String), default=list)  # Alternative responses

    # Example from real conversation
    example_exchange = Column(JSONB, nullable=True)  # {customer_message, business_response, outcome}
    source_conversation_ids = Column(ARRAY(UUID(as_uuid=True)), default=list)

    # Effectiveness tracking
    times_observed = Column(Integer, default=1)  # Same as times_used in requirements
    success_count = Column(Integer, default=0)
    success_rate = Column(Float, nullable=True)
    avg_effectiveness_score = Column(Float, nullable=True)
    confidence_score = Column(Float, nullable=True)  # Statistical confidence in this pattern (0.0-1.0)

    # Partial reward scoring (RLVR-style)
    # These enable graduated scoring instead of binary success/fail
    conversion_count = Column(Integer, default=0)  # Times pattern led to conversion
    positive_response_count = Column(Integer, default=0)  # Positive customer reactions
    engagement_rate = Column(Float, default=0.5)  # Did customer continue conversation? (0.0-1.0)
    partial_reward_score = Column(Float, nullable=True)  # Calculated partial reward (0.0-1.0)

    # Think Mode support (Sarvam-M optimization)
    thinking_steps = Column(Text, nullable=True)  # How to think before responding
    why_effective = Column(Text, nullable=True)  # Reasoning for why pattern works
    reasoning_effort = Column(String(10), default="medium")  # low, medium, high

    # Language distribution tracking (for Sarvam-M optimization)
    # Target: 40% English, 40% Native Hindi, 20% Hinglish
    language_distribution = Column(JSONB, nullable=True)  # {english: 0.3, hindi_native: 0.3, hinglish: 0.4}
    primary_language = Column(String(20), nullable=True)  # Main response language

    # Embedding for similarity search (future: vector similarity for pattern deduplication)
    embedding = Column(ARRAY(Float), nullable=True)

    # Flexible metadata storage (renamed from 'metadata' to avoid SQLAlchemy conflict)
    extra_metadata = Column(JSONB, nullable=True)  # {customer_sentiment, product_context, urgency_level, etc.}

    # ULTRATHINK+ Step 8: Reasoning trace explaining WHY this pattern works
    reasoning_trace = Column(Text, nullable=True)  # Causal explanation

    # ULTRATHINK+ Step 7: Hard negative examples for this pattern
    hard_negative_examples = Column(JSONB, default=list)  # [{negative, why_fails, ...}]

    # Regional A/B: Effectiveness by region
    regional_effectiveness = Column(JSONB, default=dict)  # {"delhi_ncr": 0.85, "mumbai": 0.72, ...}

    # Status
    is_active = Column(Boolean, default=True, index=True)
    is_merged = Column(Boolean, default=False)  # Merged into another pattern
    merged_into_id = Column(UUID(as_uuid=True), nullable=True)

    # Timestamps
    first_observed_at = Column(DateTime(timezone=True), server_default=func.now())
    last_observed_at = Column(DateTime(timezone=True), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<ExtractedPattern {self.pattern_type}: {self.pattern_name}>"


class PromptVersion(Base):
    """
    Version control for Sarvam-M (Student AI) system prompts.

    The Teacher AI generates new prompt versions based on:
    - Newly discovered patterns
    - Performance metrics
    - Drift detection

    Tracks performance of each version for continuous improvement.
    """
    __tablename__ = "prompt_versions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Version identification
    version = Column(String(20), unique=True, nullable=False)  # Semantic: 1.0.0, 1.1.0, etc.
    version_type = Column(String(20), nullable=True)  # major, minor, patch

    # Prompt content
    system_prompt = Column(Text, nullable=False)
    knowledge_context = Column(Text, nullable=True)
    response_guidelines = Column(Text, nullable=True)

    # What changed
    change_summary = Column(Text, nullable=True)
    patterns_added = Column(ARRAY(UUID(as_uuid=True)), default=list)
    patterns_removed = Column(ARRAY(UUID(as_uuid=True)), default=list)

    # Generation details
    generated_by = Column(String(50), default="manual")  # teacher_ai, manual
    generation_reasoning = Column(Text, nullable=True)  # Why Teacher made these changes

    # Performance tracking
    is_active = Column(Boolean, default=False, index=True)
    is_baseline = Column(Boolean, default=False)  # The comparison baseline

    # A/B test results (populated after deployment)
    conversations_handled = Column(Integer, default=0)
    conversion_rate = Column(Float, nullable=True)
    avg_customer_satisfaction = Column(Float, nullable=True)
    avg_response_quality = Column(Float, nullable=True)

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    activated_at = Column(DateTime(timezone=True), nullable=True)
    deactivated_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    variants = relationship(
        "PromptVariant",
        back_populates="prompt_version",
        cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<PromptVersion v{self.version} active={self.is_active}>"


class DailyMetrics(Base):
    """
    Captures daily AI performance metrics for trend tracking.

    Collected automatically at midnight or on-demand.
    Used for performance review and training session planning.
    """
    __tablename__ = "daily_metrics"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Date tracking (one record per day)
    date = Column(DateTime(timezone=True), unique=True, nullable=False, index=True)

    # Conversation counts
    total_conversations = Column(Integer, default=0)
    ai_handled = Column(Integer, default=0)
    escalated = Column(Integer, default=0)

    # Outcome counts
    converted = Column(Integer, default=0)
    lost = Column(Integer, default=0)

    # Derived metrics (stored for quick access)
    conversion_rate = Column(Float, nullable=True)  # converted / (converted + lost)
    ai_handle_rate = Column(Float, nullable=True)  # ai_handled / total_conversations

    # Loss breakdown (JSONB for flexibility)
    loss_breakdown = Column(JSONB, default=dict)  # {price: 5, trust: 3, delay: 2, confused: 1}

    # AI issue tracking
    ai_issues = Column(JSONB, default=dict)  # {missed_signal: 3, wrong_tone: 2, ...}

    # Response quality metrics
    avg_response_time_seconds = Column(Float, nullable=True)
    avg_messages_per_conversation = Column(Float, nullable=True)

    # Revenue metrics
    total_order_value = Column(Float, default=0.0)
    avg_order_value = Column(Float, nullable=True)

    # Week tracking for aggregation
    week_number = Column(Integer, nullable=True)  # ISO week number
    year = Column(Integer, nullable=True)

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<DailyMetrics {self.date.strftime('%Y-%m-%d')} conv_rate={self.conversion_rate}>"


class TrainingSession(Base):
    """
    Records each manual training session.

    Tracks what prompts were used, changes made, and outcomes.
    Enables before/after comparison of training effectiveness.
    """
    __tablename__ = "training_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Session identification
    session_date = Column(DateTime(timezone=True), nullable=False, index=True)
    trainer = Column(String(100), default="admin")  # Who ran the training

    # What was analyzed
    prompt_used = Column(String(50), nullable=True)  # e.g., "A_quick_analysis"
    conversations_reviewed = Column(Integer, default=0)
    date_range_start = Column(DateTime(timezone=True), nullable=True)
    date_range_end = Column(DateTime(timezone=True), nullable=True)

    # Training input (snapshot)
    metrics_before = Column(JSONB, default=dict)  # {conversion_rate: 0.25, ...}

    # Training output
    issues_found = Column(JSONB, default=list)  # [{type, description, severity}]
    changes_made = Column(JSONB, default=list)  # [{type, description, prompt_section}]

    # Prompt change tracking
    old_prompt_version_id = Column(
        UUID(as_uuid=True),
        ForeignKey("prompt_versions.id", ondelete="SET NULL"),
        nullable=True
    )
    new_prompt_version_id = Column(
        UUID(as_uuid=True),
        ForeignKey("prompt_versions.id", ondelete="SET NULL"),
        nullable=True
    )

    # Impact tracking (filled in later)
    metrics_after = Column(JSONB, default=dict)  # Snapshot 7 days later
    impact_assessment = Column(Text, nullable=True)  # Summary of what changed

    # Session notes
    notes = Column(Text, nullable=True)
    recommendations = Column(JSONB, default=list)  # For next session

    # Duration
    duration_minutes = Column(Integer, nullable=True)

    # Status
    status = Column(String(20), default="completed")  # in_progress, completed, archived

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<TrainingSession {self.session_date.strftime('%Y-%m-%d')} prompt={self.prompt_used}>"


class LearningCycle(Base):
    """
    Tracks weekly learning cycle executions.

    Each cycle:
    1. Collects new conversations from the past week
    2. Summarizes and analyzes them with Teacher AI
    3. Extracts patterns and consolidates them
    4. Detects drift in customer behavior or AI performance
    5. Generates A/B test variants for Student AI optimization
    6. Decides whether to update the Student prompt

    Status values:
    - pending: Cycle scheduled but not started
    - running: Cycle is actively processing conversations
    - completed: Cycle finished successfully
    - failed: Cycle encountered errors and stopped
    """
    __tablename__ = "learning_cycles"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Cycle identification
    cycle_number = Column(Integer, unique=True, nullable=False, index=True)
    cycle_type = Column(String(20), default="weekly")  # initial, weekly, triggered

    # Timing
    started_at = Column(DateTime(timezone=True), nullable=True, index=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    # Input metrics
    conversations_analyzed = Column(Integer, default=0)
    converted_count = Column(Integer, default=0)
    lost_count = Column(Integer, default=0)
    total_messages = Column(Integer, default=0)

    # Pattern extraction results
    patterns_extracted = Column(Integer, default=0)  # Total patterns found this cycle
    variants_generated = Column(Integer, default=0)  # Number of A/B test variants created

    # Performance comparison (before vs after)
    success_rate_before = Column(Float, nullable=True)  # Baseline success rate (0.0-1.0)
    success_rate_after = Column(Float, nullable=True)  # Post-cycle success rate (0.0-1.0)

    # Processing status
    status = Column(
        String(20),
        default="pending",
        index=True,
        nullable=False
    )  # pending, running, completed, failed

    # Error tracking
    error_message = Column(Text, nullable=True)  # Error details if status=failed

    # Results
    new_patterns_discovered = Column(Integer, default=0)
    patterns_reinforced = Column(Integer, default=0)
    patterns_deprecated = Column(Integer, default=0)

    # Drift detection
    drift_detected = Column(Boolean, default=False)
    drift_severity = Column(String(20), nullable=True)  # low, medium, high
    drift_details = Column(JSONB, nullable=True)

    # Prompt update
    prompt_updated = Column(Boolean, default=False)
    old_prompt_version = Column(String(20), nullable=True)
    new_prompt_version = Column(String(20), nullable=True)
    update_reasoning = Column(Text, nullable=True)

    # Cost tracking
    total_tokens_used = Column(Integer, default=0)
    total_cost_usd = Column(Float, default=0.0)

    # Summary
    cycle_summary = Column(Text, nullable=True)
    key_insights = Column(JSONB, nullable=True)

    # Extensible metadata for future tracking needs (renamed from 'metadata' to avoid SQLAlchemy conflict)
    extra_metadata = Column(JSONB, nullable=True)  # Additional cycle-specific data

    # ULTRATHINK MODE: Extended reasoning enabled for this cycle
    ultrathink_enabled = Column(Boolean, default=True, nullable=False)  # Enable deep multi-layered analysis

    # Coverage observability metrics (added by extend_training_20260121)
    total_pending = Column(Integer, default=0, nullable=True)  # Conversations pending at cycle start
    total_failed = Column(Integer, default=0, nullable=True)  # Conversations that failed analysis
    retries_attempted = Column(Integer, default=0, nullable=True)  # Number of retry attempts
    retries_succeeded = Column(Integer, default=0, nullable=True)  # Successful retries
    pattern_pages_processed = Column(Integer, default=0, nullable=True)  # Pages in paginated extraction
    coverage_percentage = Column(Float, nullable=True)  # % of valid conversations analyzed

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    alerts = relationship(
        "LearningAlert",
        back_populates="learning_cycle",
        foreign_keys="LearningAlert.learning_cycle_id",
    )

    def __repr__(self) -> str:
        return f"<LearningCycle #{self.cycle_number} - {self.status}>"
