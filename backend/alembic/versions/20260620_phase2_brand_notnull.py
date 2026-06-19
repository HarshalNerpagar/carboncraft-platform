"""Phase 2 follow-up: products/orders/payments.brand_id NOT NULL

Apply only after phase2_brand_commerce_001 is verified in production and the app
is writing brand_id on every new product/order/payment. Fails closed: aborts if
any row still has a NULL brand_id.

Revision ID: phase2_brand_notnull_001
Revises: phase2_brand_commerce_001
Create Date: 2026-06-20
"""

import sqlalchemy as sa
from alembic import op

revision = "phase2_brand_notnull_001"
down_revision = "phase2_brand_commerce_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    for table in ("products", "orders", "payments"):
        null_count = conn.execute(
            sa.text(f"SELECT count(*) FROM {table} WHERE brand_id IS NULL")
        ).scalar()
        if null_count and null_count > 0:
            raise RuntimeError(
                f"{null_count} rows in {table} still have NULL brand_id. "
                "Backfill must populate all rows before tightening to NOT NULL."
            )
        op.alter_column(table, "brand_id", nullable=False)


def downgrade() -> None:
    for table in ("products", "orders", "payments"):
        op.alter_column(table, "brand_id", nullable=True)
