#!/usr/bin/env python3
"""
Cleanup script to fix conversations with duplicate analysis status.

Marks conversations as COMPLETED if they already have a ConversationAnalysis record.
"""

import asyncio
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import async_session_maker
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    TrainingConversation,
)


async def cleanup_duplicate_analyses():
    """Mark conversations as COMPLETED if they already have analysis."""
    print("Cleaning up duplicate analysis status...")
    print("=" * 80)

    async with async_session_maker() as db:
        # Get all PENDING and PROCESSING conversations
        result = await db.execute(
            select(TrainingConversation).where(
                TrainingConversation.analysis_status.in_([
                    AnalysisStatus.PENDING,
                    AnalysisStatus.PROCESSING
                ])
            )
        )
        pending = result.scalars().all()

        print(f"Found {len(pending)} conversations with PENDING/PROCESSING status")

        fixed = 0
        for conv in pending:
            # Check if analysis exists
            analysis_result = await db.execute(
                select(ConversationAnalysis).where(
                    ConversationAnalysis.conversation_id == conv.id
                )
            )
            existing_analysis = analysis_result.scalar_one_or_none()

            if existing_analysis:
                # Mark as COMPLETED
                conv.analysis_status = AnalysisStatus.COMPLETED
                fixed += 1
                print(f"  Fixed {str(conv.id)[:8]}... (already has analysis)")

        if fixed > 0:
            await db.commit()
            print(f"\n✓ Fixed {fixed} conversations")
        else:
            print("\n✓ No duplicates found")

    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(cleanup_duplicate_analyses())
