"""
Pydantic schemas for AI analysis output validation.

Validates and normalizes Claude's analysis output before database storage,
preventing truncation errors and ensuring data quality.
"""

from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Any
from enum import Enum


class UrgencyLevel(str, Enum):
    """Standardized urgency levels."""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class LanguagePreference(str, Enum):
    """Standardized language preferences for Indian market."""
    HINDI = "hindi"
    ENGLISH = "english"
    HINGLISH = "hinglish"
    UNKNOWN = "unknown"


class PatternSchema(BaseModel):
    """Schema for successful/unsuccessful patterns."""
    pattern_type: str = Field(default="general", max_length=50)
    trigger: Optional[str] = None
    response: Optional[str] = None
    why_effective: Optional[str] = None
    why_failed: Optional[str] = None
    better_approach: Optional[str] = None
    confidence_score: float = Field(default=0.5, ge=0.0, le=1.0)
    underlying_principle: Optional[str] = None
    counterfactual_outcome: Optional[str] = None

    @field_validator('confidence_score', mode='before')
    @classmethod
    def normalize_confidence(cls, v):
        """Ensure confidence is a valid float between 0 and 1."""
        if v is None:
            return 0.5
        try:
            val = float(v)
            return max(0.0, min(1.0, val))
        except (ValueError, TypeError):
            return 0.5


class ObjectionSchema(BaseModel):
    """Schema for objection handling analysis."""
    objection_type: str = Field(default="general", max_length=50)
    customer_objection: Optional[str] = None
    response_given: Optional[str] = None
    was_successful: bool = False
    effectiveness_score: float = Field(default=0.5, ge=0.0, le=1.0)
    improvement_suggestion: Optional[str] = None


class ClosingTechniqueSchema(BaseModel):
    """Schema for closing technique analysis."""
    technique_name: str = Field(default="unknown", max_length=100)
    when_used: Optional[str] = None
    was_successful: bool = False
    customer_readiness_signals: List[str] = Field(default_factory=list)


class CustomerProfileSchema(BaseModel):
    """Schema for customer profile extracted from conversation."""
    intent: str = Field(default="unknown", max_length=500)
    budget_sensitivity: Optional[str] = Field(default=None)  # TEXT in DB, no limit
    urgency: str = Field(default="unknown", max_length=100)
    language_preference: str = Field(default="unknown", max_length=200)
    communication_style: Optional[str] = Field(default=None, max_length=100)
    trust_level: float = Field(default=0.5, ge=0.0, le=1.0)

    @field_validator('urgency', mode='before')
    @classmethod
    def normalize_urgency(cls, v):
        """Extract enum from explanatory text."""
        if v is None:
            return "unknown"
        v_str = str(v).lower()
        # Extract core urgency level from potentially verbose explanations
        if "high" in v_str or "urgent" in v_str:
            return "high"
        if "medium" in v_str or "moderate" in v_str:
            return "medium"
        if "low" in v_str or "not urgent" in v_str:
            return "low"
        # Truncate if too long (preserve first 100 chars)
        return str(v)[:100] if len(str(v)) > 100 else str(v)

    @field_validator('language_preference', mode='before')
    @classmethod
    def normalize_language(cls, v):
        """Normalize language preference to standard values."""
        if v is None:
            return "unknown"
        v_str = str(v).lower()
        if "hinglish" in v_str:
            return "hinglish"
        if "hindi" in v_str:
            return "hindi"
        if "english" in v_str:
            return "english"
        # Truncate if too long (preserve first 200 chars)
        return str(v)[:200] if len(str(v)) > 200 else str(v)

    @field_validator('trust_level', mode='before')
    @classmethod
    def normalize_trust_level(cls, v):
        """Ensure trust_level is a valid float."""
        if v is None or v == 'N/A' or v == 'n/a':
            return 0.5
        try:
            val = float(v)
            return max(0.0, min(1.0, val))
        except (ValueError, TypeError):
            return 0.5

    @field_validator('intent', mode='before')
    @classmethod
    def normalize_intent(cls, v):
        """Truncate intent to max 500 chars."""
        if v is None:
            return "unknown"
        return str(v)[:500]


class TrainingRecommendationSchema(BaseModel):
    """Schema for AI training recommendations."""
    trigger_phrase: Optional[str] = None
    recommended_response: Optional[str] = None
    reasoning: Optional[str] = None
    priority: str = Field(default="medium", max_length=20)


class HardNegativeSchema(BaseModel):
    """Schema for ULTRATHINK+ Step 7 hard negatives."""
    negative_response: str = Field(max_length=1000)
    why_fails: str = Field(max_length=500)
    failure_type: str = Field(default="unknown", max_length=50)
    trigger_context: Optional[str] = Field(default=None, max_length=500)
    correct_alternative: Optional[str] = Field(default=None, max_length=1000)
    plausibility_score: float = Field(default=0.5, ge=0.0, le=1.0)
    contrastiveness_score: float = Field(default=0.5, ge=0.0, le=1.0)


class ReasoningStepSchema(BaseModel):
    """Schema for individual reasoning chain steps."""
    step: int = Field(default=1)
    element: str = Field(default="", max_length=50)
    content: str = Field(default="", max_length=500)


class ReasoningTraceSchema(BaseModel):
    """Schema for ULTRATHINK+ Step 8 reasoning traces."""
    pattern_reference: Optional[str] = Field(default=None, max_length=200)
    reasoning_chain: List[ReasoningStepSchema] = Field(default_factory=list)
    causal_mechanism: Optional[str] = Field(default=None, max_length=500)
    psychological_principle: Optional[str] = Field(default=None, max_length=50)
    transferability: str = Field(default="medium", max_length=20)
    context_conditions: List[str] = Field(default_factory=list)
    counter_indications: List[str] = Field(default_factory=list)


class AnalysisOutputSchema(BaseModel):
    """
    Validates Claude's analysis output before database storage.

    This is the main schema that wraps all analysis output,
    ensuring proper validation and truncation before storage.
    """
    ultrathink_analysis: Optional[Dict[str, Any]] = None
    successful_patterns: List[PatternSchema] = Field(default_factory=list)
    unsuccessful_patterns: List[PatternSchema] = Field(default_factory=list)
    customer_profile: CustomerProfileSchema = Field(default_factory=CustomerProfileSchema)
    objection_handling: List[ObjectionSchema] = Field(default_factory=list)
    closing_techniques: List[ClosingTechniqueSchema] = Field(default_factory=list)
    key_insights: List[str] = Field(default_factory=list)
    ai_training_recommendations: List[TrainingRecommendationSchema] = Field(default_factory=list)
    step7_hard_negatives: List[HardNegativeSchema] = Field(default_factory=list)
    step8_reasoning_traces: List[ReasoningTraceSchema] = Field(default_factory=list)

    @field_validator('successful_patterns', 'unsuccessful_patterns', mode='before')
    @classmethod
    def limit_patterns(cls, v):
        """Limit array size to prevent memory issues."""
        if v is None:
            return []
        if isinstance(v, list) and len(v) > 50:
            return v[:50]
        return v

    @field_validator('key_insights', mode='before')
    @classmethod
    def truncate_insights(cls, v):
        """Truncate each insight to 500 chars."""
        if v is None:
            return []
        if isinstance(v, list):
            return [str(insight)[:500] for insight in v[:10]]
        return []

    @field_validator('customer_profile', mode='before')
    @classmethod
    def ensure_customer_profile(cls, v):
        """Ensure customer_profile is a dict, handle None."""
        if v is None:
            return {}
        if isinstance(v, dict):
            return v
        return {}

    @field_validator('objection_handling', mode='before')
    @classmethod
    def limit_objections(cls, v):
        """Limit objection array size."""
        if v is None:
            return []
        if isinstance(v, list) and len(v) > 20:
            return v[:20]
        return v

    @field_validator('step7_hard_negatives', mode='before')
    @classmethod
    def limit_hard_negatives(cls, v):
        """Limit hard negatives array size."""
        if v is None:
            return []
        if isinstance(v, list) and len(v) > 10:
            return v[:10]
        return v

    @field_validator('step8_reasoning_traces', mode='before')
    @classmethod
    def limit_reasoning_traces(cls, v):
        """Limit reasoning traces array size."""
        if v is None:
            return []
        if isinstance(v, list) and len(v) > 10:
            return v[:10]
        return v


def validate_analysis_output(raw_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate and normalize Claude's output before storage.

    Args:
        raw_data: Raw analysis output from Claude

    Returns:
        Validated and normalized data dict, safe for database storage
    """
    from pydantic import ValidationError
    import structlog

    logger = structlog.get_logger(__name__)

    try:
        validated = AnalysisOutputSchema.model_validate(raw_data)
        return validated.model_dump()
    except ValidationError as e:
        logger.warning(
            "Analysis output validation failed, applying safe defaults",
            errors=str(e),
            raw_keys=list(raw_data.keys()) if isinstance(raw_data, dict) else "not_dict"
        )
        # Apply safe defaults manually
        return _apply_safe_defaults(raw_data)


def _apply_safe_defaults(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Apply safe defaults for invalid/missing fields.

    Args:
        data: Partially valid data dict

    Returns:
        Data dict with safe defaults applied
    """
    if not isinstance(data, dict):
        data = {}

    profile = data.get("customer_profile", {})
    if not isinstance(profile, dict):
        profile = {}

    return {
        "ultrathink_analysis": data.get("ultrathink_analysis"),
        "successful_patterns": _safe_list(data.get("successful_patterns"), max_items=50),
        "unsuccessful_patterns": _safe_list(data.get("unsuccessful_patterns"), max_items=50),
        "customer_profile": {
            "intent": _truncate(profile.get("intent", "unknown"), 500),
            "budget_sensitivity": _truncate(profile.get("budget_sensitivity"), 2000) if profile.get("budget_sensitivity") else None,
            "urgency": _normalize_enum_field(profile.get("urgency"), ["high", "medium", "low"]),
            "language_preference": _normalize_enum_field(
                profile.get("language_preference"),
                ["hindi", "english", "hinglish"]
            ),
            "communication_style": _truncate(profile.get("communication_style"), 100) if profile.get("communication_style") else None,
            "trust_level": _safe_float(profile.get("trust_level"), default=0.5),
        },
        "objection_handling": _safe_list(data.get("objection_handling"), max_items=20),
        "closing_techniques": _safe_list(data.get("closing_techniques"), max_items=10),
        "key_insights": [_truncate(str(i), 500) for i in _safe_list(data.get("key_insights"), max_items=10)],
        "ai_training_recommendations": _safe_list(data.get("ai_training_recommendations"), max_items=10),
        "step7_hard_negatives": _safe_list(data.get("step7_hard_negatives"), max_items=10),
        "step8_reasoning_traces": _safe_list(data.get("step8_reasoning_traces"), max_items=10),
    }


def _truncate(value: Any, max_length: int) -> str:
    """Truncate a value to max_length, converting to string if needed."""
    if value is None:
        return "unknown"
    s = str(value)
    return s[:max_length] if len(s) > max_length else s


def _safe_list(value: Any, max_items: int = 50) -> List:
    """Ensure value is a list with max items."""
    if value is None:
        return []
    if not isinstance(value, list):
        return []
    return value[:max_items]


def _safe_float(value: Any, default: float = 0.5) -> float:
    """Convert value to float safely."""
    if value is None or value == 'N/A' or value == 'n/a':
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def _normalize_enum_field(value: Any, valid_values: List[str]) -> str:
    """Normalize a value to one of the valid enum values."""
    if value is None:
        return "unknown"
    value_str = str(value).lower()
    for valid in valid_values:
        if valid in value_str:
            return valid
    return "unknown"
