"""Durable founder-pilot concept-preview jobs."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "customer_pilot_designs_001"
down_revision = "customer_pilot_001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("customer_pilot_design_jobs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("session_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_sessions.id"), nullable=False),
        sa.Column("run_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_runs.id"), nullable=False, unique=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("brief", sa.Text, nullable=False),
        sa.Column("finish_id", sa.String(24), nullable=False),
        sa.Column("lease_token", sa.String(64)),
        sa.Column("leased_until", sa.DateTime(timezone=True)),
        sa.Column("filename", sa.String(100)),
        sa.Column("error", sa.String(80)),
        sa.Column("delivery_run_id", UUID(as_uuid=True), sa.ForeignKey("customer_pilot_runs.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_customer_pilot_design_jobs_session_id", "customer_pilot_design_jobs", ["session_id"])
    op.create_index("ix_customer_pilot_design_jobs_status", "customer_pilot_design_jobs", ["status"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM customer_pilot_design_jobs")).scalar():
        raise RuntimeError("Preview history exists; disable generation instead.")
    op.drop_table("customer_pilot_design_jobs")
