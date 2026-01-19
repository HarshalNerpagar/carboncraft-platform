#!/usr/bin/env python3
"""
Daily Learning Script - Runs via cron at 2 AM IST.

This script orchestrates the self-learning system that:
1. Analyzes yesterday's conversations
2. Extracts patterns and insights
3. Updates CLAUDE.md with learnings
4. Generates daily reports

Crontab entry (add to host or Docker container):
30 20 * * * cd /app && python scripts/run_daily_learning.py >> /app/logs/learning.log 2>&1
(20:30 UTC = 2:00 AM IST)

Can also be run manually:
    python scripts/run_daily_learning.py [--date YYYY-MM-DD]
"""

import asyncio
import sys
import argparse
from datetime import datetime, timedelta
from pathlib import Path

# Add app to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import structlog

# Configure structured logging
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer()
    ],
    wrapper_class=structlog.make_filtering_bound_logger(20),  # INFO level
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(),
)

logger = structlog.get_logger(__name__)


async def main(target_date: datetime = None):
    """Run daily learning analysis."""

    logger.info("=" * 60)
    logger.info("CLAUDE AGENT DAILY LEARNING SYSTEM")
    logger.info("=" * 60)

    if target_date is None:
        target_date = datetime.now() - timedelta(days=1)

    logger.info("Starting analysis", target_date=str(target_date.date()))

    try:
        from app.learning.daily_analyzer import DailyLearningAnalyzer

        analyzer = DailyLearningAnalyzer()
        report = await analyzer.run_daily_analysis(target_date)

        if report:
            logger.info("=" * 60)
            logger.info("ANALYSIS COMPLETE")
            logger.info("=" * 60)
            logger.info("Summary",
                       total_conversations=report['total_conversations'],
                       conversions=report['conversions'],
                       conversion_rate=f"{report['conversion_rate']:.2%}",
                       insights_count=report['insights_count'],
                       claude_md_changes=len(report.get('claude_md_changes') or []))

            # Print recommendations
            if report.get('recommendations'):
                logger.info("Recommendations:")
                for rec in report['recommendations']:
                    logger.info(f"  - {rec}")

            return 0
        else:
            logger.info("No conversations to analyze for this date")
            return 0

    except Exception as e:
        logger.error("Analysis failed", error=str(e), exc_info=True)
        return 1


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description="Run daily learning analysis")
    parser.add_argument(
        '--date',
        type=str,
        help='Target date (YYYY-MM-DD). Defaults to yesterday.',
        default=None
    )
    parser.add_argument(
        '--days-ago',
        type=int,
        help='Number of days ago to analyze. Alternative to --date.',
        default=None
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    target_date = None
    if args.date:
        try:
            target_date = datetime.strptime(args.date, "%Y-%m-%d")
        except ValueError:
            print(f"Invalid date format: {args.date}. Use YYYY-MM-DD.")
            sys.exit(1)
    elif args.days_ago is not None:
        target_date = datetime.now() - timedelta(days=args.days_ago)

    exit_code = asyncio.run(main(target_date))
    sys.exit(exit_code)
