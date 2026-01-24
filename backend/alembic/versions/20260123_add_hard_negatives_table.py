"""Add hard_negatives and reasoning_traces tables

Revision ID: add_hard_negatives_table
Revises: add_customer_profile_enhancements
Create Date: 2026-01-23

Creates:
- hard_negatives: Store generated hard negatives for contrastive learning
- reasoning_traces: Store extracted reasoning chains for pattern understanding
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID


# revision identifiers, used by Alembic.
revision: str = 'add_hard_negatives_table'
down_revision: Union[str, Sequence[str], None] = 'add_customer_profile_enhancements'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create hard_negatives table for Step 7: Contrastive Learning
    op.create_table(
        'hard_negatives',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('pattern_id', UUID(as_uuid=True), sa.ForeignKey('extracted_patterns.id', ondelete='CASCADE'), nullable=True),
        sa.Column('analysis_id', UUID(as_uuid=True), sa.ForeignKey('conversation_analyses.id', ondelete='SET NULL'), nullable=True),

        # Hard negative content
        sa.Column('negative_response', sa.Text, nullable=False),
        sa.Column('why_fails', sa.Text, nullable=False),
        sa.Column('failure_type', sa.String(50), nullable=True),  # timing_error, tone_mismatch, assumption_error, missed_signal, over_selling
        sa.Column('trigger_context', sa.Text, nullable=True),  # What customer said that triggered this
        sa.Column('correct_response', sa.Text, nullable=True),  # The correct alternative

        # Quality scores
        sa.Column('plausibility_score', sa.Float, server_default='0.7', nullable=True),  # How plausible is this negative (0.0-1.0)
        sa.Column('contrastiveness_score', sa.Float, server_default='0.5', nullable=True),  # How contrastive vs correct (0.0-1.0)

        # Status
        sa.Column('is_active', sa.Boolean, server_default='true', nullable=False),
        sa.Column('used_in_training_count', sa.Integer, server_default='0', nullable=False),

        # Timestamps
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # Create indexes for hard_negatives
    op.create_index('ix_hard_negatives_pattern', 'hard_negatives', ['pattern_id'])
    op.create_index('ix_hard_negatives_failure_type', 'hard_negatives', ['failure_type'])
    op.create_index('ix_hard_negatives_active', 'hard_negatives', ['is_active'], postgresql_where=sa.text('is_active = true'))

    # Create reasoning_traces table for Step 8: Reasoning Extraction
    op.create_table(
        'reasoning_traces',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('pattern_id', UUID(as_uuid=True), sa.ForeignKey('extracted_patterns.id', ondelete='CASCADE'), nullable=True),
        sa.Column('analysis_id', UUID(as_uuid=True), sa.ForeignKey('conversation_analyses.id', ondelete='SET NULL'), nullable=True),

        # Reasoning chain content
        sa.Column('reasoning_chain', JSONB, nullable=False),  # [{"step": 1, "element": "trigger", "content": "..."}, ...]
        sa.Column('causal_mechanism', sa.Text, nullable=False),  # Why this pattern works
        sa.Column('psychological_principle', sa.String(100), nullable=True),  # reciprocity, scarcity, social_proof, commitment, trust

        # Context and applicability
        sa.Column('context_conditions', JSONB, server_default='[]', nullable=True),  # When to apply this pattern
        sa.Column('counter_indications', JSONB, server_default='[]', nullable=True),  # When NOT to apply

        # Quality
        sa.Column('confidence_score', sa.Float, server_default='0.7', nullable=True),
        sa.Column('validated', sa.Boolean, server_default='false', nullable=False),  # Human validated
        sa.Column('transferability', sa.String(20), nullable=True),  # high, medium, low - how generalizable

        # Timestamps
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # Create indexes for reasoning_traces
    op.create_index('ix_reasoning_traces_pattern', 'reasoning_traces', ['pattern_id'])
    op.create_index('ix_reasoning_traces_principle', 'reasoning_traces', ['psychological_principle'])
    op.create_index('ix_reasoning_traces_validated', 'reasoning_traces', ['validated'], postgresql_where=sa.text('validated = true'))


def downgrade() -> None:
    # Drop reasoning_traces table and indexes
    op.drop_index('ix_reasoning_traces_validated', table_name='reasoning_traces')
    op.drop_index('ix_reasoning_traces_principle', table_name='reasoning_traces')
    op.drop_index('ix_reasoning_traces_pattern', table_name='reasoning_traces')
    op.drop_table('reasoning_traces')

    # Drop hard_negatives table and indexes
    op.drop_index('ix_hard_negatives_active', table_name='hard_negatives')
    op.drop_index('ix_hard_negatives_failure_type', table_name='hard_negatives')
    op.drop_index('ix_hard_negatives_pattern', table_name='hard_negatives')
    op.drop_table('hard_negatives')
