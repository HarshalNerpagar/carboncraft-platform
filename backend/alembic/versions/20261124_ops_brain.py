"""Mira Ops Hub brain: ops_brain_jobs (the queue between the backend and the host Claude Code worker).

Additive only: one new table and one index. Nothing existing is touched; downgrade drops exactly this table.

Revision ID: ops_brain_001
Revises: ops_hub_001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = 'ops_brain_001'
down_revision = 'ops_hub_001'
branch_labels = None
depends_on = None

EMPTY_JSON = sa.text("'{}'::jsonb")


def ts(name, nullable=True, now=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, **({'server_default': sa.func.now()} if now else {}))


def upgrade():
    op.create_table(
        'ops_brain_jobs',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('input', JSONB, nullable=False, server_default=EMPTY_JSON),
        sa.Column('schema_name', sa.String(32), nullable=False),
        sa.Column('status', sa.String(12), nullable=False, server_default='queued'),
        sa.Column('result', JSONB),
        sa.Column('error', sa.Text),
        sa.Column('model', sa.String(48), nullable=False),
        sa.Column('continuation', JSONB, nullable=False, server_default=EMPTY_JSON),
        sa.Column('lease_token', sa.String(64)),
        sa.Column('attempts', sa.Integer, nullable=False, server_default='0'),
        sa.Column('usage', JSONB),
        ts('created_at', False, True),
        ts('expires_at'),
        ts('started_at'),
        ts('finished_at'),
    )
    op.create_index('ix_ops_brain_jobs_status_created', 'ops_brain_jobs', ['status', 'created_at'])


def downgrade():
    op.drop_table('ops_brain_jobs')
