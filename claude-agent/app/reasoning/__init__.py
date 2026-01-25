"""
CarbonCraft AI System - Reasoning Module

Advanced reasoning-first architecture for sales conversations.
Implements extended thinking, multi-agent patterns, ReAct framework,
and psychological reasoning for improved conversion rates.

Target: 65%+ conversion rate (from 53%)
Target: <35 messages-to-conversion (from 50.8)
"""

from .scratchpad_processor import ScratchpadStreamProcessor
from .complexity_analyzer import QueryComplexityAnalyzer, ComplexityLevel
from .role_manager import CognitiveRoleManager, CognitiveRole
from .cache_manager import ReasoningCache
from .react_engine import ReActEngine, ReActStep, ReActPlan
from .psychology_engine import PsychologyEngine, PsychologicalPrinciple
from .ethical_guardrails import EthicalGuardrails, GuardrailViolation

__all__ = [
    # Scratchpad processing
    "ScratchpadStreamProcessor",
    # Complexity analysis
    "QueryComplexityAnalyzer",
    "ComplexityLevel",
    # Role management
    "CognitiveRoleManager",
    "CognitiveRole",
    # Caching
    "ReasoningCache",
    # ReAct framework
    "ReActEngine",
    "ReActStep",
    "ReActPlan",
    # Psychology
    "PsychologyEngine",
    "PsychologicalPrinciple",
    # Ethics
    "EthicalGuardrails",
    "GuardrailViolation",
]
