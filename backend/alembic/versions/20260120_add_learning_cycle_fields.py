"""Add missing fields to learning_cycles table

Revision ID: add_learning_cycle_fields_20260120
Revises: add_prod_conv_analysis_20260120
Create Date: 2026-01-20

Adds new tracking fields to learning_cycles table:
- patterns_extracted: Total patterns found in this cycle
- variants_generated: Number of A/B test variants created
- success_rate_before: Baseline success rate before cycle
- success_rate_after: Success rate after applying changes
- error_message: Error details if cycle fails
- metadata: Extensible JSONB for future needs

Also adds index on cycle_number and started_at for better query performance.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision = 'add_learning_cycle_fields_20260120'
down_revision = 'add_prod_conv_analysis_20260120'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add new columns to learning_cycles table
    op.add_column(
        'learning_cycles',
        sa.Column('patterns_extracted', sa.Integer(), nullable=True, server_default='0')
    )
    op.add_column(
        'learning_cycles',
        sa.Column('variants_generated', sa.Integer(), nullable=True, server_default='0')
    )
    op.add_column(
        'learning_cycles',
        sa.Column('success_rate_before', sa.Float(), nullable=True)
    )
    op.add_column(
        'learning_cycles',
        sa.Column('success_rate_after', sa.Float(), nullable=True)
    )
    op.add_column(
        'learning_cycles',
        sa.Column('error_message', sa.Text(), nullable=True)
    )
    op.add_column(
        'learning_cycles',
        sa.Column('metadata', JSONB, nullable=True)
    )

    # Add indexes for common query patterns
    op.create_index(
        'idx_learning_cycles_cycle_number',
        'learning_cycles',
        ['cycle_number']
    )
    op.create_index(
        'idx_learning_cycles_started_at',
        'learning_cycles',
        ['started_at']
    )

    # Update status column to ensure 'running' is a valid value (documentation update)
    # Status values: pending, running, completed, failed


def downgrade() -> None:
    # Drop indexes
    op.drop_index('idx_learning_cycles_started_at', table_name='learning_cycles')
    op.drop_index('idx_learning_cycles_cycle_number', table_name='learning_cycles')

    # Drop columns
    op.drop_column('learning_cycles', 'metadata')
    op.drop_column('learning_cycles', 'error_message')
    op.drop_column('learning_cycles', 'success_rate_after')
    op.drop_column('learning_cycles', 'success_rate_before')
    op.drop_column('learning_cycles', 'variants_generated')
    op.drop_column('learning_cycles', 'patterns_extracted')
