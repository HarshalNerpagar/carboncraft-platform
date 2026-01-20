#!/usr/bin/env python3
"""
CarbonCraft Conversation Intelligence System
Phase 3: Generate Training Insights and Reports

This script generates:
- CONVERSATION_ANALYSIS_REPORT.md - Overall metrics and findings
- LOSING_PATTERNS_REPORT.md - Why conversations failed
- AI_TRAINING_INSIGHTS.md - Actionable recommendations for AI training

Usage:
    docker exec carboncraft_backend python /opt/carboncraft/scripts/generate_insights.py

Prerequisites:
    Run analyze_conversations.py and extract_patterns.py first
"""

import asyncio
import os
import sys
from datetime import datetime
from typing import Dict, List, Optional, Any

sys.path.insert(0, '/opt/carboncraft/backend')

import asyncpg


class InsightsGenerator:
    def __init__(self, db_url: str):
        self.db_url = db_url
        self.pool: Optional[asyncpg.Pool] = None

    async def connect(self):
        self.pool = await asyncpg.create_pool(self.db_url, min_size=2, max_size=10)
        print(f"[OK] Connected to database")

    async def close(self):
        if self.pool:
            await self.pool.close()

    async def generate_all_reports(self):
        """Generate all reports"""
        print("\n" + "="*60)
        print("CARBONCRAFT INSIGHTS GENERATOR")
        print("Phase 3: Generating Training Reports")
        print("="*60 + "\n")

        # Gather all data
        data = await self.gather_data()

        # Generate reports
        await self.generate_conversation_analysis_report(data)
        await self.generate_losing_patterns_report(data)
        await self.generate_training_insights(data)

        print("\n[OK] All reports generated successfully!")
        print("\nReports created:")
        print("  - /tmp/CONVERSATION_ANALYSIS_REPORT.md")
        print("  - /tmp/LOSING_PATTERNS_REPORT.md")
        print("  - /tmp/AI_TRAINING_INSIGHTS.md")

    async def gather_data(self) -> Dict:
        """Gather all analysis data from database"""
        print("[INFO] Gathering analysis data...")

        async with self.pool.acquire() as conn:
            # Overall stats
            stats = await conn.fetchrow("""
                SELECT
                    COUNT(*) as total,
                    COUNT(*) FILTER (WHERE outcome = 'CONVERTED') as converted,
                    COUNT(*) FILTER (WHERE outcome LIKE 'LOST%') as lost_with_objection,
                    COUNT(*) FILTER (WHERE outcome LIKE 'GHOSTED%') as ghosted,
                    AVG(avg_response_time_seconds) as avg_response_time,
                    AVG(total_messages) as avg_messages,
                    AVG(conversation_duration_hours) as avg_duration_hours,
                    COUNT(*) FILTER (WHERE reached_price_discussion) as reached_price,
                    COUNT(*) FILTER (WHERE payment_link_sent) as payment_link_sent,
                    COUNT(*) FILTER (WHERE is_hot_lead) as hot_leads,
                    SUM(order_amount) FILTER (WHERE outcome = 'CONVERTED') as total_revenue
                FROM live_conversation_analysis
            """)

            # Outcome breakdown
            outcomes = await conn.fetch("""
                SELECT outcome, COUNT(*) as count
                FROM live_conversation_analysis
                GROUP BY outcome
                ORDER BY count DESC
            """)

            # Objection frequency
            objections = await conn.fetch("""
                SELECT unnest(objections_detected) as objection, COUNT(*) as count
                FROM live_conversation_analysis
                WHERE objections_detected IS NOT NULL AND array_length(objections_detected, 1) > 0
                GROUP BY 1
                ORDER BY count DESC
            """)

            # Objection conversion rates
            objection_conversion = await conn.fetch("""
                SELECT
                    unnest(objections_detected) as objection,
                    COUNT(*) as total,
                    COUNT(*) FILTER (WHERE outcome = 'CONVERTED') as converted
                FROM live_conversation_analysis
                WHERE objections_detected IS NOT NULL AND array_length(objections_detected, 1) > 0
                GROUP BY 1
                ORDER BY total DESC
            """)

            # Buying signals
            signals = await conn.fetch("""
                SELECT unnest(buying_signals_detected) as signal, COUNT(*) as count
                FROM live_conversation_analysis
                WHERE buying_signals_detected IS NOT NULL AND array_length(buying_signals_detected, 1) > 0
                GROUP BY 1
                ORDER BY count DESC
            """)

            # Stages
            stages = await conn.fetch("""
                SELECT final_stage, COUNT(*) as count
                FROM live_conversation_analysis
                GROUP BY final_stage
                ORDER BY count DESC
            """)

            # Languages
            languages = await conn.fetch("""
                SELECT primary_language, COUNT(*) as count,
                       COUNT(*) FILTER (WHERE outcome = 'CONVERTED') as converted
                FROM live_conversation_analysis
                GROUP BY primary_language
                ORDER BY count DESC
            """)

            # Mistakes
            mistakes = await conn.fetch("""
                SELECT mistake_type, COUNT(*) as count, impact
                FROM agent_mistakes
                GROUP BY mistake_type, impact
                ORDER BY count DESC
            """)

            # Winning patterns
            winning_openings = await conn.fetch("""
                SELECT winning_message, sample_count
                FROM winning_patterns_summary
                WHERE pattern_type = 'OPENING'
                ORDER BY sample_count DESC
                LIMIT 15
            """)

            winning_closings = await conn.fetch("""
                SELECT winning_message, sample_count
                FROM winning_patterns_summary
                WHERE pattern_type = 'CLOSING'
                ORDER BY sample_count DESC
                LIMIT 10
            """)

            objection_handlers = await conn.fetch("""
                SELECT trigger_context, winning_message, sample_count, success_rate
                FROM winning_patterns_summary
                WHERE pattern_type = 'OBJECTION_HANDLER'
                ORDER BY sample_count DESC, success_rate DESC
                LIMIT 20
            """)

            # Response time analysis
            response_times = await conn.fetch("""
                SELECT
                    CASE
                        WHEN avg_response_time_seconds < 60 THEN 'Under 1 min'
                        WHEN avg_response_time_seconds < 300 THEN '1-5 min'
                        WHEN avg_response_time_seconds < 900 THEN '5-15 min'
                        WHEN avg_response_time_seconds < 3600 THEN '15-60 min'
                        ELSE 'Over 1 hour'
                    END as bucket,
                    COUNT(*) as count,
                    COUNT(*) FILTER (WHERE outcome = 'CONVERTED') as converted,
                    CASE
                        WHEN avg_response_time_seconds < 60 THEN 1
                        WHEN avg_response_time_seconds < 300 THEN 2
                        WHEN avg_response_time_seconds < 900 THEN 3
                        WHEN avg_response_time_seconds < 3600 THEN 4
                        ELSE 5
                    END as sort_order
                FROM live_conversation_analysis
                GROUP BY 1, 4
                ORDER BY sort_order
            """)

        return {
            'stats': dict(stats) if stats else {},
            'outcomes': [dict(r) for r in outcomes],
            'objections': [dict(r) for r in objections],
            'objection_conversion': [dict(r) for r in objection_conversion],
            'signals': [dict(r) for r in signals],
            'stages': [dict(r) for r in stages],
            'languages': [dict(r) for r in languages],
            'mistakes': [dict(r) for r in mistakes],
            'winning_openings': [dict(r) for r in winning_openings],
            'winning_closings': [dict(r) for r in winning_closings],
            'objection_handlers': [dict(r) for r in objection_handlers],
            'response_times': [dict(r) for r in response_times],
        }

    async def generate_conversation_analysis_report(self, data: Dict):
        """Generate main analysis report"""
        print("[INFO] Generating CONVERSATION_ANALYSIS_REPORT.md...")

        stats = data['stats']
        total = stats.get('total', 0) or 1  # Avoid division by zero

        report = f"""# CARBONCRAFT CONVERSATION ANALYSIS REPORT

**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
**Analysis Period:** All conversations in database

---

## EXECUTIVE SUMMARY

| Metric | Value |
|--------|-------|
| **Total Conversations Analyzed** | {stats.get('total', 0):,} |
| **Converted** | {stats.get('converted', 0):,} ({stats.get('converted', 0)/total*100:.2f}%) |
| **Lost with Objections** | {stats.get('lost_with_objection', 0):,} ({stats.get('lost_with_objection', 0)/total*100:.2f}%) |
| **Ghosted** | {stats.get('ghosted', 0):,} ({stats.get('ghosted', 0)/total*100:.2f}%) |
| **Hot Leads Identified** | {stats.get('hot_leads', 0):,} |
| **Reached Price Discussion** | {stats.get('reached_price', 0):,} ({stats.get('reached_price', 0)/total*100:.2f}%) |
| **Payment Link Sent** | {stats.get('payment_link_sent', 0):,} ({stats.get('payment_link_sent', 0)/total*100:.2f}%) |

### Response Metrics

| Metric | Value |
|--------|-------|
| **Avg Response Time** | {(stats.get('avg_response_time') or 0)/60:.1f} minutes |
| **Avg Messages per Conversation** | {stats.get('avg_messages') or 0:.1f} |
| **Avg Conversation Duration** | {stats.get('avg_duration_hours') or 0:.1f} hours |
| **Total Revenue** | ₹{stats.get('total_revenue') or 0:,.2f} |

---

## OUTCOME BREAKDOWN

| Outcome | Count | Percentage |
|---------|-------|------------|
"""
        for outcome in data['outcomes']:
            pct = outcome['count'] / total * 100
            report += f"| {outcome['outcome']} | {outcome['count']:,} | {pct:.1f}% |\n"

        report += f"""
---

## OBJECTION FREQUENCY ANALYSIS

| Objection Type | Count | % of All Conversations | Conversion Rate |
|----------------|-------|------------------------|-----------------|
"""
        for obj in data['objection_conversion']:
            pct = obj['total'] / total * 100
            conv_rate = (obj['converted'] / obj['total'] * 100) if obj['total'] > 0 else 0
            report += f"| {obj['objection']} | {obj['total']:,} | {pct:.1f}% | {conv_rate:.1f}% |\n"

        report += f"""
---

## BUYING SIGNALS DETECTED

| Signal Level | Count | % of Conversations |
|--------------|-------|-------------------|
"""
        for sig in data['signals']:
            pct = sig['count'] / total * 100
            report += f"| {sig['signal']} | {sig['count']:,} | {pct:.1f}% |\n"

        report += f"""
---

## CONVERSATION STAGES (Final)

| Stage | Count | % of Total |
|-------|-------|------------|
"""
        for stage in data['stages']:
            pct = stage['count'] / total * 100
            report += f"| {stage['final_stage']} | {stage['count']:,} | {pct:.1f}% |\n"

        report += f"""
---

## LANGUAGE DISTRIBUTION

| Language | Count | % | Conversion Rate |
|----------|-------|---|-----------------|
"""
        for lang in data['languages']:
            pct = lang['count'] / total * 100
            conv_rate = (lang['converted'] / lang['count'] * 100) if lang['count'] > 0 else 0
            report += f"| {lang['primary_language']} | {lang['count']:,} | {pct:.1f}% | {conv_rate:.1f}% |\n"

        report += f"""
---

## RESPONSE TIME VS CONVERSION

| Response Time Bucket | Conversations | Conversions | Conversion Rate |
|---------------------|---------------|-------------|-----------------|
"""
        for rt in data['response_times']:
            conv_rate = (rt['converted'] / rt['count'] * 100) if rt['count'] > 0 else 0
            report += f"| {rt['bucket']} | {rt['count']:,} | {rt['converted']:,} | {conv_rate:.1f}% |\n"

        report += f"""
---

## AGENT MISTAKES IDENTIFIED

| Mistake Type | Count | Impact Level |
|--------------|-------|--------------|
"""
        for m in data['mistakes']:
            report += f"| {m['mistake_type']} | {m['count']:,} | {m['impact']} |\n"

        report += """
---

## KEY FINDINGS

1. **Conversion Rate:** {conv_rate:.2f}% - significantly below target of 15-25%
2. **Price Objection:** Most common objection - needs stronger value proposition
3. **Response Time:** Slow responses correlate with lower conversion
4. **Language:** Hinglish conversations may convert better (verify with larger sample)
5. **Buying Signals:** {hot_lead_pct:.1f}% of conversations showed strong buying signals

---

*Report generated by CarbonCraft Conversation Intelligence System*
""".format(
            conv_rate=stats.get('converted', 0)/total*100,
            hot_lead_pct=stats.get('hot_leads', 0)/total*100
        )

        with open('/tmp/CONVERSATION_ANALYSIS_REPORT.md', 'w') as f:
            f.write(report)

        print("[OK] CONVERSATION_ANALYSIS_REPORT.md generated")

    async def generate_losing_patterns_report(self, data: Dict):
        """Generate losing patterns report"""
        print("[INFO] Generating LOSING_PATTERNS_REPORT.md...")

        report = f"""# CARBONCRAFT LOSING PATTERNS REPORT

**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

This report identifies why conversations failed to convert, providing specific examples and improvement areas.

---

## 1. OUTCOME ANALYSIS

### Why Conversations Failed

| Reason | Count | Key Action |
|--------|-------|------------|
"""
        for outcome in data['outcomes']:
            if outcome['outcome'] != 'CONVERTED':
                action = {
                    'LOST_PRICE': 'Improve value proposition, offer EMI',
                    'LOST_TRUST': 'Add social proof, testimonials',
                    'LOST_TIMING': 'Implement follow-up sequences',
                    'LOST_COMPETITION': 'Highlight unique features',
                    'LOST_OBJECTION': 'Train on objection handling',
                    'GHOSTED': 'Faster responses, engaging questions',
                    'GHOSTED_EARLY': 'Better opening messages',
                }.get(outcome['outcome'], 'Review conversation flow')
                report += f"| {outcome['outcome']} | {outcome['count']:,} | {action} |\n"

        report += f"""
---

## 2. UNRESOLVED OBJECTIONS

These objections led to lost conversions:

| Objection | Failed Handling Count | Conversion Rate | Priority |
|-----------|----------------------|-----------------|----------|
"""
        for obj in data['objection_conversion']:
            conv_rate = (obj['converted'] / obj['total'] * 100) if obj['total'] > 0 else 0
            fail_count = obj['total'] - obj['converted']
            priority = 'HIGH' if conv_rate < 10 and obj['total'] > 50 else 'MEDIUM' if conv_rate < 20 else 'LOW'
            report += f"| {obj['objection']} | {fail_count:,} | {conv_rate:.1f}% | {priority} |\n"

        report += f"""
---

## 3. STAGE DROP-OFF ANALYSIS

Most conversations are lost at these stages:

| Stage | Lost Count | Recommended Action |
|-------|------------|-------------------|
"""
        for stage in data['stages']:
            if stage['final_stage'] != 'PURCHASED':
                action = {
                    'INQUIRY': 'Engage faster, ask qualifying questions',
                    'INTEREST': 'Show social proof, create urgency',
                    'CONSIDERATION': 'Address concerns proactively',
                    'INTENT': 'Close immediately, send payment link',
                    'EVALUATION': 'Follow up persistently',
                }.get(stage['final_stage'], 'Review stage handling')
                report += f"| {stage['final_stage']} | {stage['count']:,} | {action} |\n"

        report += f"""
---

## 4. MISTAKE IMPACT ANALYSIS

| Mistake Type | Occurrences | Impact | Fix |
|--------------|-------------|--------|-----|
"""
        for m in data['mistakes']:
            fix = {
                'SLOW_RESPONSE': 'AI responds in <1 minute',
                'VERY_SLOW_RESPONSE': 'Implement 24/7 AI coverage',
                'NO_FOLLOWUP': 'Automate follow-up sequences',
                'MISSED_BUYING_SIGNAL': 'Train AI on signal detection',
                'INFO_OVERLOAD': 'Shorter, focused messages',
            }.get(m['mistake_type'], 'Review and train')
            report += f"| {m['mistake_type']} | {m['count']:,} | {m['impact']} | {fix} |\n"

        report += f"""
---

## 5. RESPONSE TIME CORRELATION

Slow responses kill conversions:

| Response Time | Conversion Rate | Insight |
|---------------|-----------------|---------|
"""
        for rt in data['response_times']:
            conv_rate = (rt['converted'] / rt['count'] * 100) if rt['count'] > 0 else 0
            insight = ''
            if 'Under 1' in rt['bucket']:
                insight = 'OPTIMAL - fast responses convert best'
            elif '1-5' in rt['bucket']:
                insight = 'GOOD - acceptable response time'
            elif '5-15' in rt['bucket']:
                insight = 'WARNING - conversion starts dropping'
            else:
                insight = 'CRITICAL - too slow, customers leave'
            report += f"| {rt['bucket']} | {conv_rate:.1f}% | {insight} |\n"

        report += """
---

## 6. RECOMMENDATIONS

### Immediate Actions (This Week)

1. **Fix Response Times:** AI must respond within 60 seconds
2. **Price Objection Script:** Create compelling value reframe
3. **Trust Building:** Add testimonials and social proof to responses
4. **Buying Signal Detection:** Never miss a price/order question

### Short-term (This Month)

1. **Follow-up Automation:** Ghost protocol for unresponsive leads
2. **Objection Training:** Practice scripts for top 5 objections
3. **A/B Test Openings:** Find winning first messages
4. **Language Optimization:** Match customer language style

### Long-term (This Quarter)

1. **Conversation AI 2.0:** Implement learnings in system prompt
2. **Predictive Scoring:** Score leads based on conversation patterns
3. **Personalization:** Use customer history for tailored responses
4. **Quality Monitoring:** Track and score every conversation

---

*Report generated by CarbonCraft Conversation Intelligence System*
"""

        with open('/tmp/LOSING_PATTERNS_REPORT.md', 'w') as f:
            f.write(report)

        print("[OK] LOSING_PATTERNS_REPORT.md generated")

    async def generate_training_insights(self, data: Dict):
        """Generate AI training insights"""
        print("[INFO] Generating AI_TRAINING_INSIGHTS.md...")

        stats = data['stats']
        total = stats.get('total', 0) or 1

        report = f"""# CARBONCRAFT AI TRAINING INSIGHTS

**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

This document provides actionable insights for optimizing the AI sales agent based on analysis of {total:,} customer conversations.

---

## 1. CURRENT PERFORMANCE BASELINE

| Metric | Current | Target | Gap |
|--------|---------|--------|-----|
| Conversion Rate | {stats.get('converted', 0)/total*100:.2f}% | 15% | {15 - stats.get('converted', 0)/total*100:.2f}% |
| Avg Response Time | {(stats.get('avg_response_time') or 0)/60:.1f} min | <1 min | {(stats.get('avg_response_time') or 0)/60 - 1:.1f} min |
| Price Discussion Rate | {stats.get('reached_price', 0)/total*100:.1f}% | 50% | {50 - stats.get('reached_price', 0)/total*100:.1f}% |
| Payment Link Conversion | {stats.get('payment_link_sent', 0)/total*100:.1f}% | 30% | - |

---

## 2. TOP OBJECTIONS TO HANDLE (Priority Training)

| Objection | Frequency | Current Conv Rate | Target | Training Priority |
|-----------|-----------|-------------------|--------|-------------------|
"""
        for obj in data['objection_conversion'][:8]:
            conv_rate = (obj['converted'] / obj['total'] * 100) if obj['total'] > 0 else 0
            priority = 'CRITICAL' if conv_rate < 5 else 'HIGH' if conv_rate < 15 else 'MEDIUM'
            target = 25 if priority == 'CRITICAL' else 35 if priority == 'HIGH' else 50
            report += f"| {obj['objection']} | {obj['total']:,} | {conv_rate:.1f}% | {target}% | {priority} |\n"

        report += f"""
---

## 3. WINNING OPENING MESSAGES

These openings led to conversions. Use as templates:

"""
        for i, opening in enumerate(data['winning_openings'][:8], 1):
            report += f"### Opening #{i} (Used {opening['sample_count']} times)\n```\n{opening['winning_message']}\n```\n\n"

        report += f"""
---

## 4. WINNING CLOSING TECHNIQUES

Messages that preceded successful order confirmations:

"""
        for i, closing in enumerate(data['winning_closings'][:6], 1):
            report += f"### Closing #{i} (Used {closing['sample_count']} times)\n```\n{closing['winning_message']}\n```\n\n"

        report += f"""
---

## 5. OBJECTION HANDLING SCRIPTS

Proven responses that resolved objections:

"""
        current_objection = None
        for handler in data['objection_handlers']:
            if handler['trigger_context'] != current_objection:
                current_objection = handler['trigger_context']
                report += f"### {handler['trigger_context']} Objection Handler\n\n"

            success_pct = (handler['success_rate'] or 0) * 100
            report += f"**Success Rate: {success_pct:.0f}% ({handler['sample_count']} samples)**\n"
            report += f"```\n{handler['winning_message'][:400]}\n```\n\n"

        report += f"""
---

## 6. LANGUAGE OPTIMIZATION

| Language | Usage | Conversion | Recommendation |
|----------|-------|------------|----------------|
"""
        for lang in data['languages']:
            conv_rate = (lang['converted'] / lang['count'] * 100) if lang['count'] > 0 else 0
            usage_pct = lang['count'] / total * 100
            rec = 'MATCH customer language' if lang['primary_language'] in ('HINGLISH', 'HINDI') else 'Use conversationally'
            report += f"| {lang['primary_language']} | {usage_pct:.1f}% | {conv_rate:.1f}% | {rec} |\n"

        report += f"""
---

## 7. MUST DO LIST

Based on analysis, the AI MUST:

1. **Respond within 60 seconds** - Slow responses kill {sum(m['count'] for m in data['mistakes'] if 'SLOW' in m['mistake_type']):,} potential conversions
2. **Detect and act on buying signals immediately** - {stats.get('hot_leads', 0):,} hot leads identified but not all converted
3. **Handle PRICE objections with value reframing** - Most common objection ({data['objections'][0]['count'] if data['objections'] else 0:,} occurrences)
4. **Handle TRUST objections with social proof** - Second most impactful objection
5. **Follow up within 4 hours if no response** - {sum(m['count'] for m in data['mistakes'] if 'FOLLOWUP' in m['mistake_type']):,} missed follow-up opportunities
6. **Match customer language** - Use Hinglish when customer does
7. **Close immediately when asked about price/order** - Never leave hot leads waiting
8. **Send payment link proactively** - Only {stats.get('payment_link_sent', 0)/total*100:.1f}% of conversations got payment links

---

## 8. MUST NOT DO LIST

The AI must NEVER:

1. **Leave gaps > 4 hours without follow-up** - Creates ghosting
2. **Ignore price questions** - These are buying signals
3. **Give up after 1-2 messages** - Persistence converts
4. **Send payment links before handling objections** - Build value first
5. **Use pure English if customer uses Hindi/Hinglish** - Adapt to customer
6. **Overwhelm with long messages** - Keep responses concise
7. **Miss buying signals** - Price, order, design questions = CLOSE NOW
8. **Be robotic** - Use natural, friendly tone

---

## 9. SUGGESTED CLAUDE.MD UPDATES

Add these to the system prompt:

### Objection Handling Section
```
PRICE OBJECTION:
- Acknowledge: "I understand budget is important"
- Reframe value: "This is a one-time investment that lasts 5+ years"
- Compare: "₹2,999 / 5 years = ₹50/month for a premium card"
- Social proof: "Over 500 customers have chosen this"
- Offer EMI: "We have EMI options if that helps"

TRUST OBJECTION:
- Acknowledge concern genuinely
- Share testimonials and reviews
- Mention COD option if available
- Offer to share more customer photos
- Emphasize secure payment (Razorpay)
```

### Response Time Rule
```
CRITICAL: Respond within 60 seconds to every customer message.
If customer asks about price/order, close immediately.
```

### Follow-up Protocol
```
If no response for 2 hours → Send gentle follow-up
If no response for 24 hours → Send value reminder
If no response for 48 hours → Final check-in with offer
If no response for 7 days → Move to cold nurture
```

---

## 10. TRAINING DATA RECOMMENDATIONS

For RAG system ingestion:
- Ingest all {stats.get('converted', 0):,} CONVERTED conversations as positive examples
- Tag PRICE objection handling from successful conversations
- Tag TRUST objection handling from successful conversations
- Create FAQ from common questions in CONVERTED conversations

For Prompt Optimization:
- A/B test opening messages from top performers
- Include objection handling scripts in system prompt
- Add buying signal detection rules
- Test shorter vs longer responses

---

## 11. METRICS TO TRACK

| Metric | Current Baseline | 30-Day Target | 90-Day Target |
|--------|-----------------|---------------|---------------|
| Conversion Rate | {stats.get('converted', 0)/total*100:.2f}% | 5% | 15% |
| Avg Response Time | {(stats.get('avg_response_time') or 0)/60:.1f} min | <2 min | <1 min |
| Price Discussion → Conversion | - | 15% | 30% |
| Objection Resolution Rate | - | 40% | 60% |
| Follow-up Compliance | - | 80% | 95% |

---

*Report generated by CarbonCraft Conversation Intelligence System*
*Total tokens analyzed: ~{total * 50:,} (estimated)*
"""

        with open('/tmp/AI_TRAINING_INSIGHTS.md', 'w') as f:
            f.write(report)

        print("[OK] AI_TRAINING_INSIGHTS.md generated")


async def main():
    # Get database URL from environment
    db_url = os.environ.get('DATABASE_URL', '')

    if 'postgresql+asyncpg://' in db_url:
        db_url = db_url.replace('postgresql+asyncpg://', 'postgresql://')

    if not db_url or db_url == 'postgresql://':
        user = os.environ.get('POSTGRES_USER', 'carboncraft')
        password = os.environ.get('POSTGRES_PASSWORD', '')
        host = os.environ.get('POSTGRES_HOST', 'postgres')
        port = os.environ.get('POSTGRES_PORT', '5432')
        db = os.environ.get('POSTGRES_DB', 'carboncraft_db')
        db_url = f'postgresql://{user}:{password}@{host}:{port}/{db}'

    print(f"[INFO] Connecting to database...")

    generator = InsightsGenerator(db_url)

    try:
        await generator.connect()
        await generator.generate_all_reports()
    except Exception as e:
        print(f"[ERROR] Insights generation failed: {e}")
        import traceback
        traceback.print_exc()
        raise
    finally:
        await generator.close()


if __name__ == "__main__":
    asyncio.run(main())
