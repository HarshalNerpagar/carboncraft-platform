"""Add error_logs table

Revision ID: add_error_logs_20260121
Revises: add_performance_idx_20260120
Create Date: 2026-01-21

Adds error_logs table for Teacher AI error tracking and debugging.

Columns:
- id: UUID primary key
- conversation_id: Optional link to conversation being analyzed
- operation: Type of operation (analyze_conversation, extract_patterns)
- error_type: Exception class name (AnalysisTimeoutError, etc.)
- error_code: Machine-readable error code (ANALYSIS_TIMEOUT, etc.)
- error_message: Human-readable error message
- error_traceback: Full Python traceback for debugging
- retry_able: Whether this error type can be retried
- correlation_id: Tracking ID for related operations
- context_data: JSON field for additional context
- occurred_at: Timestamp of error

Indexes for efficient querying:
1. conversation_id - Find all errors for a conversation
2. operation - Filter by operation type
3. error_type - Group by error type for monitoring
4. error_code - Fast lookup by error code
5. retry_able - Find retryable vs permanent errors
6. correlation_id - Track related operations
7. occurred_at - Time-based queries and cleanup
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_error_logs_20260121'
down_revision = 'merge_heads_20260121'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'error_logs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('conversation_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('operation', sa.String(100), nullable=False),
        sa.Column('error_type', sa.String(100), nullable=False),
        sa.Column('error_code', sa.String(50), nullable=True),
        sa.Column('error_message', sa.Text, nullable=False),
        sa.Column('error_traceback', sa.Text, nullable=True),
        sa.Column('retry_able', sa.Boolean, default=False),
        sa.Column('correlation_id', sa.String(100), nullable=True),
        sa.Column('context_data', postgresql.JSON, nullable=True),
        sa.Column('occurred_at', sa.DateTime, nullable=False),
    )

    # Indexes for querying
    op.create_index('ix_error_logs_conversation_id', 'error_logs', ['conversation_id'])
    op.create_index('ix_error_logs_operation', 'error_logs', ['operation'])
    op.create_index('ix_error_logs_error_type', 'error_logs', ['error_type'])
    op.create_index('ix_error_logs_error_code', 'error_logs', ['error_code'])
    op.create_index('ix_error_logs_retry_able', 'error_logs', ['retry_able'])
    op.create_index('ix_error_logs_correlation_id', 'error_logs', ['correlation_id'])
    op.create_index('ix_error_logs_occurred_at', 'error_logs', ['occurred_at'])


def downgrade():
    op.drop_table('error_logs')
