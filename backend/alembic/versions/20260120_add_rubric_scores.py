"""Add rubric_scores table for LLM-as-a-Judge evaluation

Revision ID: add_rubric_scores_20260120
Revises: add_performance_idx_20260120
Create Date: 2026-01-20

Adds rubric_scores table to store LLM-as-a-Judge scoring results.

Evaluates conversations across 4 dimensions:
- Helpfulness (1-10)
- Product Knowledge (1-10)
- Objection Handling (1-10)
- Closing Effectiveness (1-10)

Overall score computed as average of these dimensions.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_rubric_scores_20260120'
down_revision = 'add_performance_idx_20260120'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create rubric_scores table
    op.create_table(
        'rubric_scores',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False, primary_key=True),
        sa.Column('conversation_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('helpfulness_score', sa.Integer(), nullable=False, comment='How helpful and responsive was the agent? (1-10)'),
        sa.Column('product_knowledge_score', sa.Integer(), nullable=False, comment='Did the agent demonstrate product expertise? (1-10)'),
        sa.Column('objection_handling_score', sa.Integer(), nullable=False, comment='How well were customer objections addressed? (1-10)'),
        sa.Column('closing_effectiveness_score', sa.Integer(), nullable=False, comment='How effectively did the agent guide toward conversion? (1-10)'),
        sa.Column('rationale', sa.Text(), nullable=False, comment="LLM's detailed explanation of the scores"),
        sa.Column('judge_model', sa.String(length=100), nullable=False, comment="Model used for judging (e.g., 'claude-opus-4-5')"),
        sa.Column('scored_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='When this score was generated'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        comment='Rubric-based scoring of conversation quality using LLM-as-a-Judge'
    )

    # Create indexes
    # Index on conversation_id for quick lookup of scores for a conversation
    op.create_index(
        'ix_rubric_scores_conversation_id',
        'rubric_scores',
        ['conversation_id'],
        unique=False
    )

    # Index on scored_at for time-series queries and trend analysis
    op.create_index(
        'ix_rubric_scores_scored_at',
        'rubric_scores',
        ['scored_at'],
        unique=False
    )


def downgrade() -> None:
    # Drop indexes first
    op.drop_index('ix_rubric_scores_scored_at', table_name='rubric_scores')
    op.drop_index('ix_rubric_scores_conversation_id', table_name='rubric_scores')

    # Drop table
    op.drop_table('rubric_scores')
