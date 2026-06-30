"""Add comment_brand_denylist to system_settings (Comment Sentinel)

Editable list of Instagram @handles whose tags trigger auto-deletion, on top of
the built-in brand/bank/regulator denylist. Edited from the dashboard.

Revision ID: comment_denylist_001
Revises: add_comments_001
Create Date: 2026-07-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "comment_denylist_001"
down_revision: Union[str, None] = "add_comments_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "system_settings",
        sa.Column("comment_brand_denylist", postgresql.JSONB(), nullable=True, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("system_settings", "comment_brand_denylist")
