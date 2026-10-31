"""WhatsApp payment approval: one row per payment screenshot shown to the approver.

Revision ID: payment_approvals_001
Revises: ig_bridge_003
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "payment_approvals_001"
down_revision = "ig_bridge_003"
branch_labels = None
depends_on = None


def upgrade():
    ts = lambda name, **kw: sa.Column(name, sa.DateTime(timezone=True), **kw)
    op.create_table(
        "payment_approvals",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("payment_id", UUID(as_uuid=True), sa.ForeignKey("payments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attachment_id", UUID(as_uuid=True), sa.ForeignKey("order_attachments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mode", sa.String(10), nullable=False),
        sa.Column("approver_phone", sa.String(20), nullable=False),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("button_token", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("later_count", sa.Integer(), nullable=False, server_default="0"),
        ts("asked_at"), ts("next_ask_at"), ts("decided_at"),
        sa.Column("provider_message_id", sa.Text()),
        sa.Column("via", sa.String(12)),
        sa.Column("decision_message_id", sa.Text()),
        sa.Column("image_sha256", sa.String(64)),
        sa.Column("error", sa.String(80)),
        ts("created_at", nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("attachment_id", "mode", name="uq_payment_approval_attachment_mode"),
    )
    op.create_index("ix_payment_approvals_status", "payment_approvals", ["status"])
    op.create_index(
        "uq_payment_approval_live_received_sha", "payment_approvals", ["image_sha256"], unique=True,
        postgresql_where=sa.text("status = 'received' AND mode = 'live'"),
    )


def downgrade():
    op.drop_index("uq_payment_approval_live_received_sha", table_name="payment_approvals")
    op.drop_index("ix_payment_approvals_status", table_name="payment_approvals")
    op.drop_table("payment_approvals")
