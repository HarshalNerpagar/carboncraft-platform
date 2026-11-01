"""Mira's self-evolving memory: lessons taught in the panel or proposed by her own review.

Additive only: one new table, nothing existing is touched. Safe to apply by hand.

Revision ID: pilot_lessons_001
Revises: payment_approvals_001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'pilot_lessons_001'
down_revision = 'payment_approvals_001'
branch_labels = None
depends_on = None


def upgrade():
    ts = lambda name, **kw: sa.Column(name, sa.DateTime(timezone=True), **kw)
    op.create_table('customer_pilot_lessons',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('situation', sa.String(200), nullable=False),
        sa.Column('lesson', sa.String(470), nullable=False),
        sa.Column('stages', postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column('source', sa.String(20), nullable=False),
        sa.Column('source_session_id', postgresql.UUID(as_uuid=True)),
        sa.Column('source_entry_id', postgresql.UUID(as_uuid=True)),
        sa.Column('created_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('agents.id')),
        sa.Column('reviewed_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('agents.id')),
        ts('reviewed_at'),
        sa.Column('retired_reason', sa.String(200)),
        sa.Column('uses', sa.Integer(), nullable=False, server_default='0'),
        ts('last_used_at'),
        ts('created_at', nullable=False, server_default=sa.func.now()),
        ts('updated_at', nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('candidate','live','retired')", name='ck_pilot_lesson_status'),
        sa.CheckConstraint("source IN ('founder','staff','self_review')", name='ck_pilot_lesson_source'))
    op.create_index('ix_customer_pilot_lessons_status', 'customer_pilot_lessons', ['status'])
    op.create_index('uq_pilot_lesson_source_entry', 'customer_pilot_lessons', ['source_entry_id'], unique=True,
        postgresql_where=sa.text('source_entry_id IS NOT NULL'))


def downgrade():
    op.drop_index('uq_pilot_lesson_source_entry', table_name='customer_pilot_lessons')
    op.drop_index('ix_customer_pilot_lessons_status', table_name='customer_pilot_lessons')
    op.drop_table('customer_pilot_lessons')
