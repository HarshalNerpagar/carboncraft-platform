"""Add a disabled-by-default, founder-only customer support pilot."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

revision = "customer_pilot_001"
down_revision = "dtdc_outbound_001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("system_settings", sa.Column("customer_pilot", JSONB, nullable=True))
    op.create_table("customer_pilot_sessions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("conversation_id", UUID(as_uuid=True), sa.ForeignKey("conversations.id"), nullable=False, unique=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("owner", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("last_error", sa.String(80)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True)),
        sa.Column("last_reply_at", sa.DateTime(timezone=True)))
    op.create_table("customer_pilot_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_sessions.id"), nullable=False),
        sa.Column("message_id", UUID(as_uuid=True), sa.ForeignKey("messages.id"), nullable=False, unique=True),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("lease_token", sa.String(64)),
        sa.Column("leased_until", sa.DateTime(timezone=True)),
        sa.Column("proposal", JSONB), sa.Column("quote", JSONB),
        sa.Column("error", sa.String(80)), sa.Column("latency_ms", sa.Integer),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_customer_pilot_runs_session_id", "customer_pilot_runs", ["session_id"])
    op.create_index("ix_customer_pilot_runs_status", "customer_pilot_runs", ["status"])
    op.create_table("customer_pilot_tasks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_sessions.id"), nullable=False),
        sa.Column("run_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_runs.id"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False), sa.Column("title", sa.String(120), nullable=False),
        sa.Column("summary", sa.Text, nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("resolution_note", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_customer_pilot_tasks_session_id", "customer_pilot_tasks", ["session_id"])
    op.create_table("customer_pilot_outbound",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_runs.id"), nullable=False),
        sa.Column("ordinal", sa.Integer, nullable=False), sa.Column("payload", JSONB, nullable=False),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("provider_id", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("run_id", "ordinal", name="uq_pilot_outbound_ordinal"))
    op.create_index("ix_customer_pilot_outbound_run_id", "customer_pilot_outbound", ["run_id"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM customer_pilot_runs")).scalar():
        raise RuntimeError("Pilot history exists. Disable the pilot instead of deleting its audit trail.")
    for name in ("customer_pilot_outbound", "customer_pilot_tasks", "customer_pilot_runs", "customer_pilot_sessions"):
        op.drop_table(name)
    op.drop_column("system_settings", "customer_pilot")
