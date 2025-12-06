"""add_agent_performance_tables

Revision ID: 6f6fc29dbb04
Revises: 50caa84f8c9c
Create Date: 2025-11-29 17:45:10.711404

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '6f6fc29dbb04'
down_revision: Union[str, None] = '50caa84f8c9c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create agent_performance_snapshots table
    op.create_table(
        'agent_performance_snapshots',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('agent_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('agents.id', ondelete='CASCADE'), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),

        # Volume Metrics
        sa.Column('conversations_assigned', sa.Integer(), server_default='0', nullable=False),
        sa.Column('conversations_resolved', sa.Integer(), server_default='0', nullable=False),
        sa.Column('conversations_transferred', sa.Integer(), server_default='0', nullable=False),
        sa.Column('messages_sent', sa.Integer(), server_default='0', nullable=False),

        # Time Metrics (in seconds)
        sa.Column('avg_first_response_time', sa.Integer(), nullable=True),
        sa.Column('avg_response_time', sa.Integer(), nullable=True),
        sa.Column('avg_handle_time', sa.Integer(), nullable=True),

        # Quality Metrics
        sa.Column('resolution_rate', sa.Float(), nullable=True),
        sa.Column('customer_satisfaction', sa.Float(), nullable=True),
        sa.Column('escalation_count', sa.Integer(), server_default='0', nullable=False),

        # Conversion Metrics
        sa.Column('leads_converted', sa.Integer(), server_default='0', nullable=False),
        sa.Column('orders_created', sa.Integer(), server_default='0', nullable=False),
        sa.Column('revenue_generated', sa.Numeric(10, 2), server_default='0', nullable=False),

        # AI Collaboration
        sa.Column('ai_handoffs_taken', sa.Integer(), server_default='0', nullable=False),

        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=False),

        # Unique constraint for one snapshot per agent per day
        sa.UniqueConstraint('agent_id', 'date', name='uq_agent_date_snapshot')
    )

    # Create index for faster lookups
    op.create_index('ix_agent_performance_snapshots_agent_id', 'agent_performance_snapshots', ['agent_id'])
    op.create_index('ix_agent_performance_snapshots_date', 'agent_performance_snapshots', ['date'])

    # Create agent_targets table
    op.create_table(
        'agent_targets',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('agent_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('agents.id', ondelete='CASCADE'), nullable=True),  # NULL = team default

        # Daily Targets
        sa.Column('daily_conversations_target', sa.Integer(), server_default='20', nullable=False),
        sa.Column('daily_messages_target', sa.Integer(), server_default='100', nullable=False),
        sa.Column('daily_resolutions_target', sa.Integer(), server_default='15', nullable=False),

        # Quality Targets
        sa.Column('target_first_response_seconds', sa.Integer(), server_default='120', nullable=False),  # 2 minutes
        sa.Column('target_avg_response_seconds', sa.Integer(), server_default='300', nullable=False),    # 5 minutes
        sa.Column('target_resolution_rate', sa.Float(), server_default='0.85', nullable=False),          # 85%
        sa.Column('target_satisfaction', sa.Float(), server_default='4.0', nullable=False),              # 4/5

        # Conversion Targets
        sa.Column('daily_conversions_target', sa.Integer(), server_default='3', nullable=False),

        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('effective_until', sa.Date(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=False),
    )

    op.create_index('ix_agent_targets_agent_id', 'agent_targets', ['agent_id'])

    # Create conversation_ratings table
    op.create_table(
        'conversation_ratings',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('conversation_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('agent_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('agents.id', ondelete='SET NULL'), nullable=True),

        sa.Column('rating', sa.Integer(), nullable=False),
        sa.Column('feedback_text', sa.Text(), nullable=True),
        sa.Column('rated_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=False),

        sa.CheckConstraint('rating >= 1 AND rating <= 5', name='ck_rating_range'),
        sa.UniqueConstraint('conversation_id', name='uq_conversation_rating')
    )

    op.create_index('ix_conversation_ratings_agent_id', 'conversation_ratings', ['agent_id'])
    op.create_index('ix_conversation_ratings_rated_at', 'conversation_ratings', ['rated_at'])

    # Add new columns to conversations table
    op.add_column('conversations', sa.Column('first_agent_response_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('conversations', sa.Column('resolution_type', sa.String(50), nullable=True))
    op.add_column('conversations', sa.Column('handle_time_seconds', sa.Integer(), nullable=True))

    # Add new columns to agents table for quick access to current stats
    op.add_column('agents', sa.Column('current_satisfaction_score', sa.Float(), server_default='0', nullable=False))
    op.add_column('agents', sa.Column('total_ratings_count', sa.Integer(), server_default='0', nullable=False))
    op.add_column('agents', sa.Column('current_resolution_rate', sa.Float(), server_default='0', nullable=False))
    op.add_column('agents', sa.Column('performance_tier', sa.String(20), server_default="'standard'", nullable=False))

    # Insert default team targets
    op.execute("""
        INSERT INTO agent_targets (agent_id, effective_from)
        VALUES (NULL, CURRENT_DATE)
    """)


def downgrade() -> None:
    # Remove columns from agents
    op.drop_column('agents', 'performance_tier')
    op.drop_column('agents', 'current_resolution_rate')
    op.drop_column('agents', 'total_ratings_count')
    op.drop_column('agents', 'current_satisfaction_score')

    # Remove columns from conversations
    op.drop_column('conversations', 'handle_time_seconds')
    op.drop_column('conversations', 'resolution_type')
    op.drop_column('conversations', 'first_agent_response_at')

    # Drop tables
    op.drop_table('conversation_ratings')
    op.drop_table('agent_targets')
    op.drop_table('agent_performance_snapshots')
