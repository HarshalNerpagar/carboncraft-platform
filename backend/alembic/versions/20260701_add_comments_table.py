"""Add comments table for Instagram comment moderation (Comment Sentinel)

Creates the `comments` table that stores every ingested Instagram comment with
its moderation verdict + action, for both real-time (webhook) and sweeper paths.

- Dedup key: unique ig_comment_id
- Repeat-offender key: author_ig_id (IGSID)
- Audit: original text retained even after deletion on Instagram

Additive only; safe to apply online.

Revision ID: add_comments_001
Revises: perf_rebuild_002
Create Date: 2026-07-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "add_comments_001"
down_revision: Union[str, None] = "perf_rebuild_002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COMMENT_STATUS_VALUES = ("pending", "kept", "hidden", "deleted", "review")
COMMENT_RISK_VALUES = (
    "brand_tag",
    "legal_threat",
    "defamation",
    "spam",
    "abuse",
    "lead",
    "fan",
    "safe",
    "unsure",
)


def upgrade() -> None:
    bind = op.get_bind()

    comment_status = postgresql.ENUM(*COMMENT_STATUS_VALUES, name="commentstatus")
    comment_status.create(bind, checkfirst=True)

    comment_risk = postgresql.ENUM(*COMMENT_RISK_VALUES, name="commentriskcategory")
    comment_risk.create(bind, checkfirst=True)

    op.create_table(
        "comments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ig_media_id", sa.String(length=64), nullable=False),
        sa.Column("ig_comment_id", sa.String(length=64), nullable=False),
        sa.Column("parent_ig_comment_id", sa.String(length=64), nullable=True),
        sa.Column("is_reply", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("author_ig_id", sa.String(length=64), nullable=True),
        sa.Column("author_username", sa.String(length=100), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("media_permalink", sa.Text(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(*COMMENT_STATUS_VALUES, name="commentstatus", create_type=False),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "risk_category",
            postgresql.ENUM(*COMMENT_RISK_VALUES, name="commentriskcategory", create_type=False),
            nullable=True,
        ),
        sa.Column("action_taken", sa.String(length=20), nullable=True),
        sa.Column("classified_by", sa.String(length=20), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("contains_brand_tag", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("brand_or_entity", sa.String(length=100), nullable=True),
        sa.Column("llm_reason", sa.Text(), nullable=True),
        sa.Column("comment_created_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("moderated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["channel_id"], ["channels.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index("ix_comments_channel_id", "comments", ["channel_id"])
    op.create_index("ix_comments_ig_media_id", "comments", ["ig_media_id"])
    op.create_index("ix_comments_ig_comment_id", "comments", ["ig_comment_id"], unique=True)
    op.create_index("ix_comments_parent_ig_comment_id", "comments", ["parent_ig_comment_id"])
    op.create_index("ix_comments_author_ig_id", "comments", ["author_ig_id"])
    op.create_index("ix_comments_status", "comments", ["status"])
    op.create_index("ix_comments_created_at", "comments", ["created_at"])
    op.create_index("ix_comments_channel_media", "comments", ["channel_id", "ig_media_id"])
    op.create_index("ix_comments_status_created", "comments", ["status", "created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    op.drop_table("comments")
    postgresql.ENUM(*COMMENT_RISK_VALUES, name="commentriskcategory").drop(bind, checkfirst=True)
    postgresql.ENUM(*COMMENT_STATUS_VALUES, name="commentstatus").drop(bind, checkfirst=True)
