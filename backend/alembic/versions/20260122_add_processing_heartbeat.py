"""Add processing heartbeat fields to training_conversations

Revision ID: add_processing_heartbeat
Revises: 20260121_000001_merge_all_heads
Create Date: 2026-01-22

This migration adds heartbeat tracking for PROCESSING state detection.
These fields enable the reaper service to detect and reset stuck PROCESSING rows.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = 'add_processing_heartbeat'
down_revision = 'merge_heads_20260121'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add heartbeat tracking columns for stuck PROCESSING detection
    op.add_column(
        'training_conversations',
        sa.Column('processing_started_at', sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        'training_conversations',
        sa.Column('last_heartbeat_at', sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        'training_conversations',
        sa.Column('processing_worker_id', sa.String(64), nullable=True)
    )

    # Create partial index for efficient stuck PROCESSING queries
    # IMPORTANT: Use UPPERCASE to match PostgreSQL enum values
    op.create_index(
        'ix_training_conv_stuck_processing',
        'training_conversations',
        ['analysis_status', 'last_heartbeat_at'],
        postgresql_where=sa.text("analysis_status = 'PROCESSING'")
    )


def downgrade() -> None:
    # Drop index first
    op.drop_index('ix_training_conv_stuck_processing', table_name='training_conversations')

    # Drop columns
    op.drop_column('training_conversations', 'processing_worker_id')
    op.drop_column('training_conversations', 'last_heartbeat_at')
    op.drop_column('training_conversations', 'processing_started_at')
