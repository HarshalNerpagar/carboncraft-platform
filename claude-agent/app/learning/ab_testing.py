"""
A/B Testing Framework - Test different response variants.

Components:
- ABTestManager: Manage variants and select which one to use
- ABTestAnalyzer: Analyze results and find winners
"""

import json
import random
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from uuid import UUID
import structlog

logger = structlog.get_logger(__name__)


# Scenarios that can be A/B tested
AB_TEST_SCENARIOS = [
    "price_objection",
    "trust_objection",
    "nfc_objection",
    "will_think_about_it",
    "greeting",
    "closing_attempt",
    "follow_up",
    "process_explanation"
]


class ABTestManager:
    """Manage A/B test variants and selection."""

    def __init__(self, db_session=None):
        self.db = db_session

    async def get_variant(
        self,
        scenario: str,
        conversation_id: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get a response variant for A/B testing.

        Uses random selection with optional weighting based on past performance.
        """
        if not self.db:
            return None

        try:
            # Get active variants for this scenario
            result = await self.db.execute(
                """
                SELECT id, variant_name, response_template, uses_count, success_count
                FROM response_variants
                WHERE scenario = :scenario AND is_active = TRUE
                """,
                {"scenario": scenario}
            )
            rows = result.fetchall()

            if not rows:
                return None

            # Select variant (weighted by success rate with exploration)
            selected = self._select_variant(rows)

            # Log the selection
            await self._log_selection(
                variant_id=selected['id'],
                conversation_id=conversation_id,
                scenario=scenario
            )

            return {
                "variant_id": str(selected['id']),
                "variant_name": selected['variant_name'],
                "response": selected['response_template']
            }

        except Exception as e:
            logger.error("Failed to get A/B variant", scenario=scenario, error=str(e))
            return None

    def _select_variant(self, variants: List[Dict]) -> Dict:
        """
        Select a variant using epsilon-greedy strategy.

        10% exploration (random), 90% exploitation (best performer).
        """
        if not variants:
            return None

        # Epsilon-greedy: 10% random exploration
        if random.random() < 0.1:
            return random.choice(variants)

        # Calculate success rates
        scored = []
        for v in variants:
            uses = v.get('uses_count', 0) or 1  # Avoid division by zero
            successes = v.get('success_count', 0) or 0
            score = successes / uses
            scored.append((v, score))

        # Select best performer (with tie-breaking randomization)
        scored.sort(key=lambda x: (x[1], random.random()), reverse=True)
        return scored[0][0]

    async def _log_selection(
        self,
        variant_id: str,
        conversation_id: str,
        scenario: str
    ):
        """Log variant selection for tracking."""
        if not self.db:
            return

        try:
            await self.db.execute(
                """
                INSERT INTO ab_test_results (variant_id, conversation_id, scenario)
                VALUES (:variant_id, :conversation_id, :scenario)
                """,
                {
                    "variant_id": variant_id,
                    "conversation_id": conversation_id,
                    "scenario": scenario
                }
            )
        except Exception as e:
            logger.error("Failed to log A/B selection", error=str(e))

    async def record_outcome(
        self,
        variant_id: str,
        conversation_id: str,
        outcome: str,
        customer_response: str = None
    ):
        """Record the outcome of using a variant."""
        if not self.db:
            return

        try:
            # Update the result record
            await self.db.execute(
                """
                UPDATE ab_test_results
                SET outcome = :outcome, customer_response = :customer_response
                WHERE variant_id = :variant_id AND conversation_id = :conversation_id
                """,
                {
                    "outcome": outcome,
                    "customer_response": customer_response,
                    "variant_id": variant_id,
                    "conversation_id": conversation_id
                }
            )

            # Update variant stats
            if outcome in ['converted', 'continued']:
                await self.db.execute(
                    """
                    UPDATE response_variants
                    SET uses_count = uses_count + 1,
                        success_count = success_count + CASE WHEN :is_success THEN 1 ELSE 0 END,
                        updated_at = NOW()
                    WHERE id = :variant_id
                    """,
                    {
                        "variant_id": variant_id,
                        "is_success": outcome == 'converted'
                    }
                )

        except Exception as e:
            logger.error("Failed to record A/B outcome", error=str(e))

    async def create_variant(
        self,
        scenario: str,
        variant_name: str,
        response_template: str
    ) -> Optional[str]:
        """Create a new response variant."""
        if not self.db:
            return None

        try:
            result = await self.db.execute(
                """
                INSERT INTO response_variants (scenario, variant_name, response_template)
                VALUES (:scenario, :variant_name, :response_template)
                RETURNING id
                """,
                {
                    "scenario": scenario,
                    "variant_name": variant_name,
                    "response_template": response_template
                }
            )
            row = result.fetchone()
            return str(row['id']) if row else None

        except Exception as e:
            logger.error("Failed to create variant", error=str(e))
            return None

    async def deactivate_variant(self, variant_id: str):
        """Deactivate an underperforming variant."""
        if not self.db:
            return

        try:
            await self.db.execute(
                """
                UPDATE response_variants
                SET is_active = FALSE, updated_at = NOW()
                WHERE id = :variant_id
                """,
                {"variant_id": variant_id}
            )
        except Exception as e:
            logger.error("Failed to deactivate variant", error=str(e))


class ABTestAnalyzer:
    """Analyze A/B test results and find winners."""

    def __init__(self, db_session=None):
        self.db = db_session

    async def analyze_results(
        self,
        target_date: datetime
    ) -> Dict[str, Any]:
        """
        Analyze A/B test results for the day.

        Returns winning variants and statistical analysis.
        """
        if not self.db:
            return {"analysis": {}, "insights": []}

        start = target_date.replace(hour=0, minute=0, second=0)
        end = target_date.replace(hour=23, minute=59, second=59)

        try:
            result = await self.db.execute(
                """
                SELECT
                    v.scenario,
                    v.variant_name,
                    v.response_template,
                    v.id as variant_id,
                    COUNT(*) as total_uses,
                    COUNT(CASE WHEN r.outcome = 'converted' THEN 1 END) as conversions,
                    COUNT(CASE WHEN r.outcome = 'continued' THEN 1 END) as continued,
                    COUNT(CASE WHEN r.outcome = 'dropped' THEN 1 END) as dropped,
                    COUNT(CASE WHEN r.outcome = 'objected' THEN 1 END) as objected
                FROM ab_test_results r
                JOIN response_variants v ON r.variant_id = v.id
                WHERE r.created_at BETWEEN :start AND :end
                GROUP BY v.scenario, v.variant_name, v.response_template, v.id
                """,
                {"start": start, "end": end}
            )
            rows = result.fetchall()

            return self._analyze_rows(rows)

        except Exception as e:
            logger.error("Failed to analyze A/B results", error=str(e))
            return {"analysis": {}, "insights": []}

    def _analyze_rows(self, rows: List[Dict]) -> Dict[str, Any]:
        """Analyze result rows and find winners."""
        analysis = {}
        insights = []

        # Group by scenario
        for row in rows:
            scenario = row['scenario']
            if scenario not in analysis:
                analysis[scenario] = []

            uses = row['total_uses'] or 1
            conversions = row['conversions'] or 0
            continued = row['continued'] or 0

            conversion_rate = conversions / uses
            continuation_rate = continued / uses

            # Effectiveness score: weighted combination
            effectiveness = conversion_rate * 0.7 + continuation_rate * 0.3

            analysis[scenario].append({
                "variant_id": str(row['variant_id']),
                "variant_name": row['variant_name'],
                "template": row['response_template'][:200] + "..." if len(row['response_template']) > 200 else row['response_template'],
                "uses": uses,
                "conversions": conversions,
                "continued": continued,
                "dropped": row['dropped'] or 0,
                "conversion_rate": round(conversion_rate, 3),
                "continuation_rate": round(continuation_rate, 3),
                "effectiveness_score": round(effectiveness, 3)
            })

        # Find winners and generate insights
        for scenario, variants in analysis.items():
            if len(variants) >= 2:
                # Sort by effectiveness
                sorted_variants = sorted(
                    variants,
                    key=lambda x: x['effectiveness_score'],
                    reverse=True
                )

                winner = sorted_variants[0]
                loser = sorted_variants[-1]

                # Check if winner is significantly better (20%+ improvement)
                if loser['effectiveness_score'] > 0:
                    improvement = (winner['effectiveness_score'] / loser['effectiveness_score'] - 1) * 100
                else:
                    improvement = 100

                if improvement >= 20 and winner['uses'] >= 5:
                    insights.append({
                        "insight_type": "ab_test_result",
                        "category": scenario,
                        "title": f"Winning variant for {scenario}",
                        "description": f"Variant '{winner['variant_name']}' outperforms others by {improvement:.1f}%",
                        "winning_template": winner['template'],
                        "winning_variant_id": winner['variant_id'],
                        "improvement": f"{improvement:.1f}%",
                        "sample_size": winner['uses'],
                        "impact_score": min(0.9, 0.5 + improvement / 100)
                    })

        return {
            "analysis": analysis,
            "insights": insights
        }

    async def get_underperforming_variants(
        self,
        min_uses: int = 20,
        max_effectiveness: float = 0.2
    ) -> List[Dict]:
        """Find variants that should be deactivated."""
        if not self.db:
            return []

        try:
            result = await self.db.execute(
                """
                SELECT
                    id,
                    scenario,
                    variant_name,
                    uses_count,
                    success_count,
                    CASE WHEN uses_count > 0 THEN success_count::float / uses_count ELSE 0 END as success_rate
                FROM response_variants
                WHERE is_active = TRUE
                AND uses_count >= :min_uses
                AND CASE WHEN uses_count > 0 THEN success_count::float / uses_count ELSE 0 END < :max_effectiveness
                """,
                {"min_uses": min_uses, "max_effectiveness": max_effectiveness}
            )

            return [dict(row) for row in result.fetchall()]

        except Exception as e:
            logger.error("Failed to get underperforming variants", error=str(e))
            return []


# Pre-defined response variants for initial A/B testing
INITIAL_VARIANTS = {
    "price_objection": [
        {
            "name": "A_value_focus",
            "template": """Samajh sakta hoon bhai! Dekho, ye ek baar ki investment hai:
- Full metal card, 5+ saal easy use
- Daily Rs.2 se bhi kam aata hai
- GST registered, Nashik office hai

Aapke liye Rs.500 discount de sakta hoon. Proceed kare?"""
        },
        {
            "name": "B_comparison",
            "template": """Haan price thoda zyada lagta hai shuru mein, but compare karo:
- Plastic card: 2 saal max, kharab ho jata hai
- Metal card: 5+ saal, premium feel

Investment per year actually kam hai. Rs.400 discount de sakta hoon bhai!"""
        }
    ],
    "trust_objection": [
        {
            "name": "A_proof_heavy",
            "template": """Bilkul valid concern hai! Proof chahiye?
1. GST: 27CBZPN1073Q1ZL (verify karo gst.gov.in pe)
2. Office: Nashik, Maharashtra (visit bhi kar sakte ho)
3. 6000+ orders complete

Photos approve karke hi final payment lete hain. Fraud ka kya fayda?"""
        },
        {
            "name": "B_logic_focus",
            "template": """Samajh sakta hoon bhai! Logic se socho:
- Tumhara card bina chip bekar hai humko
- Sirf Rs.1000 advance, baaki photos dekh ke
- GST registered company hai

Risk tumhara minimal hai. Try karo?"""
        }
    ],
    "will_think_about_it": [
        {
            "name": "A_soft_urgency",
            "template": """Bilkul, koi pressure nahi! Ek baat batao - koi specific concern hai?

Waise FYI - is week orders zyada hain, thoda delay ho sakta hai baad mein.
Agar decide karo toh batana!"""
        },
        {
            "name": "B_direct_close",
            "template": """Sure bhai! But ek baar socho - kya rok raha hai?
Price? Trust? Quality?

Jo bhi ho batao, solve kar lete hain abhi. Phir sochna nahi padega!"""
        }
    ]
}


async def seed_initial_variants(db_session):
    """Seed initial A/B test variants if none exist."""
    manager = ABTestManager(db_session)

    for scenario, variants in INITIAL_VARIANTS.items():
        for variant in variants:
            try:
                # Check if variant exists
                result = await db_session.execute(
                    """
                    SELECT id FROM response_variants
                    WHERE scenario = :scenario AND variant_name = :name
                    """,
                    {"scenario": scenario, "name": variant['name']}
                )
                if not result.fetchone():
                    await manager.create_variant(
                        scenario=scenario,
                        variant_name=variant['name'],
                        response_template=variant['template']
                    )
                    logger.info("Created A/B variant", scenario=scenario, name=variant['name'])
            except Exception as e:
                logger.error("Failed to seed variant", error=str(e))
