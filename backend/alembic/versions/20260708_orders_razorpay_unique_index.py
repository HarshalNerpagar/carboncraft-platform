"""Unique partial index on orders.razorpay_order_id (dedupe website + webhook order creation)

Enforces at most ONE order per Razorpay order — the hard DB backstop that stops the
website success-callback and the Razorpay webhook from creating duplicate orders (and
double confirmations) for a single payment. Replaces the plain ix_orders_razorpay_order_id
(the unique partial index also serves equality lookups). Partial (WHERE NOT NULL) so the
many non-website orders are unaffected.

Requires that no duplicate razorpay_order_id rows exist — run the dedupe cleanup first
(backend/scripts/dedupe_website_orders.sql). This migration refuses to run (with a clear
message) while duplicates remain, rather than failing on a raw index build.

Revision ID: razorpay_order_uidx_001
Revises: comment_denylist_001
Create Date: 2026-07-08
"""

from typing import Sequence, Union

from alembic import op

revision: str = "razorpay_order_uidx_001"
down_revision: Union[str, None] = "comment_denylist_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    dupes = conn.exec_driver_sql(
        "SELECT COUNT(*) FROM ("
        "  SELECT razorpay_order_id FROM orders"
        "  WHERE razorpay_order_id IS NOT NULL"
        "  GROUP BY razorpay_order_id HAVING COUNT(*) > 1"
        ") d"
    ).scalar()
    if dupes:
        raise RuntimeError(
            f"{dupes} razorpay_order_id value(s) are still duplicated — run the order "
            "dedupe cleanup (backend/scripts/dedupe_website_orders.sql) before this migration."
        )

    # The unique partial index supersedes the plain lookup index on the same column.
    op.execute("DROP INDEX IF EXISTS ix_orders_razorpay_order_id")
    op.execute(
        "CREATE UNIQUE INDEX uq_orders_razorpay_order_id "
        "ON orders (razorpay_order_id) WHERE razorpay_order_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_orders_razorpay_order_id")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_orders_razorpay_order_id "
        "ON orders (razorpay_order_id)"
    )
