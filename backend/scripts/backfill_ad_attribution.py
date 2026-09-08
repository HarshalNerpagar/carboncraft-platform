"""
Backfill first-touch ad attribution onto conversations that predate the capture.

Every conversation started from a click-to-message ad carries our `[ad:<slug>]`
prefill verbatim in the customer's first message (messages.content is stored
raw), so the history is fully recoverable even though nothing was parsing it
until now. This script reads the EARLIEST prefill-bearing customer message per
conversation and writes first_ad_slug / first_ad_at / first_ad_source='prefill'
onto the conversation and its customer.

Only the prefill path is backfilled: Meta's `referral` object was discarded at
Pydantic validation and never logged, so no historical ad id exists to recover.
Those conversations are exactly the ones the live capture will now upgrade if the
customer clicks again (first_ad_id is left NULL, which is what makes them
eligible).

Idempotent: every write is guarded by `first_ad_at IS NULL`, the same guard the
live capture uses, so a re-run is a no-op and this can never clobber a real-time
attribution that landed while it was running.

Run inside the backend container:
    docker exec carboncraft_backend python scripts/backfill_ad_attribution.py --dry-run
    docker exec carboncraft_backend python scripts/backfill_ad_attribution.py

Usage (inside the backend container):
    docker exec -w /app -e PYTHONPATH=/app carboncraft_backend python scripts/backfill_ad_attribution.py
    docker exec -w /app -e PYTHONPATH=/app carboncraft_backend python scripts/backfill_ad_attribution.py --apply
"""

import argparse
import asyncio
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple
from uuid import UUID

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select, text, update  # noqa: E402

from app.core.database import async_session_maker  # noqa: E402
from app.models.conversation import Conversation  # noqa: E402
from app.models.customer import Customer  # noqa: E402
from app.services.ad_attribution_service import SOURCE_PREFILL, extract_slug  # noqa: E402

# Earliest prefill-bearing customer message per conversation. DISTINCT ON does the
# "first touch" selection in the database; the slug itself is parsed in Python with
# the SAME regex the live capture uses, so the two can never disagree.
EARLIEST_TOUCH_SQL = text(
    """
    SELECT DISTINCT ON (m.conversation_id)
           m.conversation_id,
           c.customer_id,
           m.content,
           m.created_at
    FROM messages m
    JOIN conversations c ON c.id = m.conversation_id
    WHERE m.sender_type = 'customer'
      AND m.content LIKE '%[ad:%'
    ORDER BY m.conversation_id, m.created_at
    """
)


async def run(*, dry_run: bool) -> None:
    async with async_session_maker() as db:
        rows = (await db.execute(EARLIEST_TOUCH_SQL)).all()
        print(f"Messages matching '[ad:' (earliest per conversation): {len(rows)}")

        # (conversation_id, customer_id, slug, touched_at) for every parseable row.
        touches: List[Tuple[UUID, UUID, str, object]] = []
        unparseable = 0
        for conversation_id, customer_id, content, created_at in rows:
            slug = extract_slug(content)
            if not slug:
                # Contains "[ad:" but not a valid slug — a customer typing around
                # the tag. Left alone rather than guessed at.
                unparseable += 1
                continue
            touches.append((conversation_id, customer_id, slug, created_at))

        if not touches:
            print("Nothing to backfill.")
            return

        # A customer can have several ad conversations; theirs is the earliest.
        per_customer: Dict[UUID, Tuple[str, object]] = {}
        for _, customer_id, slug, created_at in touches:
            current = per_customer.get(customer_id)
            if current is None or created_at < current[1]:
                per_customer[customer_id] = (slug, created_at)

        conversation_ids = [t[0] for t in touches]
        attributed_conversations = set(
            (
                await db.execute(
                    select(Conversation.id).where(
                        Conversation.id.in_(conversation_ids),
                        Conversation.first_ad_at.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        attributed_customers = set(
            (
                await db.execute(
                    select(Customer.id).where(
                        Customer.id.in_(list(per_customer)),
                        Customer.first_ad_at.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
        )

        pending_conversations = [t for t in touches if t[0] not in attributed_conversations]
        pending_customers = [
            (customer_id, slug, created_at)
            for customer_id, (slug, created_at) in per_customer.items()
            if customer_id not in attributed_customers
        ]

        by_slug = Counter(slug for _, _, slug, _ in pending_conversations)
        touched_at = sorted(created_at for _, _, _, created_at in pending_conversations)

        if dry_run:
            for conversation_id, _, slug, created_at in pending_conversations:
                print(f"[dry-run] would attribute {conversation_id} -> {slug} @ {created_at}")
        else:
            for conversation_id, _, slug, created_at in pending_conversations:
                await db.execute(
                    update(Conversation)
                    .where(
                        Conversation.id == conversation_id,
                        Conversation.first_ad_at.is_(None),
                    )
                    .values(
                        first_ad_slug=slug,
                        first_ad_at=created_at,
                        first_ad_source=SOURCE_PREFILL,
                    )
                    .execution_options(synchronize_session=False)
                )
            for customer_id, slug, created_at in pending_customers:
                await db.execute(
                    update(Customer)
                    .where(Customer.id == customer_id, Customer.first_ad_at.is_(None))
                    .values(first_ad_slug=slug, first_ad_at=created_at)
                    .execution_options(synchronize_session=False)
                )
            await db.commit()

        verb = "would update" if dry_run else "updated"
        print(f"\nSummary ({'dry-run — nothing written' if dry_run else 'applied'}):")
        print(f"  conversations {verb}: {len(pending_conversations)}")
        print(f"  customers {verb}:     {len(pending_customers)}")
        print(f"  already attributed:   {len(attributed_conversations)} conversations, "
              f"{len(attributed_customers)} customers (left untouched)")
        if unparseable:
            print(f"  '[ad:' without a valid slug: {unparseable} (skipped)")
        if touched_at:
            print(f"  first touch range:    {touched_at[0]} .. {touched_at[-1]}")
        for slug, count in by_slug.most_common():
            print(f"    {slug:<32} {count}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    # Dry-run is the DEFAULT and writing needs --apply, matching the sibling
    # backfills in this directory (fix_foreign_phone_numbers.py,
    # backfill_selected_card_images.py). A backfill that writes when run bare is
    # a footgun on a production inbox.
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the attribution to the DB (default: dry-run, report only)",
    )
    args = parser.parse_args()
    asyncio.run(run(dry_run=not args.apply))


if __name__ == "__main__":
    main()
