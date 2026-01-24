"""Extend training tables for unified pipeline

Revision ID: extend_training_20260121
Revises: add_retry_queue_20260121
Create Date: 2026-01-21

Extends learning_cycles and training_conversations tables:

1. learning_cycles - Add coverage and retry metrics:
   - total_pending: Conversations pending analysis at cycle start
   - total_failed: Conversations that failed analysis
   - retries_attempted: Number of retry attempts made
   - retries_succeeded: Number of successful retries
   - pattern_pages_processed: Pages processed during paginated extraction
   - coverage_percentage: Percentage of valid conversations analyzed

2. training_conversations - Add attribution fields:
   - order_id: Link to attributed order
   - order_created_at: When the attributed order was created
   - conversion_window_days: Window used for attribution (default 7)
   - attributed_value: Order value attributed to this conversation
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'extend_training_20260121'
down_revision = 'add_retry_queue_20260121'
branch_labels = None
depends_on = None


def upgrade():
    # Extend learning_cycles table with coverage metrics
    op.add_column(
        'learning_cycles',
        sa.Column('total_pending', sa.Integer, default=0, nullable=True)
    )
    op.add_column(
        'learning_cycles',
        sa.Column('total_failed', sa.Integer, default=0, nullable=True)
    )
    op.add_column(
        'learning_cycles',
        sa.Column('retries_attempted', sa.Integer, default=0, nullable=True)
    )
    op.add_column(
        'learning_cycles',
        sa.Column('retries_succeeded', sa.Integer, default=0, nullable=True)
    )
    op.add_column(
        'learning_cycles',
        sa.Column('pattern_pages_processed', sa.Integer, default=0, nullable=True)
    )
    op.add_column(
        'learning_cycles',
        sa.Column('coverage_percentage', sa.Numeric(5, 2), nullable=True)
    )

    # Extend training_conversations table with attribution fields
    op.add_column(
        'training_conversations',
        sa.Column('order_id', postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.add_column(
        'training_conversations',
        sa.Column('order_created_at', sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        'training_conversations',
        sa.Column('conversion_window_days', sa.Integer, default=7, nullable=True)
    )
    op.add_column(
        'training_conversations',
        sa.Column('attributed_value', sa.Numeric(10, 2), nullable=True)
    )

    # Add foreign key constraint for order_id
    op.create_foreign_key(
        'fk_training_conversations_order',
        'training_conversations',
        'orders',
        ['order_id'],
        ['id'],
        ondelete='SET NULL'
    )

    # Index for attribution queries
    op.create_index(
        'ix_training_conversations_order_id',
        'training_conversations',
        ['order_id']
    )


def downgrade():
    # Drop index and foreign key for training_conversations
    op.drop_index('ix_training_conversations_order_id', table_name='training_conversations')
    op.drop_constraint('fk_training_conversations_order', 'training_conversations', type_='foreignkey')

    # Remove training_conversations columns
    op.drop_column('training_conversations', 'attributed_value')
    op.drop_column('training_conversations', 'conversion_window_days')
    op.drop_column('training_conversations', 'order_created_at')
    op.drop_column('training_conversations', 'order_id')

    # Remove learning_cycles columns
    op.drop_column('learning_cycles', 'coverage_percentage')
    op.drop_column('learning_cycles', 'pattern_pages_processed')
    op.drop_column('learning_cycles', 'retries_succeeded')
    op.drop_column('learning_cycles', 'retries_attempted')
    op.drop_column('learning_cycles', 'total_failed')
    op.drop_column('learning_cycles', 'total_pending')
