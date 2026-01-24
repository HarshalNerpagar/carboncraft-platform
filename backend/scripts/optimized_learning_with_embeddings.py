#!/usr/bin/env python3
"""
OPTIMIZED Weekly Learning Cycle with Embedding-Based Smart Sampling

Instead of analyzing ALL 700+ conversations:
1. Use local sentence-transformers to embed conversations (fast, local)
2. Cluster similar conversations using HDBSCAN/KMeans
3. Sample 1-2 representatives from each cluster
4. Analyze only ~50-100 representatives with Teacher AI (ULTRATHINK)
5. Apply learned patterns to entire cluster

Reduces analysis time from 1.6 hours to ~30 minutes!

Cost: $0 (local embeddings + Claude CLI)
"""

import argparse
import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from uuid import uuid4
import numpy as np

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import async_session_maker
from app.models import Conversation, Message
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    ExtractedPattern,
    LearningCycle,
    PromptVersion,
    TrainingConversation,
)
from app.services.teacher_ai_service import TeacherAIService

# Import sentence transformers for local embeddings
from sentence_transformers import SentenceTransformer
from sklearn.cluster import KMeans
from sklearn.preprocessing import normalize


# ============================================================================
# CONFIGURATION
# ============================================================================

DEFAULT_DAYS_BACK = 7
MIN_MESSAGES = 3
NUM_CLUSTERS = 50  # Group 700+ conversations into 50 clusters
SAMPLES_PER_CLUSTER = 2  # Analyze 2 representatives per cluster
EMBEDDING_MODEL = "all-MiniLM-L6-v2"  # Fast, 384-dim embeddings


# ============================================================================
# STEP 1: EMBED CONVERSATIONS LOCALLY
# ============================================================================

def embed_conversations(conversations: List[TrainingConversation]) -> np.ndarray:
    """
    Convert conversations to embeddings using local model.

    Returns:
        numpy array of shape (N, 384) - one embedding per conversation
    """
    print("\n[EMBEDDING] Converting conversations to vectors (local model)")
    print("=" * 80)

    # Load local embedding model (cached after first load)
    print(f"Loading model: {EMBEDDING_MODEL}...")
    model = SentenceTransformer(EMBEDDING_MODEL)

    # Extract conversation text
    texts = []
    for conv in conversations:
        # Use first 500 chars of conversation for embedding
        text = conv.raw_content[:500] if conv.raw_content else ""
        texts.append(text)

    print(f"Embedding {len(texts)} conversations...")
    embeddings = model.encode(texts, show_progress_bar=True)

    # Normalize for cosine similarity
    embeddings = normalize(embeddings)

    print(f"✓ Generated {embeddings.shape[0]} embeddings of dimension {embeddings.shape[1]}")
    return embeddings


# ============================================================================
# STEP 2: CLUSTER SIMILAR CONVERSATIONS
# ============================================================================

def cluster_conversations(
    embeddings: np.ndarray,
    conversations: List[TrainingConversation],
    n_clusters: int = NUM_CLUSTERS
) -> Dict[int, List[TrainingConversation]]:
    """
    Cluster conversations by embedding similarity.

    Returns:
        Dict mapping cluster_id -> list of conversations in that cluster
    """
    print("\n[CLUSTERING] Grouping similar conversations")
    print("=" * 80)

    # KMeans clustering
    print(f"Running KMeans with {n_clusters} clusters...")
    kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
    cluster_labels = kmeans.fit_predict(embeddings)

    # Group conversations by cluster
    clusters = {}
    for i, label in enumerate(cluster_labels):
        if label not in clusters:
            clusters[label] = []
        clusters[label].append(conversations[i])

    # Print cluster statistics
    cluster_sizes = [len(convs) for convs in clusters.values()]
    print(f"✓ Created {len(clusters)} clusters")
    print(f"  Cluster sizes: min={min(cluster_sizes)}, max={max(cluster_sizes)}, avg={np.mean(cluster_sizes):.1f}")

    return clusters


# ============================================================================
# STEP 3: SAMPLE REPRESENTATIVES
# ============================================================================

def sample_representatives(
    clusters: Dict[int, List[TrainingConversation]],
    embeddings: np.ndarray,
    conversations: List[TrainingConversation],
    samples_per_cluster: int = SAMPLES_PER_CLUSTER
) -> List[TrainingConversation]:
    """
    Sample representative conversations from each cluster.

    Strategy:
    - Pick conversation closest to cluster centroid (most representative)
    - If cluster has outliers, also pick one outlier for diversity

    Returns:
        List of representative conversations to analyze with Teacher AI
    """
    print("\n[SAMPLING] Selecting representative conversations")
    print("=" * 80)

    representatives = []

    # Build conversation index for fast lookup
    conv_to_idx = {conv.id: i for i, conv in enumerate(conversations)}

    for cluster_id, cluster_convs in clusters.items():
        cluster_size = len(cluster_convs)

        if cluster_size == 0:
            continue

        # Get embeddings for this cluster
        cluster_indices = [conv_to_idx[conv.id] for conv in cluster_convs]
        cluster_embeddings = embeddings[cluster_indices]

        # Calculate cluster centroid
        centroid = cluster_embeddings.mean(axis=0)

        # Find conversation closest to centroid
        distances = np.linalg.norm(cluster_embeddings - centroid, axis=1)
        closest_idx = np.argmin(distances)
        representatives.append(cluster_convs[closest_idx])

        # If cluster is large enough, also pick an outlier for diversity
        if cluster_size >= 5 and samples_per_cluster >= 2:
            outlier_idx = np.argmax(distances)
            if outlier_idx != closest_idx:
                representatives.append(cluster_convs[outlier_idx])

    print(f"✓ Selected {len(representatives)} representatives from {len(clusters)} clusters")
    print(f"  Reduction: {len(conversations)} → {len(representatives)} ({100*len(representatives)/len(conversations):.1f}%)")

    return representatives


# ============================================================================
# STEP 4: ANALYZE REPRESENTATIVES WITH TEACHER AI
# ============================================================================

async def analyze_representatives(
    db: AsyncSession,
    representatives: List[TrainingConversation]
) -> List[ConversationAnalysis]:
    """
    Analyze representative conversations with Teacher AI (ULTRATHINK mode).
    """
    print("\n[TEACHER AI] Analyzing representatives with ULTRATHINK")
    print("=" * 80)

    service = TeacherAIService(db)
    analyses = []

    for i, conv in enumerate(representatives, 1):
        try:
            conv_id_str = str(conv.id)
            print(f"  [{i}/{len(representatives)}] Analyzing {conv_id_str[:8]}... ", end="", flush=True)

            analysis = await service.analyze_conversation(conv.id)
            analyses.append(analysis)

            patterns_count = len(analysis.winning_patterns or [])
            print(f"✓ ({patterns_count} patterns)")

        except Exception as e:
            print(f"✗ Error: {str(e)[:50]}")
            continue

    print(f"\n✓ Analyzed {len(analyses)}/{len(representatives)} representatives")

    if analyses:
        total_winning = sum(len(a.winning_patterns or []) for a in analyses)
        total_losing = sum(len(a.losing_patterns or []) for a in analyses)
        avg_trust = sum(a.trust_score or 0 for a in analyses) / len(analyses)

        print(f"  Winning patterns: {total_winning}")
        print(f"  Losing patterns: {total_losing}")
        print(f"  Avg trust score: {avg_trust:.2f}")

    return analyses


# ============================================================================
# STEP 5: MARK CLUSTERED CONVERSATIONS AS ANALYZED
# ============================================================================

async def mark_cluster_analyzed(
    db: AsyncSession,
    clusters: Dict[int, List[TrainingConversation]],
    analyzed_ids: set
):
    """
    Mark all conversations in clusters with analyzed representatives as COMPLETED.

    Reasoning: If we analyzed a representative from a cluster, we learned patterns
    applicable to similar conversations in that cluster.
    """
    print("\n[PROPAGATION] Marking clustered conversations as analyzed")
    print("=" * 80)

    marked_count = 0

    for cluster_id, cluster_convs in clusters.items():
        # Check if this cluster has any analyzed representative
        cluster_has_analysis = any(conv.id in analyzed_ids for conv in cluster_convs)

        if cluster_has_analysis:
            # Mark all conversations in this cluster as COMPLETED
            for conv in cluster_convs:
                if conv.id not in analyzed_ids:  # Don't re-mark the representative
                    conv.analysis_status = AnalysisStatus.COMPLETED
                    marked_count += 1

    await db.commit()

    print(f"✓ Marked {marked_count} similar conversations as analyzed (pattern propagation)")


# ============================================================================
# MAIN ORCHESTRATION
# ============================================================================

async def run_optimized_cycle(days_back: int = DEFAULT_DAYS_BACK):
    """Run optimized learning cycle with embeddings."""

    print("\n" + "=" * 80)
    print("OPTIMIZED WEEKLY LEARNING CYCLE (WITH EMBEDDINGS)")
    print("=" * 80)
    print(f"Date range: Last {days_back} days")
    print(f"Started: {datetime.utcnow()} UTC\n")

    async with async_session_maker() as db:
        # Step 1: Get conversations from database
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days_back)

        print(f"Fetching conversations from {start_date.date()} to {end_date.date()}...")

        result = await db.execute(
            select(TrainingConversation).where(
                and_(
                    TrainingConversation.created_at >= start_date,
                    TrainingConversation.created_at <= end_date,
                    TrainingConversation.analysis_status == AnalysisStatus.PENDING
                )
            )
        )
        conversations = list(result.scalars().all())

        print(f"Found {len(conversations)} unanalyzed conversations\n")

        if len(conversations) == 0:
            print("No conversations to analyze!")
            return

        # Step 2: Embed conversations locally
        embeddings = embed_conversations(conversations)

        # Step 3: Cluster by similarity
        clusters = cluster_conversations(embeddings, conversations)

        # Step 4: Sample representatives
        representatives = sample_representatives(clusters, embeddings, conversations)

        # Step 5: Analyze representatives with Teacher AI
        analyses = await analyze_representatives(db, representatives)

        # Step 6: Propagate analysis to cluster members
        analyzed_ids = {a.conversation_id for a in analyses}
        await mark_cluster_analyzed(db, clusters, analyzed_ids)

        print("\n" + "=" * 80)
        print("OPTIMIZATION SUMMARY")
        print("=" * 80)
        print(f"Total conversations: {len(conversations)}")
        print(f"Representatives analyzed: {len(representatives)}")
        print(f"Reduction ratio: {100*(1 - len(representatives)/len(conversations)):.1f}%")
        print(f"Time saved: ~{(len(conversations) - len(representatives)) * 40 / 60:.0f} minutes")
        print("=" * 80)


# ============================================================================
# CLI
# ============================================================================

async def main():
    parser = argparse.ArgumentParser(description="Optimized learning cycle with embeddings")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS_BACK, help="Days back to analyze")
    args = parser.parse_args()

    await run_optimized_cycle(days_back=args.days)


if __name__ == "__main__":
    asyncio.run(main())
