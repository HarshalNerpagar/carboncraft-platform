"""
Fix Stuck Conversations Migration Script

Fixes conversations stuck in incorrect states:
  A) ai_handled=true but status != closed (stuck in AI handling)
  B) ai_handled=true on closed conversations (stale flag)
  C) needs_attention=true on closed conversations (stale flag)
  D) needs_attention=true where agent already replied (resolved but flag not cleared)

Usage:
  Dry run (default):  python scripts/fix_stuck_conversations.py --dry-run
  Execute:            python scripts/fix_stuck_conversations.py --execute

Run inside Docker:
  docker exec carboncraft_backend python scripts/fix_stuck_conversations.py --dry-run
  docker exec carboncraft_backend python scripts/fix_stuck_conversations.py --execute
"""

import argparse
import asyncio
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text

from app.core.database import async_session_maker


async def count_fix_a(db) -> int:
    """Count conversations with ai_handled=true and status != closed."""
    result = await db.execute(
        text(
            "SELECT COUNT(*) FROM conversations "
            "WHERE ai_handled = true AND status != 'closed'"
        )
    )
    return result.scalar()


async def apply_fix_a(db) -> int:
    """Set ai_handled=false, status=waiting, needs_attention=true for stuck AI conversations."""
    result = await db.execute(
        text(
            "UPDATE conversations "
            "SET ai_handled = false, status = 'waiting', needs_attention = true "
            "WHERE ai_handled = true AND status != 'closed'"
        )
    )
    return result.rowcount


async def count_fix_b(db) -> int:
    """Count closed conversations with ai_handled=true."""
    result = await db.execute(
        text(
            "SELECT COUNT(*) FROM conversations "
            "WHERE ai_handled = true AND status = 'closed'"
        )
    )
    return result.scalar()


async def apply_fix_b(db) -> int:
    """Clear ai_handled flag on closed conversations."""
    result = await db.execute(
        text(
            "UPDATE conversations "
            "SET ai_handled = false "
            "WHERE ai_handled = true AND status = 'closed'"
        )
    )
    return result.rowcount


async def count_fix_c(db) -> int:
    """Count closed conversations with needs_attention=true."""
    result = await db.execute(
        text(
            "SELECT COUNT(*) FROM conversations "
            "WHERE needs_attention = true AND status = 'closed'"
        )
    )
    return result.scalar()


async def apply_fix_c(db) -> int:
    """Clear needs_attention flag on closed conversations."""
    result = await db.execute(
        text(
            "UPDATE conversations "
            "SET needs_attention = false "
            "WHERE needs_attention = true AND status = 'closed'"
        )
    )
    return result.rowcount


async def count_fix_d(db) -> int:
    """Count conversations where agent replied but needs_attention is still true."""
    result = await db.execute(
        text(
            "SELECT COUNT(*) FROM conversations "
            "WHERE needs_attention = true "
            "  AND assigned_to_id IS NOT NULL "
            "  AND last_agent_reply_at IS NOT NULL "
            "  AND last_agent_reply_at >= last_customer_message_at "
            "  AND status != 'closed'"
        )
    )
    return result.scalar()


async def apply_fix_d(db) -> int:
    """Clear needs_attention where agent already replied."""
    result = await db.execute(
        text(
            "UPDATE conversations "
            "SET needs_attention = false "
            "WHERE needs_attention = true "
            "  AND assigned_to_id IS NOT NULL "
            "  AND last_agent_reply_at IS NOT NULL "
            "  AND last_agent_reply_at >= last_customer_message_at "
            "  AND status != 'closed'"
        )
    )
    return result.rowcount


async def main():
    parser = argparse.ArgumentParser(
        description="Fix conversations stuck in incorrect states."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Show what would change without modifying data (default)",
    )
    group.add_argument(
        "--execute",
        action="store_true",
        help="Actually apply the fixes",
    )
    args = parser.parse_args()

    execute = args.execute

    print("=" * 60)
    if execute:
        print("EXECUTE MODE - Changes will be applied")
    else:
        print("DRY RUN MODE - No changes will be made")
    print("=" * 60)

    async with async_session_maker() as db:
        # --- Fix A ---
        count_a = await count_fix_a(db)
        print(f"\nFix A: Stuck AI Handling conversations")
        print(f"  Found: {count_a:,} conversations with ai_handled=true and status != closed")
        print(f"  Action: Set ai_handled=false, status=waiting, needs_attention=true")

        # --- Fix B ---
        count_b = await count_fix_b(db)
        print(f"\nFix B: Stale ai_handled on closed conversations")
        print(f"  Found: {count_b:,} conversations")
        print(f"  Action: Set ai_handled=false")

        # --- Fix C ---
        count_c = await count_fix_c(db)
        print(f"\nFix C: Stuck needs_attention on closed conversations")
        print(f"  Found: {count_c:,} conversations")
        print(f"  Action: Set needs_attention=false")

        # --- Fix D ---
        count_d = await count_fix_d(db)
        print(f"\nFix D: Agent-replied but still needs_attention")
        print(f"  Found: {count_d:,} conversations")
        print(f"  Action: Set needs_attention=false")

        total = count_a + count_b + count_c + count_d
        print(f"\n{'=' * 60}")
        print(f"Total conversations to fix: {total:,}")
        print(f"{'=' * 60}")

        if total == 0:
            print("\nNothing to fix. All conversations are in a valid state.")
            return

        if not execute:
            print("\nRun with --execute to apply changes.")
            return

        # Apply fixes
        print("\nApplying fixes...")

        updated_a = await apply_fix_a(db)
        print(f"  Fix A: Updated {updated_a:,} conversations")

        updated_b = await apply_fix_b(db)
        print(f"  Fix B: Updated {updated_b:,} conversations")

        updated_c = await apply_fix_c(db)
        print(f"  Fix C: Updated {updated_c:,} conversations")

        updated_d = await apply_fix_d(db)
        print(f"  Fix D: Updated {updated_d:,} conversations")

        await db.commit()

        total_updated = updated_a + updated_b + updated_c + updated_d
        print(f"\n{'=' * 60}")
        print(f"DONE - Updated {total_updated:,} conversations")
        print(f"{'=' * 60}")

        # Verification pass
        print("\nVerification (re-counting after fix):")
        verify_a = await count_fix_a(db)
        verify_b = await count_fix_b(db)
        verify_c = await count_fix_c(db)
        verify_d = await count_fix_d(db)
        print(f"  Fix A remaining: {verify_a:,}")
        print(f"  Fix B remaining: {verify_b:,}")
        print(f"  Fix C remaining: {verify_c:,}")
        print(f"  Fix D remaining: {verify_d:,}")

        remaining = verify_a + verify_b + verify_c + verify_d
        if remaining == 0:
            print("\nAll fixes verified successfully.")
        else:
            print(f"\nWARNING: {remaining:,} conversations still need attention.")


if __name__ == "__main__":
    asyncio.run(main())
