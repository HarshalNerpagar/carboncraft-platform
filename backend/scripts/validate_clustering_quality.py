#!/usr/bin/env python3
"""
Validate Clustering Quality: Is embedding-based sampling as good as brute force?

This script checks if conversations in the same cluster actually have:
1. Similar outcomes (conversion vs no conversion)
2. Similar customer behavior
3. Similar AI patterns

If clustering is poor, we're losing valuable information by sampling!
"""

import asyncio
import sys
from pathlib import Path
from typing import Dict, List
import numpy as np
from collections import Counter

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import async_session_maker
from app.models.training import (
    TrainingConversation,
    ConversationAnalysis,
    ConversationOutcome,
    AnalysisStatus
)

# Import clustering tools
from sentence_transformers import SentenceTransformer
from sklearn.cluster import KMeans
from sklearn.preprocessing import normalize


async def validate_clustering():
    """Validate if clustering groups conversations with similar patterns."""

    print("="*80)
    print("CLUSTERING QUALITY VALIDATION")
    print("="*80)
    print()

    async with async_session_maker() as db:
        # Get analyzed conversations from last 7 days
        result = await db.execute(
            select(TrainingConversation).where(
                TrainingConversation.analysis_status == AnalysisStatus.COMPLETED
            ).limit(200)  # Sample 200 for validation
        )
        conversations = list(result.scalars().all())

        print(f"Loaded {len(conversations)} analyzed conversations")
        print()

        # 1. CREATE EMBEDDINGS
        print("[1/4] Creating embeddings...")
        model = SentenceTransformer("all-MiniLM-L6-v2")
        texts = [c.raw_content[:500] if c.raw_content else "" for c in conversations]
        embeddings = normalize(model.encode(texts, show_progress_bar=False))
        print(f"✓ Created {len(embeddings)} embeddings")
        print()

        # 2. CLUSTER
        print("[2/4] Clustering...")
        n_clusters = min(20, len(conversations) // 5)  # Smaller for validation
        kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
        cluster_labels = kmeans.fit_predict(embeddings)

        # Group by cluster
        clusters = {}
        for i, label in enumerate(cluster_labels):
            if label not in clusters:
                clusters[label] = []
            clusters[label].append(conversations[i])

        print(f"✓ Created {len(clusters)} clusters")
        print()

        # 3. LOAD ANALYSES
        print("[3/4] Loading analyses...")
        conv_ids = [c.id for c in conversations]
        analyses_result = await db.execute(
            select(ConversationAnalysis).where(
                ConversationAnalysis.conversation_id.in_(conv_ids)
            )
        )
        analyses = {a.conversation_id: a for a in analyses_result.scalars().all()}
        print(f"✓ Loaded {len(analyses)} analyses")
        print()

        # 4. VALIDATE CLUSTER QUALITY
        print("[4/4] Validating cluster quality...")
        print()

        total_intra_cluster_variance = 0
        total_outcome_consistency = 0
        total_pattern_overlap = 0
        valid_clusters = 0

        for cluster_id, cluster_convs in clusters.items():
            if len(cluster_convs) < 3:  # Skip tiny clusters
                continue

            valid_clusters += 1

            print(f"Cluster #{cluster_id} ({len(cluster_convs)} conversations)")
            print("-" * 60)

            # Get analyses for this cluster
            cluster_analyses = [analyses[c.id] for c in cluster_convs if c.id in analyses]

            if not cluster_analyses:
                print("  ⚠️  No analyses found")
                print()
                continue

            # METRIC 1: Outcome Consistency
            # Do conversations in this cluster have similar outcomes?
            outcomes = []
            for c in cluster_convs:
                if hasattr(c, 'outcome') and c.outcome:
                    outcomes.append(c.outcome.value if hasattr(c.outcome, 'value') else str(c.outcome))

            if outcomes:
                outcome_counts = Counter(outcomes)
                most_common_outcome, count = outcome_counts.most_common(1)[0]
                outcome_consistency = count / len(outcomes)
                total_outcome_consistency += outcome_consistency

                print(f"  Outcome consistency: {outcome_consistency:.1%}")
                print(f"    Most common: {most_common_outcome} ({count}/{len(outcomes)})")
                print(f"    Distribution: {dict(outcome_counts)}")
            else:
                print(f"  Outcome consistency: N/A (no outcomes)")

            # METRIC 2: Trust Score Variance
            # Do conversations have similar trust scores?
            trust_scores = [a.trust_score for a in cluster_analyses if a.trust_score is not None]
            if len(trust_scores) >= 2:
                trust_mean = np.mean(trust_scores)
                trust_std = np.std(trust_scores)
                trust_variance = trust_std / (trust_mean + 0.01)  # Coefficient of variation
                total_intra_cluster_variance += trust_variance

                print(f"  Trust score variance: {trust_variance:.2f}")
                print(f"    Mean: {trust_mean:.2f}, Std: {trust_std:.2f}")
                print(f"    Range: [{min(trust_scores):.2f}, {max(trust_scores):.2f}]")

            # METRIC 3: Pattern Overlap
            # Do conversations share common patterns?
            all_winning_patterns = []
            all_losing_patterns = []

            for a in cluster_analyses:
                if a.winning_patterns:
                    for p in a.winning_patterns:
                        if isinstance(p, dict) and 'pattern_type' in p:
                            all_winning_patterns.append(p['pattern_type'])
                if a.losing_patterns:
                    for p in a.losing_patterns:
                        if isinstance(p, dict) and 'pattern_type' in p:
                            all_losing_patterns.append(p['pattern_type'])

            if all_winning_patterns or all_losing_patterns:
                winning_counts = Counter(all_winning_patterns)
                losing_counts = Counter(all_losing_patterns)

                # Calculate overlap: how many patterns appear in multiple conversations?
                repeated_winning = sum(1 for count in winning_counts.values() if count > 1)
                repeated_losing = sum(1 for count in losing_counts.values() if count > 1)
                total_patterns = len(winning_counts) + len(losing_counts)

                if total_patterns > 0:
                    pattern_overlap = (repeated_winning + repeated_losing) / total_patterns
                    total_pattern_overlap += pattern_overlap

                    print(f"  Pattern overlap: {pattern_overlap:.1%}")
                    print(f"    Winning patterns: {dict(winning_counts.most_common(3))}")
                    print(f"    Losing patterns: {dict(losing_counts.most_common(3))}")

            # METRIC 4: Show sample conversation starters
            print(f"  Sample conversations:")
            for i, c in enumerate(cluster_convs[:3], 1):
                preview = c.raw_content[:100] if c.raw_content else "N/A"
                outcome_str = ""
                if hasattr(c, 'outcome') and c.outcome:
                    outcome_str = f" [{c.outcome.value if hasattr(c.outcome, 'value') else c.outcome}]"
                print(f"    {i}. {preview}...{outcome_str}")

            print()

        # SUMMARY STATISTICS
        print("="*80)
        print("VALIDATION SUMMARY")
        print("="*80)

        if valid_clusters > 0:
            avg_outcome_consistency = total_outcome_consistency / valid_clusters
            avg_trust_variance = total_intra_cluster_variance / valid_clusters
            avg_pattern_overlap = total_pattern_overlap / valid_clusters

            print(f"Clusters validated: {valid_clusters}")
            print()
            print(f"Average outcome consistency: {avg_outcome_consistency:.1%}")
            print(f"  → {'✅ GOOD' if avg_outcome_consistency > 0.7 else '⚠️  POOR'} (>70% = conversations have same outcome)")
            print()
            print(f"Average trust score variance: {avg_trust_variance:.2f}")
            print(f"  → {'✅ GOOD' if avg_trust_variance < 0.5 else '⚠️  POOR'} (<0.5 = similar trust levels)")
            print()
            print(f"Average pattern overlap: {avg_pattern_overlap:.1%}")
            print(f"  → {'✅ GOOD' if avg_pattern_overlap > 0.5 else '⚠️  POOR'} (>50% = shared patterns)")
            print()

            # OVERALL VERDICT
            print("="*80)
            print("VERDICT")
            print("="*80)

            if avg_outcome_consistency > 0.7 and avg_trust_variance < 0.5 and avg_pattern_overlap > 0.5:
                print("✅ CLUSTERING IS EFFECTIVE")
                print()
                print("Conversations in the same cluster have:")
                print("  • Similar outcomes")
                print("  • Similar trust/engagement levels")
                print("  • Shared patterns")
                print()
                print("📊 Embedding-based sampling is VALID - safe to use!")
            elif avg_outcome_consistency > 0.6 or avg_pattern_overlap > 0.4:
                print("⚠️  CLUSTERING IS MODERATE")
                print()
                print("Clusters show some similarity but not perfect.")
                print("Consider:")
                print("  • Increasing representatives per cluster (2-3 instead of 1-2)")
                print("  • Using more clusters (100 instead of 50)")
                print("  • Analyzing outliers separately")
            else:
                print("❌ CLUSTERING IS POOR")
                print()
                print("Conversations in clusters are too different!")
                print("DO NOT use embedding-based sampling - stick to brute force.")
                print()
                print("Possible reasons:")
                print("  • Only using first 500 chars (conversations diverge later)")
                print("  • Wrong clustering algorithm")
                print("  • Need more sophisticated features (outcome, sentiment, etc.)")
        else:
            print("⚠️  Not enough valid clusters for validation")


if __name__ == "__main__":
    asyncio.run(validate_clustering())
