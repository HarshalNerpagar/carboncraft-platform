"""
Batch Embedding Script for Historical Conversations

Processes all 4,119+ historical conversations and generates embeddings using local model.
This is a one-time operation to bootstrap the semantic search system.

Usage:
    docker exec carboncraft_backend python scripts/embed_historical_conversations.py

Cost: $0 (runs locally, no API calls)
Time: ~5-10 minutes for 4,119 conversations
"""

import asyncio
import logging
import sys
from datetime import datetime
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, selectinload
from tqdm.asyncio import tqdm

from app.core.config import settings
from app.models import Conversation, RollingSummary
from app.services.embedding_service import get_embedding_service

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


async def embed_all_conversations():
    """
    Embed all conversations that don't have embeddings yet.

    Processes in batches for efficiency.
    """
    # Create async engine
    engine = create_async_engine(
        settings.database_url,
        echo=False,
        pool_size=5,
        max_overflow=10
    )

    async_session = sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False
    )

    embedding_service = get_embedding_service()

    async with async_session() as db:
        # Count total conversations needing embeddings
        count_stmt = select(func.count(Conversation.id)).where(
            Conversation.summary_embedding.is_(None)
        )
        result = await db.execute(count_stmt)
        total_count = result.scalar()

        logger.info(f"Found {total_count} conversations needing embeddings")

        if total_count == 0:
            logger.info("All conversations already embedded!")
            return

        # Process in batches
        batch_size = 50
        offset = 0

        while offset < total_count:
            # Fetch batch
            stmt = (
                select(Conversation)
                .where(Conversation.summary_embedding.is_(None))
                .options(selectinload(Conversation.rolling_summary))
                .limit(batch_size)
                .offset(offset)
            )

            result = await db.execute(stmt)
            conversations = result.scalars().all()

            if not conversations:
                break

            logger.info(f"Processing batch {offset}-{offset + len(conversations)} of {total_count}")

            # Generate embeddings
            for conv in tqdm(conversations, desc="Embedding conversations"):
                try:
                    # Generate embedding
                    embedding = await embedding_service.embed_conversation(conv, db)

                    # Store embedding
                    conv.summary_embedding = embedding

                except Exception as e:
                    logger.error(f"Failed to embed conversation {conv.id}: {e}")
                    continue

            # Commit batch
            try:
                await db.commit()
                logger.info(f"Committed batch of {len(conversations)} embeddings")
            except Exception as e:
                logger.error(f"Failed to commit batch: {e}")
                await db.rollback()

            offset += batch_size

    logger.info("All conversations embedded successfully!")
    await engine.dispose()


async def verify_embeddings():
    """Verify that embeddings were created correctly."""
    engine = create_async_engine(
        settings.database_url,
        echo=False
    )

    async_session = sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False
    )

    async with async_session() as db:
        # Count conversations with embeddings
        with_embedding = await db.execute(
            select(func.count(Conversation.id)).where(
                Conversation.summary_embedding.isnot(None)
            )
        )
        with_count = with_embedding.scalar()

        # Count total conversations
        total = await db.execute(select(func.count(Conversation.id)))
        total_count = total.scalar()

        logger.info(f"Embeddings: {with_count}/{total_count} conversations ({with_count/total_count*100:.1f}%)")

        # Sample a few embeddings to check dimensions
        stmt = (
            select(Conversation)
            .where(Conversation.summary_embedding.isnot(None))
            .limit(5)
        )
        result = await db.execute(stmt)
        samples = result.scalars().all()

        if samples:
            sample = samples[0]
            if sample.summary_embedding:
                dim = len(sample.summary_embedding)
                logger.info(f"Sample embedding dimension: {dim} (expected: 384)")

                # Check for non-zero embeddings
                non_zero = sum(1 for v in sample.summary_embedding if v != 0.0)
                logger.info(f"Non-zero values: {non_zero}/{dim}")

    await engine.dispose()


async def embed_sample(limit: int = 10):
    """
    Embed a small sample for testing.

    Args:
        limit: Number of conversations to embed
    """
    engine = create_async_engine(
        settings.database_url,
        echo=False
    )

    async_session = sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False
    )

    embedding_service = get_embedding_service()

    async with async_session() as db:
        stmt = (
            select(Conversation)
            .where(Conversation.summary_embedding.is_(None))
            .options(selectinload(Conversation.rolling_summary))
            .limit(limit)
        )

        result = await db.execute(stmt)
        conversations = result.scalars().all()

        logger.info(f"Embedding {len(conversations)} sample conversations")

        for conv in conversations:
            try:
                embedding = await embedding_service.embed_conversation(conv, db)
                conv.summary_embedding = embedding
                logger.info(f"Embedded conversation {conv.id}")
            except Exception as e:
                logger.error(f"Failed to embed {conv.id}: {e}")

        await db.commit()
        logger.info("Sample embeddings complete!")

    await engine.dispose()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Embed historical conversations")
    parser.add_argument(
        "--mode",
        choices=["all", "verify", "sample"],
        default="all",
        help="Operation mode: all (embed all), verify (check status), sample (test with 10)"
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=10,
        help="Number of conversations for sample mode"
    )

    args = parser.parse_args()

    start_time = datetime.now()

    if args.mode == "all":
        logger.info("Starting full embedding process...")
        asyncio.run(embed_all_conversations())
    elif args.mode == "verify":
        logger.info("Verifying embeddings...")
        asyncio.run(verify_embeddings())
    elif args.mode == "sample":
        logger.info(f"Embedding {args.sample_size} sample conversations...")
        asyncio.run(embed_sample(args.sample_size))

    elapsed = (datetime.now() - start_time).total_seconds()
    logger.info(f"Completed in {elapsed:.1f} seconds")
