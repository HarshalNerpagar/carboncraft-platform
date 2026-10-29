"""IG Lead Bridge: Instagram ids are long (a message id is ~170 characters).

The first live send stored nothing because its message id did not fit in
VARCHAR(160), and every DM failed to plan because its idem key did not fit in
VARCHAR(120). Ids are now TEXT.

Revision ID: ig_bridge_002
Revises: ig_bridge_001
"""
from alembic import op
import sqlalchemy as sa

revision = "ig_bridge_002"
down_revision = "ig_bridge_001"
branch_labels = None
depends_on = None

_COLUMNS = {
    "ig_bridge_actions": ["idem_key", "author_id", "comment_id", "message_mid", "media_id", "provider_message_id"],
    "ig_handoffs": ["author_id", "media_id"],
}


def upgrade():
    for table, cols in _COLUMNS.items():
        for col in cols:
            op.alter_column(table, col, type_=sa.Text())


def downgrade():
    pass  # widening only; narrowing could truncate real ids
