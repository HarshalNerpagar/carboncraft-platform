"""Add Claude AI tracking tables

Revision ID: claude_tracking_001
Revises: 2226b49dc61c
Create Date: 2025-12-11

Tracks:
- Model usage per message (Haiku vs Sonnet)
- Costs per conversation
- Intent classification
- Route statistics
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'claude_tracking_001'
down_revision = '2226b49dc61c'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create model_usage_tracking table
    op.create_table(
        'model_usage_tracking',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('conversation_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('message_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('model_used', sa.String(100), nullable=False),
        sa.Column('input_tokens', sa.Integer(), nullable=True, default=0),
        sa.Column('output_tokens', sa.Integer(), nullable=True, default=0),
        sa.Column('cache_read_tokens', sa.Integer(), nullable=True, default=0),
        sa.Column('cache_write_tokens', sa.Integer(), nullable=True, default=0),
        sa.Column('cost_usd', sa.Numeric(10, 6), nullable=True),
        sa.Column('latency_ms', sa.Integer(), nullable=True),
        sa.Column('intent_detected', sa.String(100), nullable=True),
        sa.Column('route_decision', sa.String(50), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['message_id'], ['messages.id'], ondelete='CASCADE'),
    )

    # Create indexes for efficient querying
    op.create_index('ix_model_usage_conversation_id', 'model_usage_tracking', ['conversation_id'])
    op.create_index('ix_model_usage_created_at', 'model_usage_tracking', ['created_at'])
    op.create_index('ix_model_usage_model', 'model_usage_tracking', ['model_used'])

    # Create daily_ai_costs table for aggregated cost tracking
    op.create_table(
        'daily_ai_costs',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('model', sa.String(100), nullable=False),
        sa.Column('request_count', sa.Integer(), nullable=False, default=0),
        sa.Column('total_input_tokens', sa.Integer(), nullable=False, default=0),
        sa.Column('total_output_tokens', sa.Integer(), nullable=False, default=0),
        sa.Column('total_cache_tokens', sa.Integer(), nullable=False, default=0),
        sa.Column('total_cost_usd', sa.Numeric(10, 4), nullable=False, default=0),
        sa.Column('haiku_requests', sa.Integer(), nullable=False, default=0),
        sa.Column('sonnet_requests', sa.Integer(), nullable=False, default=0),
        sa.Column('escalation_count', sa.Integer(), nullable=False, default=0),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), onupdate=sa.text('now()')),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('date', 'model', name='uq_daily_ai_costs_date_model'),
    )

    op.create_index('ix_daily_ai_costs_date', 'daily_ai_costs', ['date'])


def downgrade() -> None:
    op.drop_index('ix_daily_ai_costs_date', table_name='daily_ai_costs')
    op.drop_table('daily_ai_costs')

    op.drop_index('ix_model_usage_model', table_name='model_usage_tracking')
    op.drop_index('ix_model_usage_created_at', table_name='model_usage_tracking')
    op.drop_index('ix_model_usage_conversation_id', table_name='model_usage_tracking')
    op.drop_table('model_usage_tracking')
