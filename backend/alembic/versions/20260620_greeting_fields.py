"""Auto-greeting fields: channels.greeting_*, conversations.last_greeted_at

Additive. Enables a deterministic first-touch greeting per channel (WhatsApp vs
Instagram), with per-conversation dedup/cooldown via last_greeted_at.

Revision ID: greeting_fields_001
Revises: widen_ig_message_id_001
Create Date: 2026-06-20
"""

import sqlalchemy as sa
from alembic import op

revision = "greeting_fields_001"
down_revision = "widen_ig_message_id_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "channels",
        sa.Column("greeting_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("channels", sa.Column("greeting_message", sa.Text(), nullable=True))
    op.add_column(
        "conversations",
        sa.Column("last_greeted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("conversations", "last_greeted_at")
    op.drop_column("channels", "greeting_message")
    op.drop_column("channels", "greeting_enabled")
