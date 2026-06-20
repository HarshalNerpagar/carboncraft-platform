"""Add ig_history_complete flag to conversations

Additive + reversible. Marks Instagram threads whose historical messages have
been fully backfilled, so the importer can skip them on re-runs.
"""

import sqlalchemy as sa
from alembic import op

revision = "ig_history_complete_001"
down_revision = "customer_profile_picture_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "ig_history_complete",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("conversations", "ig_history_complete")
