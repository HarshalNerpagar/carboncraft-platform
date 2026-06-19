"""Tighten conversations.channel_id/brand_id to NOT NULL

Follow-up to add_brands_channels_001. Apply ONLY after the additive migration is
verified in production and the app is writing channel_id/brand_id on every new
conversation. Fails closed: aborts if any conversation still has a NULL channel_id
or brand_id (never forces NOT NULL over nulls).

Revision ID: brands_channels_notnull_001
Revises: add_brands_channels_001
Create Date: 2026-06-20
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "brands_channels_notnull_001"
down_revision = "add_brands_channels_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    null_count = conn.execute(
        sa.text(
            "SELECT count(*) FROM conversations "
            "WHERE channel_id IS NULL OR brand_id IS NULL"
        )
    ).scalar()
    if null_count and null_count > 0:
        raise RuntimeError(
            f"{null_count} conversations still have a NULL channel_id/brand_id. "
            "Backfill/resolver must populate all rows before tightening to NOT NULL."
        )

    op.alter_column("conversations", "channel_id", nullable=False)
    op.alter_column("conversations", "brand_id", nullable=False)


def downgrade() -> None:
    op.alter_column("conversations", "brand_id", nullable=True)
    op.alter_column("conversations", "channel_id", nullable=True)
