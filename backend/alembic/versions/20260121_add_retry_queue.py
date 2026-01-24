"""Add analysis_retry_queue table

Revision ID: add_retry_queue_20260121
Revises: add_error_logs_20260121
Create Date: 2026-01-21

Adds analysis_retry_queue table for retry queue management:
- Failed analyses are queued for automatic retry
- Exponential backoff with configurable parameters
- Status tracking (pending, processing, exhausted, succeeded)
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_retry_queue_20260121'
down_revision = 'add_error_logs_20260121'
branch_labels = None
depends_on = None


def upgrade():
    # Create retry queue table
    op.create_table(
        'analysis_retry_queue',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('conversation_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('retry_count', sa.Integer, default=0, nullable=False),
        sa.Column('max_retries', sa.Integer, default=3, nullable=False),
        sa.Column('next_retry_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_error_type', sa.String(100), nullable=True),
        sa.Column('last_error_message', sa.Text, nullable=True),
        sa.Column('base_delay_seconds', sa.Integer, default=60, nullable=False),
        sa.Column('backoff_multiplier', sa.Numeric(5, 2), default=2.0, nullable=False),
        sa.Column('status', sa.String(20), default='pending', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('last_attempted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('succeeded_at', sa.DateTime(timezone=True), nullable=True),
        # Foreign key to training_conversations
        sa.ForeignKeyConstraint(
            ['conversation_id'],
            ['training_conversations.id'],
            ondelete='CASCADE'
        ),
        # Unique constraint on conversation_id
        sa.UniqueConstraint('conversation_id', name='uq_retry_queue_conversation_id')
    )

    # Index for efficient retry processing
    op.create_index(
        'ix_retry_queue_status_next_retry',
        'analysis_retry_queue',
        ['status', 'next_retry_at']
    )

    # Index for status filtering
    op.create_index(
        'ix_retry_queue_status',
        'analysis_retry_queue',
        ['status']
    )


def downgrade():
    op.drop_index('ix_retry_queue_status', table_name='analysis_retry_queue')
    op.drop_index('ix_retry_queue_status_next_retry', table_name='analysis_retry_queue')
    op.drop_table('analysis_retry_queue')
