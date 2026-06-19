"""Widen messages.instagram_message_id to 255 (IG mids are long)

Instagram message ids (mid) are ~150+ char base64-ish strings; String(100) caused
StringDataRightTruncationError on the first real DM. Widening a varchar length is a
metadata-only change in Postgres.

Revision ID: widen_ig_message_id_001
Revises: phase3_instagram_identity_001
Create Date: 2026-06-20
"""

import sqlalchemy as sa
from alembic import op

revision = "widen_ig_message_id_001"
down_revision = "phase3_instagram_identity_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "messages",
        "instagram_message_id",
        existing_type=sa.String(100),
        type_=sa.String(255),
        existing_nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "messages",
        "instagram_message_id",
        existing_type=sa.String(255),
        type_=sa.String(100),
        existing_nullable=True,
    )
