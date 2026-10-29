"""IG Lead Bridge: campaign metadata on ig_reels (ContentStudio registers each reel it posts).

Revision ID: ig_bridge_003
Revises: ig_bridge_002
"""
from alembic import op
import sqlalchemy as sa

revision = "ig_bridge_003"
down_revision = "ig_bridge_002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ig_reels", sa.Column("reel_slug", sa.Text(), nullable=True))
    op.add_column("ig_reels", sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("ig_reels", sa.Column("is_trial", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    for col in ("is_trial", "posted_at", "reel_slug"):
        op.drop_column("ig_reels", col)
