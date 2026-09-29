"""Add independent inference attempts and bounded account quota history."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = 'customer_pilot_usage_001'
down_revision = 'message_context_001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('customer_pilot_inference_attempts',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('customer_pilot_sessions.id'), nullable=False),
        sa.Column('run_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('customer_pilot_runs.id')),
        sa.Column('design_job_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('customer_pilot_design_jobs.id')),
        sa.Column('token_sha256', sa.String(64), nullable=False),
        sa.Column('model', sa.String(80), nullable=False),
        sa.Column('workload', sa.String(24), nullable=False),
        sa.Column('outcome', sa.String(16), nullable=False),
        sa.Column('metrics', postgresql.JSONB()),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('reported_at', sa.DateTime(timezone=True)))
    op.create_index('ix_customer_pilot_inference_attempts_session_id', 'customer_pilot_inference_attempts', ['session_id'])
    op.create_index('ix_customer_pilot_inference_attempts_created_at', 'customer_pilot_inference_attempts', ['created_at'])
    op.create_table('customer_pilot_quota_snapshots',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('quota', postgresql.JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index('ix_customer_pilot_quota_snapshots_created_at', 'customer_pilot_quota_snapshots', ['created_at'])


def downgrade():
    op.drop_table('customer_pilot_quota_snapshots')
    op.drop_table('customer_pilot_inference_attempts')
