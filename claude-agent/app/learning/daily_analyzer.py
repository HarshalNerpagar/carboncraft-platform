"""
Daily Learning Analyzer - Main orchestrator for the self-learning system.

Runs daily to:
1. Fetch yesterday's conversations
2. Score each conversation
3. Extract patterns
4. Analyze psychology
5. Analyze A/B test results
6. Save insights to database
7. Update CLAUDE.md if significant learnings
8. Generate and save report
"""

import asyncio
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from pathlib import Path
import json
import structlog

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import text

from app.learning.conversation_scorer import ConversationScorer
from app.learning.pattern_extractor import PatternExtractor
from app.learning.psychology_analyzer import PsychologyAnalyzer
from app.learning.ab_testing import ABTestAnalyzer
from app.learning.claude_md_updater import ClaudeMDUpdater
from app.learning.report_generator import ReportGenerator
from app.config import settings

logger = structlog.get_logger(__name__)


class DailyLearningAnalyzer:
    """
    Orchestrates the daily learning process.

    Main entry point for the self-learning system.
    """

    def __init__(self, db_url: str = None):
        """Initialize with database connection."""
        self.db_url = db_url or settings.database_url
        self.engine = None
        self.Session = None

        # Components
        self.scorer = ConversationScorer()
        self.pattern_extractor = PatternExtractor()
        self.psychology_analyzer = PsychologyAnalyzer()
        self.ab_analyzer = None  # Initialized with session
        self.md_updater = None  # Initialized with session
        self.report_generator = ReportGenerator()

    async def initialize(self):
        """Initialize database connection."""
        self.engine = create_async_engine(self.db_url, echo=False)
        self.Session = sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False
        )

    async def close(self):
        """Close database connection."""
        if self.engine:
            await self.engine.dispose()

    async def run_daily_analysis(
        self,
        target_date: datetime = None
    ) -> Optional[Dict[str, Any]]:
        """
        Run complete daily analysis.

        Args:
            target_date: Date to analyze (defaults to yesterday)

        Returns:
            Report dictionary with all analysis results
        """
        if target_date is None:
            target_date = datetime.now() - timedelta(days=1)

        logger.info("Starting daily learning analysis", date=str(target_date.date()))

        try:
            await self.initialize()

            async with self.Session() as db:
                # Initialize components that need DB session
                self.ab_analyzer = ABTestAnalyzer(db)
                self.md_updater = ClaudeMDUpdater(db)

                # Step 1: Fetch conversations
                logger.info("Fetching conversations...")
                conversations = await self._fetch_conversations(db, target_date)
                logger.info(f"Fetched {len(conversations)} conversations")

                if not conversations:
                    logger.info("No conversations to analyze for this date")
                    return None

                # Step 2: Score conversations
                logger.info("Scoring conversations...")
                scored_conversations = await self.scorer.score_all(conversations)
                logger.info("Scoring complete")

                # Step 3: Extract patterns
                logger.info("Extracting patterns...")
                patterns = await self.pattern_extractor.extract(scored_conversations)
                logger.info(f"Found {len(patterns.get('success_patterns', []))} success patterns, "
                           f"{len(patterns.get('failure_patterns', []))} failure patterns")

                # Step 4: Analyze psychology
                logger.info("Analyzing customer psychology...")
                psychology = await self.psychology_analyzer.analyze(scored_conversations)
                logger.info("Psychology analysis complete")

                # Step 5: Analyze A/B tests
                logger.info("Analyzing A/B test results...")
                ab_results = await self.ab_analyzer.analyze_results(target_date)
                logger.info(f"Found {len(ab_results.get('insights', []))} A/B insights")

                # Step 6: Combine all insights
                all_insights = self._combine_insights(patterns, psychology, ab_results)
                logger.info(f"Total insights: {len(all_insights)}")

                # Step 7: Save insights to database
                await self._save_insights(db, target_date.date(), all_insights)

                # Step 8: Update CLAUDE.md if significant learnings
                claude_md_changes = []
                if self._should_update_training(all_insights):
                    logger.info("Applying learnings to CLAUDE.md...")
                    claude_md_changes = await self.md_updater.apply_learnings(all_insights)
                    logger.info(f"Applied {len(claude_md_changes)} changes to CLAUDE.md")

                # Step 9: Generate report
                logger.info("Generating report...")
                report = await self.report_generator.generate(
                    analysis_date=target_date.date(),
                    conversations=scored_conversations,
                    insights=all_insights,
                    ab_results=ab_results,
                    psychology=psychology,
                    claude_md_changes=claude_md_changes
                )

                # Step 10: Save report to database
                await self._save_report(db, report)

                # Step 11: Save report to file
                await self._save_report_file(target_date.date(), report)

                await db.commit()

                logger.info("Daily analysis complete",
                           conversion_rate=report['conversion_rate'],
                           insights=report['insights_count'],
                           changes=len(claude_md_changes))

                return report

        except Exception as e:
            logger.error("Daily analysis failed", error=str(e), exc_info=True)
            raise
        finally:
            await self.close()

    async def _fetch_conversations(
        self,
        db: AsyncSession,
        target_date: datetime
    ) -> List[Dict[str, Any]]:
        """Fetch all conversations from target date with messages."""

        start_of_day = target_date.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_day = target_date.replace(hour=23, minute=59, second=59, microsecond=999999)

        query = text("""
            SELECT
                c.id,
                c.customer_id,
                c.status,
                c.created_at,
                cust.phone,
                cust.name,
                cust.lead_score,
                (
                    SELECT COUNT(*)
                    FROM orders o
                    WHERE o.customer_id = c.customer_id
                    AND o.status NOT IN ('pending', 'cancelled', 'refunded')
                    AND o.created_at BETWEEN :start AND :end_time
                ) as conversions_today,
                (
                    SELECT json_agg(
                        json_build_object(
                            'sender_type', m.sender_type,
                            'content', m.content,
                            'message_type', m.message_type,
                            'created_at', m.created_at
                        ) ORDER BY m.created_at
                    )
                    FROM messages m
                    WHERE m.conversation_id = c.id
                ) as messages
            FROM conversations c
            JOIN customers cust ON c.customer_id = cust.id
            WHERE EXISTS (
                SELECT 1 FROM messages m
                WHERE m.conversation_id = c.id
                AND m.created_at BETWEEN :start AND :end_time
            )
        """)

        result = await db.execute(query, {
            'start': start_of_day,
            'end_time': end_of_day
        })

        rows = result.fetchall()
        return [dict(row._mapping) for row in rows]

    def _combine_insights(
        self,
        patterns: Dict[str, Any],
        psychology: Dict[str, Any],
        ab_results: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Combine all insights into unified list."""
        insights = []

        # Add pattern insights
        insights.extend(patterns.get('success_patterns', []))
        insights.extend(patterns.get('failure_patterns', []))
        insights.extend(patterns.get('missed_opportunities', []))

        # Add psychology insights
        insights.extend(psychology.get('all_insights', []))

        # Add A/B test insights
        insights.extend(ab_results.get('insights', []))

        return insights

    def _should_update_training(self, insights: List[Dict]) -> bool:
        """Determine if insights warrant CLAUDE.md update."""
        # Count high-impact insights
        high_impact = [
            i for i in insights
            if i.get('impact_score', 0) > 0.7
        ]

        # Update if we have at least 2 high-impact insights
        # or at least 5 total insights with average impact > 0.6
        if len(high_impact) >= 2:
            return True

        if len(insights) >= 5:
            avg_impact = sum(i.get('impact_score', 0) for i in insights) / len(insights)
            if avg_impact > 0.6:
                return True

        return False

    async def _save_insights(
        self,
        db: AsyncSession,
        analysis_date,
        insights: List[Dict]
    ):
        """Save insights to database."""
        for insight in insights:
            try:
                await db.execute(
                    text("""
                        INSERT INTO learning_insights
                        (analysis_date, insight_type, category, title, description, evidence, impact_score)
                        VALUES (:date, :type, :category, :title, :description, :evidence, :impact)
                    """),
                    {
                        'date': analysis_date,
                        'type': insight.get('insight_type', 'unknown'),
                        'category': insight.get('category', 'general'),
                        'title': insight.get('title', 'Untitled')[:255],
                        'description': insight.get('description', '')[:5000],
                        'evidence': json.dumps(insight.get('evidence', [])),
                        'impact': insight.get('impact_score', 0.5)
                    }
                )
            except Exception as e:
                logger.error("Failed to save insight", error=str(e))

    async def _save_report(self, db: AsyncSession, report: Dict):
        """Save report to database."""
        try:
            await db.execute(
                text("""
                    INSERT INTO daily_analysis_reports
                    (analysis_date, total_conversations, ai_handled_conversations, conversions,
                     conversion_rate, hot_leads_lost, top_objections, top_drop_off_points,
                     winning_patterns, losing_patterns, customer_sentiment_summary,
                     recommendations, claude_md_changes, report_markdown)
                    VALUES (:date, :total, :ai_handled, :conversions, :rate, :hot_lost,
                            :objections, :drop_offs, :winning, :losing, :sentiment,
                            :recommendations, :changes, :markdown)
                    ON CONFLICT (analysis_date) DO UPDATE SET
                        total_conversations = EXCLUDED.total_conversations,
                        conversions = EXCLUDED.conversions,
                        conversion_rate = EXCLUDED.conversion_rate,
                        report_markdown = EXCLUDED.report_markdown
                """),
                {
                    'date': report['analysis_date'],
                    'total': report['total_conversations'],
                    'ai_handled': report['ai_handled_conversations'],
                    'conversions': report['conversions'],
                    'rate': report['conversion_rate'],
                    'hot_lost': report['hot_leads_lost'],
                    'objections': json.dumps(report['top_objections']),
                    'drop_offs': json.dumps(report['top_drop_off_points']),
                    'winning': json.dumps(report['winning_patterns']),
                    'losing': json.dumps(report['losing_patterns']),
                    'sentiment': json.dumps(report.get('customer_sentiment_summary')),
                    'recommendations': json.dumps(report['recommendations']),
                    'changes': json.dumps(report['claude_md_changes']),
                    'markdown': report['report_markdown']
                }
            )
            logger.info("Report saved to database")
        except Exception as e:
            logger.error("Failed to save report to database", error=str(e))

    async def _save_report_file(self, analysis_date, report: Dict):
        """Save report to markdown file."""
        try:
            reports_dir = Path("/opt/carboncraft/claude-agent/training/learning_history")
            reports_dir.mkdir(parents=True, exist_ok=True)

            report_path = reports_dir / f"{analysis_date}_report.md"
            report_path.write_text(report['report_markdown'])

            logger.info("Report saved to file", path=str(report_path))
        except Exception as e:
            logger.error("Failed to save report file", error=str(e))


async def run_analysis(target_date: datetime = None):
    """Convenience function to run analysis."""
    analyzer = DailyLearningAnalyzer()
    return await analyzer.run_daily_analysis(target_date)
