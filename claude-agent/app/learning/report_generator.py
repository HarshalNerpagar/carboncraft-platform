"""
Report Generator - Generate comprehensive daily learning reports.

Creates markdown reports with:
- Summary metrics
- Top objections and drop-off points
- Key insights discovered
- A/B test results
- Recommendations
"""

from datetime import date, datetime
from typing import List, Dict, Any
import structlog

logger = structlog.get_logger(__name__)


class ReportGenerator:
    """Generate daily learning reports."""

    async def generate(
        self,
        analysis_date: date,
        conversations: List[Dict[str, Any]],
        insights: List[Dict[str, Any]],
        ab_results: Dict[str, Any],
        psychology: Dict[str, Any] = None,
        claude_md_changes: List[Dict] = None
    ) -> Dict[str, Any]:
        """
        Generate comprehensive daily report.

        Returns dictionary with all metrics and markdown report.
        """
        # Calculate metrics
        metrics = self._calculate_metrics(conversations)

        # Get top objections
        top_objections = self._get_top_objections(conversations)

        # Get top drop-off points
        top_drop_offs = self._get_top_drop_offs(conversations)

        # Separate insights by type
        success_patterns = [i for i in insights if i.get('insight_type') == 'success_pattern']
        failure_patterns = [i for i in insights if i.get('insight_type') == 'failure_pattern']
        psychology_insights = [i for i in insights if i.get('insight_type') == 'psychology']

        # Generate markdown report
        markdown = self._generate_markdown(
            analysis_date=analysis_date,
            metrics=metrics,
            top_objections=top_objections,
            top_drop_offs=top_drop_offs,
            success_patterns=success_patterns,
            failure_patterns=failure_patterns,
            psychology_insights=psychology_insights,
            ab_results=ab_results,
            psychology=psychology,
            claude_md_changes=claude_md_changes
        )

        return {
            "analysis_date": str(analysis_date),
            "total_conversations": metrics['total'],
            "ai_handled_conversations": metrics['ai_handled'],
            "conversions": metrics['converted'],
            "conversion_rate": metrics['conversion_rate'],
            "hot_leads_lost": metrics['hot_leads_lost'],
            "top_objections": dict(top_objections),
            "top_drop_off_points": dict(top_drop_offs),
            "winning_patterns": [p.get('title') for p in success_patterns[:5]],
            "losing_patterns": [p.get('title') for p in failure_patterns[:5]],
            "customer_sentiment_summary": psychology.get('sentiment_summary') if psychology else None,
            "recommendations": self._generate_recommendations(insights, metrics),
            "claude_md_changes": claude_md_changes,
            "insights_count": len(insights),
            "report_markdown": markdown
        }

    def _calculate_metrics(self, conversations: List[Dict]) -> Dict[str, Any]:
        """Calculate key metrics from conversations."""
        total = len(conversations)

        # Count AI-handled (has AI messages)
        ai_handled = 0
        for conv in conversations:
            messages = conv.get('messages') or []
            if any(m.get('sender_type') == 'ai' for m in messages):
                ai_handled += 1

        # Count by outcome
        outcomes = {}
        for conv in conversations:
            outcome = conv.get('score', {}).get('outcome', 'unknown')
            outcomes[outcome] = outcomes.get(outcome, 0) + 1

        converted = outcomes.get('converted', 0)
        hot_leads_lost = outcomes.get('hot_lead_lost', 0)
        warm_leads_lost = outcomes.get('warm_lead_lost', 0)

        conversion_rate = converted / total if total > 0 else 0

        return {
            'total': total,
            'ai_handled': ai_handled,
            'converted': converted,
            'hot_leads_lost': hot_leads_lost,
            'warm_leads_lost': warm_leads_lost,
            'cold_leads': outcomes.get('cold_lead', 0),
            'support_only': outcomes.get('support_only', 0),
            'escalated': outcomes.get('escalated', 0),
            'conversion_rate': round(conversion_rate, 4),
            'outcomes': outcomes
        }

    def _get_top_objections(self, conversations: List[Dict], limit: int = 5) -> List[tuple]:
        """Get most common objections."""
        objections = {}
        for conv in conversations:
            for obj in conv.get('score', {}).get('objections_raised', []):
                objections[obj] = objections.get(obj, 0) + 1

        return sorted(objections.items(), key=lambda x: x[1], reverse=True)[:limit]

    def _get_top_drop_offs(self, conversations: List[Dict], limit: int = 5) -> List[tuple]:
        """Get most common drop-off points."""
        drop_offs = {}
        for conv in conversations:
            point = conv.get('score', {}).get('drop_off_point')
            if point:
                drop_offs[point] = drop_offs.get(point, 0) + 1

        return sorted(drop_offs.items(), key=lambda x: x[1], reverse=True)[:limit]

    def _generate_recommendations(
        self,
        insights: List[Dict],
        metrics: Dict
    ) -> List[str]:
        """Generate actionable recommendations."""
        recommendations = []

        # Based on metrics
        if metrics['hot_leads_lost'] > metrics['converted']:
            recommendations.append(
                "Focus on buying signal detection - more hot leads lost than converted"
            )

        if metrics['conversion_rate'] < 0.02:
            recommendations.append(
                "Conversion rate below 2% - review objection handling scripts"
            )

        # Based on insights
        high_impact_failures = [
            i for i in insights
            if i.get('insight_type') == 'failure_pattern'
            and i.get('impact_score', 0) > 0.7
        ]
        if high_impact_failures:
            recommendations.append(
                f"Address critical failure pattern: {high_impact_failures[0].get('title')}"
            )

        # Based on objections
        # (Would analyze top objections here)

        return recommendations[:5]

    def _generate_markdown(
        self,
        analysis_date: date,
        metrics: Dict,
        top_objections: List[tuple],
        top_drop_offs: List[tuple],
        success_patterns: List[Dict],
        failure_patterns: List[Dict],
        psychology_insights: List[Dict],
        ab_results: Dict,
        psychology: Dict = None,
        claude_md_changes: List[Dict] = None
    ) -> str:
        """Generate full markdown report."""

        # Format objections
        objections_md = "\n".join([
            f"| {obj} | {count} |"
            for obj, count in top_objections
        ]) if top_objections else "| No objections recorded | - |"

        # Format drop-offs
        drop_offs_md = "\n".join([
            f"| {point} | {count} |"
            for point, count in top_drop_offs
        ]) if top_drop_offs else "| No drop-offs recorded | - |"

        # Format success patterns
        success_md = self._format_patterns(success_patterns, "Success")

        # Format failure patterns
        failure_md = self._format_patterns(failure_patterns, "Failure")

        # Format A/B results
        ab_md = self._format_ab_results(ab_results)

        # Format psychology insights
        psych_md = self._format_psychology(psychology_insights, psychology)

        # Format CLAUDE.md changes
        changes_md = self._format_changes(claude_md_changes)

        return f"""# Daily Learning Report - {analysis_date}

Generated: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

---

## Executive Summary

| Metric | Value |
|--------|-------|
| Total Conversations | {metrics['total']} |
| AI-Handled | {metrics['ai_handled']} |
| **Conversions** | **{metrics['converted']}** |
| **Conversion Rate** | **{metrics['conversion_rate']:.2%}** |
| Hot Leads Lost | {metrics['hot_leads_lost']} |
| Warm Leads Lost | {metrics['warm_leads_lost']} |
| Cold Leads | {metrics['cold_leads']} |

---

## Top Objections

| Objection | Count |
|-----------|-------|
{objections_md}

---

## Top Drop-Off Points

| Drop-Off Point | Count |
|----------------|-------|
{drop_offs_md}

---

## Key Insights

### Success Patterns
{success_md}

### Failure Patterns
{failure_md}

---

## A/B Test Results
{ab_md}

---

## Customer Psychology
{psych_md}

---

## CLAUDE.md Updates
{changes_md}

---

## Recommendations

{self._format_recommendations(metrics, success_patterns, failure_patterns)}

---

*Report generated automatically by Claude Agent Learning System*
"""

    def _format_patterns(self, patterns: List[Dict], pattern_type: str) -> str:
        """Format patterns for markdown."""
        if not patterns:
            return f"No {pattern_type.lower()} patterns identified today."

        lines = []
        for i, p in enumerate(patterns[:5], 1):
            lines.append(f"""
#### {i}. {p.get('title', 'Untitled')} (Impact: {p.get('impact_score', 0):.2f})
- **Category:** {p.get('category', 'N/A')}
- **Description:** {p.get('description', 'N/A')[:200]}
- **Example:** `{p.get('example_response', 'N/A')[:150]}...`
""")
        return "\n".join(lines)

    def _format_ab_results(self, ab_results: Dict) -> str:
        """Format A/B test results."""
        if not ab_results or not ab_results.get('insights'):
            return "No A/B test results available today."

        lines = []
        for insight in ab_results.get('insights', [])[:5]:
            lines.append(f"""
### {insight.get('category', 'Unknown Scenario')}
- **Winner:** {insight.get('title', 'Unknown')}
- **Improvement:** {insight.get('improvement', 'N/A')}
- **Sample Size:** {insight.get('sample_size', 0)}
- **Winning Response:**
```
{insight.get('winning_template', 'N/A')[:200]}...
```
""")
        return "\n".join(lines) if lines else "No significant A/B test winners today."

    def _format_psychology(self, insights: List[Dict], psychology: Dict = None) -> str:
        """Format psychology insights."""
        if not insights and not psychology:
            return "No psychology insights available."

        lines = []

        # Sentiment summary
        if psychology and psychology.get('sentiment_summary'):
            summary = psychology['sentiment_summary']
            lines.append(f"""
### Customer Sentiment
- **Overall:** {summary.get('overall', 'N/A')}
- **Trust Level:** {summary.get('trust_level', 'N/A')}
- **Urgency:** {summary.get('urgency_level', 'N/A')}
- **Price Sensitivity:** {summary.get('price_sensitivity', 'N/A')}
""")

        # Customer personas
        if psychology and psychology.get('customer_personas'):
            lines.append("\n### Customer Personas")
            for persona in psychology['customer_personas'][:3]:
                lines.append(f"""
#### {persona.get('name', 'Unknown')} (~{persona.get('percentage', 0)}%)
- {persona.get('description', 'N/A')}
- **Best Approach:** {persona.get('best_approach', 'N/A')}
""")

        # Pain points
        pain_points = [i for i in insights if i.get('category') == 'pain_point']
        if pain_points:
            lines.append("\n### Top Pain Points")
            for pp in pain_points[:3]:
                lines.append(f"- **{pp.get('title', 'Unknown')}:** {pp.get('description', '')[:100]}")

        return "\n".join(lines) if lines else "No psychology insights available."

    def _format_changes(self, changes: List[Dict] = None) -> str:
        """Format CLAUDE.md changes."""
        if not changes:
            return "No changes made to CLAUDE.md today."

        lines = ["### Changes Applied:"]
        for change in changes[:5]:
            if change.get('section'):
                lines.append(f"- **{change.get('section')}:** {change.get('reason', 'Updated')}")
            elif change.get('title'):
                lines.append(f"- **New Section:** {change.get('title')}")

        return "\n".join(lines)

    def _format_recommendations(
        self,
        metrics: Dict,
        success_patterns: List[Dict],
        failure_patterns: List[Dict]
    ) -> str:
        """Generate recommendations section."""
        recommendations = []

        # Conversion rate recommendation
        if metrics['conversion_rate'] < 0.02:
            recommendations.append("1. **Urgent:** Conversion rate below 2% - review all objection handling")

        # Hot leads lost
        if metrics['hot_leads_lost'] > metrics['converted']:
            recommendations.append("2. **High Priority:** More hot leads lost than converted - focus on buying signal speed")

        # From failure patterns
        if failure_patterns:
            top_failure = failure_patterns[0]
            recommendations.append(
                f"3. **Address:** {top_failure.get('title', 'Unknown issue')} - "
                f"{top_failure.get('description', '')[:100]}"
            )

        # From success patterns
        if success_patterns:
            top_success = success_patterns[0]
            recommendations.append(
                f"4. **Replicate:** {top_success.get('title', 'Unknown pattern')} - "
                f"this approach works well"
            )

        if not recommendations:
            return "- Continue current approach, metrics look stable"

        return "\n".join(recommendations)
