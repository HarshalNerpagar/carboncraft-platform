"""
Backfill "Selected card" images onto existing CarbonCraft website catalog orders.

Orders created before the productImage flow (2026-07-20) have no attachment showing
which design the customer bought. This script matches orders.card_design against the
website catalog (designs.json) — by slug, display_name and legacy_name, normalised —
and attaches the design image via the same _attach_product_image helper the live
order-create paths use (host-whitelisted download, idempotent via the "Selected card:"
description marker, never raises).

Run inside the backend container:
    docker cp new-website/lib/data/designs.json carboncraft_backend:/tmp/designs.json
    docker exec carboncraft_backend python scripts/backfill_selected_card_images.py \
        --designs /tmp/designs.json [--apply]

Dry-run by default: prints what would be attached and what can't be matched.
Scope: CarbonCraft website orders that are not delivered/cancelled/refunded, not
custom-design, and have no "Selected card" attachment yet.
"""

import argparse
import asyncio
import json
import sys

from sqlalchemy import select

sys.path.insert(0, "/app")

from app.core.database import async_session_maker  # noqa: E402
from app.models import Brand  # noqa: E402
from app.models.order import CardType, Order, OrderSource, OrderStatus  # noqa: E402
from app.models.order_attachment import OrderAttachment  # noqa: E402
from app.api.website.orders import _attach_product_image  # noqa: E402

SKIP_STATUSES = (OrderStatus.DELIVERED, OrderStatus.CANCELLED, OrderStatus.REFUNDED)

# Legacy card_design values from the old site that no longer match any catalog name,
# each verified by hand against designs.json (2026-07-20) to have exactly ONE
# counterpart. 'goku' is intentionally absent — ambiguous (young-goku vs
# vincent-van-goku), and a wrong image is worse than none.
ALIASES = {
    "bitcoin_studio": "bitcoin",
    "ace_of_spade": "ace_of_spades",
    "millionaire_club": "millionaires_club",
    "apple_card": "apple",
    "moon_&_dagger": "moon_dagger",
}


def _norm(s: str) -> str:
    return s.strip().lower().replace("-", "_").replace(" ", "_")


def build_image_index(designs_path: str) -> dict:
    """name/slug/legacy-name (normalised) -> image URL."""
    with open(designs_path) as f:
        designs = json.load(f)
    index: dict = {}
    for d in designs:
        image = (d.get("images") or {}).get("main")
        if not image:
            continue
        for key in (d.get("slug"), d.get("display_name"), d.get("legacy_name")):
            if key:
                index.setdefault(_norm(key), image)
    return index


async def run(designs_path: str, apply: bool) -> None:
    index = build_image_index(designs_path)
    print(f"Catalog index: {len(index)} name keys")

    async with async_session_maker() as db:
        brand = (
            await db.execute(select(Brand).where(Brand.slug == "carboncraft"))
        ).scalar_one()

        has_image = (
            select(OrderAttachment.id)
            .where(
                OrderAttachment.order_id == Order.id,
                OrderAttachment.description.like("Selected card:%"),
            )
            .exists()
        )
        orders = (
            (
                await db.execute(
                    select(Order)
                    .where(
                        Order.brand_id == brand.id,
                        Order.source == OrderSource.WEBSITE,
                        Order.card_type != CardType.CUSTOM,
                        Order.status.not_in(SKIP_STATUSES),
                        ~has_image,
                    )
                    .order_by(Order.created_at)
                )
            )
            .scalars()
            .all()
        )
        print(f"Candidate orders (active, no selected-card image yet): {len(orders)}")

        matched, unmatched = [], []
        for order in orders:
            key = _norm(order.card_design or "")
            url = index.get(ALIASES.get(key, key))
            (matched if url else unmatched).append((order, url))

        for order, url in matched:
            line = f"  {order.order_number}  {order.status.value:14} {order.card_design!r}"
            if not apply:
                print(f"[dry-run] would attach {line}")
                continue
            await _attach_product_image(db, order, url)
            print(f"[attached] {line}")

        if unmatched:
            print(f"\nNo catalog match for {len(unmatched)} orders (left untouched):")
            for order, _ in unmatched:
                print(f"  {order.order_number}  {order.status.value:14} {order.card_design!r}")

        print(f"\nSummary: {len(matched)} matched, {len(unmatched)} unmatched, apply={apply}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--designs", required=True, help="Path to designs.json")
    parser.add_argument("--apply", action="store_true", help="Attach images (default: dry-run)")
    args = parser.parse_args()
    asyncio.run(run(args.designs, args.apply))
