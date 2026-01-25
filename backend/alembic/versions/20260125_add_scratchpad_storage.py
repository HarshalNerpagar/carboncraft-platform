"""Add conversation_scratchpads table for reasoning storage

Revision ID: add_scratchpad_storage
Revises: fix_analysis_column_sizes
Create Date: 2026-01-25

Creates:
- conversation_scratchpads: Store hidden reasoning from Claude CLI extended thinking
  - Enables learning from successful reasoning patterns
  - Captures psychological signals and complexity analysis
  - Links to messages and conversations for pattern extraction
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID


# revision identifiers, used by Alembic.
revision: str = 'add_scratchpad_storage'
down_revision: Union[str, Sequence[str], None] = 'fix_analysis_column_sizes'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create conversation_scratchpads table for extended thinking storage
    op.create_table(
        'conversation_scratchpads',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('conversation_id', UUID(as_uuid=True), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('message_id', UUID(as_uuid=True), sa.ForeignKey('messages.id', ondelete='SET NULL'), nullable=True),

        # Scratchpad content
        sa.Column('scratchpad_content', sa.Text, nullable=False),  # Raw internal reasoning text
        sa.Column('marker_type', sa.String(50), server_default='internal_analysis', nullable=False),  # internal_analysis, thought, observation, reflection, plan

        # Complexity analysis
        sa.Column('token_budget', sa.Integer, nullable=True),  # Token budget allocated for this response
        sa.Column('complexity_level', sa.String(20), nullable=True),  # simple, moderate, complex, critical
        sa.Column('complexity_score', sa.Float, nullable=True),  # 0.0-1.0

        # Psychological signals extracted
        sa.Column('psychological_signals', JSONB, server_default='{}', nullable=True),  # {"excitement": true, "hesitation": false, ...}
        sa.Column('detected_intent', sa.String(50), nullable=True),  # inquiry, objection, closing, greeting, etc.
        sa.Column('detected_emotion', sa.String(50), nullable=True),  # curious, interested, hesitant, skeptical, etc.
        sa.Column('detected_stage', sa.String(50), nullable=True),  # awareness, interest, consideration, intent, purchase

        # Reasoning analysis
        sa.Column('cognitive_roles_used', JSONB, server_default='[]', nullable=True),  # ["intent_classifier", "objection_handler", ...]
        sa.Column('principles_recommended', JSONB, server_default='[]', nullable=True),  # ["reciprocity", "social_proof", ...]
        sa.Column('approach_recommendation', sa.Text, nullable=True),
        sa.Column('tone_recommendation', sa.String(100), nullable=True),

        # Outcome tracking (populated after response is sent)
        sa.Column('response_sent', sa.Text, nullable=True),  # The actual response sent to customer
        sa.Column('customer_response', sa.Text, nullable=True),  # Customer's next message (for learning)
        sa.Column('was_effective', sa.Boolean, nullable=True),  # Did this lead to positive outcome?
        sa.Column('effectiveness_score', sa.Float, nullable=True),  # 0.0-1.0, based on next customer action

        # Ethical guardrails
        sa.Column('guardrail_violations', JSONB, server_default='[]', nullable=True),  # Any violations detected
        sa.Column('guardrail_passed', sa.Boolean, server_default='true', nullable=False),

        # Processing metadata
        sa.Column('processing_time_ms', sa.Integer, nullable=True),
        sa.Column('react_trace', JSONB, nullable=True),  # Full ReAct execution trace if used

        # Timestamps
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # Create indexes for efficient querying
    op.create_index('ix_scratchpads_conversation', 'conversation_scratchpads', ['conversation_id'])
    op.create_index('ix_scratchpads_message', 'conversation_scratchpads', ['message_id'])
    op.create_index('ix_scratchpads_complexity', 'conversation_scratchpads', ['complexity_level'])
    op.create_index('ix_scratchpads_intent', 'conversation_scratchpads', ['detected_intent'])
    op.create_index('ix_scratchpads_emotion', 'conversation_scratchpads', ['detected_emotion'])
    op.create_index('ix_scratchpads_effective', 'conversation_scratchpads', ['was_effective'],
                    postgresql_where=sa.text('was_effective IS NOT NULL'))
    op.create_index('ix_scratchpads_created', 'conversation_scratchpads', ['created_at'])

    # GIN index for JSONB searching
    op.create_index('ix_scratchpads_signals_gin', 'conversation_scratchpads', ['psychological_signals'],
                    postgresql_using='gin')
    op.create_index('ix_scratchpads_roles_gin', 'conversation_scratchpads', ['cognitive_roles_used'],
                    postgresql_using='gin')


def downgrade() -> None:
    # Drop indexes
    op.drop_index('ix_scratchpads_roles_gin', table_name='conversation_scratchpads')
    op.drop_index('ix_scratchpads_signals_gin', table_name='conversation_scratchpads')
    op.drop_index('ix_scratchpads_created', table_name='conversation_scratchpads')
    op.drop_index('ix_scratchpads_effective', table_name='conversation_scratchpads')
    op.drop_index('ix_scratchpads_emotion', table_name='conversation_scratchpads')
    op.drop_index('ix_scratchpads_intent', table_name='conversation_scratchpads')
    op.drop_index('ix_scratchpads_complexity', table_name='conversation_scratchpads')
    op.drop_index('ix_scratchpads_message', table_name='conversation_scratchpads')
    op.drop_index('ix_scratchpads_conversation', table_name='conversation_scratchpads')

    # Drop table
    op.drop_table('conversation_scratchpads')
