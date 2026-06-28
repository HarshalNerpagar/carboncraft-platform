"""team-performance rebuild: message authorship, presence, snapshot brand/channel

Additive, online-safe schema for the rebuilt agent-performance system:
  * messages.agent_id      -> keystone for per-agent attribution (NULL = automation)
  * agents.last_seen_at    -> real presence heartbeat (replaces stale is_online)
  * agent_presence_sessions-> online-time / active-hours / occupancy
  * agent_performance_snapshots: brand/channel slice + conversion/cash columns
  * supporting composite indexes for the KPI grouped queries

Revision ID: perf_rebuild_001
Revises: print_jobs_001
Create Date: 2026-06-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "perf_rebuild_001"
down_revision: Union[str, None] = "print_jobs_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- messages.agent_id (the keystone) -----------------------------------
    op.add_column(
        "messages",
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_messages_agent_id", "messages", "agents", ["agent_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_messages_agent_id", "messages", ["agent_id"])
    # Most KPI queries are GROUP BY agent over a date window.
    op.create_index("ix_messages_agent_created", "messages", ["agent_id", "created_at"])

    # --- agents.last_seen_at (presence heartbeat) ---------------------------
    op.add_column(
        "agents",
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
    )

    # --- agent_presence_sessions --------------------------------------------
    op.create_table(
        "agent_presence_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_presence_sessions_agent_id", "agent_presence_sessions", ["agent_id"])
    op.create_index("ix_agent_presence_sessions_started_at", "agent_presence_sessions", ["started_at"])
    op.create_index("ix_presence_agent_started", "agent_presence_sessions", ["agent_id", "started_at"])

    # --- agent_performance_snapshots: brand/channel + conversion/cash --------
    # Table is empty (never populated), so reshaping it is trivial & safe.
    op.add_column("agent_performance_snapshots", sa.Column("brand_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("agent_performance_snapshots", sa.Column("channel", sa.String(length=20), nullable=True))
    op.add_column("agent_performance_snapshots", sa.Column("conversations_handled", sa.Integer(), server_default="0", nullable=False))
    op.add_column("agent_performance_snapshots", sa.Column("new_chats_engaged", sa.Integer(), server_default="0", nullable=False))
    op.add_column("agent_performance_snapshots", sa.Column("paid_orders", sa.Integer(), server_default="0", nullable=False))
    op.add_column("agent_performance_snapshots", sa.Column("advance_collected", sa.Numeric(12, 2), server_default="0", nullable=False))
    op.create_foreign_key(
        "fk_aps_brand_id", "agent_performance_snapshots", "brands", ["brand_id"], ["id"], ondelete="CASCADE"
    )
    op.alter_column("agent_performance_snapshots", "revenue_generated", type_=sa.Numeric(12, 2), existing_nullable=False)
    # Swap the unique key to include brand+channel (one row per agent/day/brand/channel).
    op.drop_constraint("uq_agent_date_snapshot", "agent_performance_snapshots", type_="unique")
    op.create_unique_constraint(
        "uq_agent_date_brand_channel_snapshot",
        "agent_performance_snapshots",
        ["agent_id", "date", "brand_id", "channel"],
    )

    # --- supporting composite indexes for KPI slicing -----------------------
    op.create_index(
        "ix_conversations_brand_channel_reply",
        "conversations",
        ["brand_id", "channel", "last_agent_reply_at"],
    )
    op.create_index(
        "ix_orders_creator_created_brand",
        "orders",
        ["created_by_agent_id", "created_at", "brand_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_orders_creator_created_brand", table_name="orders")
    op.drop_index("ix_conversations_brand_channel_reply", table_name="conversations")

    op.drop_constraint("uq_agent_date_brand_channel_snapshot", "agent_performance_snapshots", type_="unique")
    op.create_unique_constraint("uq_agent_date_snapshot", "agent_performance_snapshots", ["agent_id", "date"])
    op.alter_column("agent_performance_snapshots", "revenue_generated", type_=sa.Numeric(10, 2), existing_nullable=False)
    op.drop_constraint("fk_aps_brand_id", "agent_performance_snapshots", type_="foreignkey")
    for col in ("advance_collected", "paid_orders", "new_chats_engaged", "conversations_handled", "channel", "brand_id"):
        op.drop_column("agent_performance_snapshots", col)

    op.drop_index("ix_presence_agent_started", table_name="agent_presence_sessions")
    op.drop_index("ix_agent_presence_sessions_started_at", table_name="agent_presence_sessions")
    op.drop_index("ix_agent_presence_sessions_agent_id", table_name="agent_presence_sessions")
    op.drop_table("agent_presence_sessions")

    op.drop_column("agents", "last_seen_at")

    op.drop_index("ix_messages_agent_created", table_name="messages")
    op.drop_index("ix_messages_agent_id", table_name="messages")
    op.drop_constraint("fk_messages_agent_id", "messages", type_="foreignkey")
    op.drop_column("messages", "agent_id")
