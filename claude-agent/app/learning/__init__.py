"""
Claude Agent Self-Learning System

This module implements a daily learning loop that:
1. Analyzes conversations from the previous day
2. Extracts patterns (success/failure)
3. Analyzes customer psychology
4. Runs A/B test analysis
5. Auto-updates CLAUDE.md with learnings
6. Generates daily reports
"""

from app.learning.conversation_scorer import ConversationScorer, ConversationOutcome
from app.learning.pattern_extractor import PatternExtractor
from app.learning.psychology_analyzer import PsychologyAnalyzer
from app.learning.ab_testing import ABTestManager, ABTestAnalyzer
from app.learning.claude_md_updater import ClaudeMDUpdater
from app.learning.report_generator import ReportGenerator
from app.learning.daily_analyzer import DailyLearningAnalyzer

__all__ = [
    'ConversationScorer',
    'ConversationOutcome',
    'PatternExtractor',
    'PsychologyAnalyzer',
    'ABTestManager',
    'ABTestAnalyzer',
    'ClaudeMDUpdater',
    'ReportGenerator',
    'DailyLearningAnalyzer',
]
