"""Sales intent and durable follow-up scheduling."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

revision = "customer_pilot_production_001"
down_revision = "customer_pilot_designs_001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("customer_pilot_sessions", sa.Column("lead", JSONB))
    op.create_table("customer_pilot_followups",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_sessions.id"), nullable=False),
        sa.Column("source_run_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_runs.id"), nullable=False, unique=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("delivered_run_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_runs.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_customer_pilot_followups_session_id", "customer_pilot_followups", ["session_id"])
    op.create_index("ix_customer_pilot_followups_status", "customer_pilot_followups", ["status"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM customer_pilot_followups")).scalar():
        raise RuntimeError("Follow-up history exists; disable scheduling instead.")
    op.drop_table("customer_pilot_followups")
    op.drop_column("customer_pilot_sessions", "lead")
