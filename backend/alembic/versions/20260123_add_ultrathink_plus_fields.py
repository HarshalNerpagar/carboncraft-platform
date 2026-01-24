"""Add ULTRATHINK+ fields for Steps 7 & 8

Revision ID: add_ultrathink_plus_fields
Revises: merge_training_heads_20260122
Create Date: 2026-01-23

Adds:
- ConversationAnalysis: hard_negatives, reasoning_traces JSONB fields
- ExtractedPattern: reasoning_trace, hard_negative_examples, regional_effectiveness
- PromptVariant: regional_segment for regional A/B testing
- Conversation: customer_region for regional tracking
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision: str = 'add_ultrathink_plus_fields'
down_revision: Union[str, Sequence[str], None] = 'merge_training_heads_20260122'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ConversationAnalysis: Add ULTRATHINK+ Step 7 & 8 output fields
    op.add_column(
        'conversation_analyses',
        sa.Column('hard_negatives', JSONB, server_default='[]', nullable=True)
    )
    op.add_column(
        'conversation_analyses',
        sa.Column('reasoning_traces', JSONB, server_default='[]', nullable=True)
    )

    # ExtractedPattern: Add reasoning and regional tracking
    op.add_column(
        'extracted_patterns',
        sa.Column('reasoning_trace', sa.Text, nullable=True)
    )
    op.add_column(
        'extracted_patterns',
        sa.Column('hard_negative_examples', JSONB, server_default='[]', nullable=True)
    )
    op.add_column(
        'extracted_patterns',
        sa.Column('regional_effectiveness', JSONB, server_default='{}', nullable=True)
    )

    # PromptVariant: Add regional targeting
    op.add_column(
        'prompt_variants',
        sa.Column('regional_segment', sa.String(50), nullable=True)
    )
    op.create_index(
        'ix_prompt_variants_regional',
        'prompt_variants',
        ['regional_segment']
    )

    # Conversation: Add regional tracking
    op.add_column(
        'conversations',
        sa.Column('customer_region', sa.String(50), nullable=True)
    )
    op.create_index(
        'ix_conversations_customer_region',
        'conversations',
        ['customer_region']
    )


def downgrade() -> None:
    # Conversation: Remove regional tracking
    op.drop_index('ix_conversations_customer_region', table_name='conversations')
    op.drop_column('conversations', 'customer_region')

    # PromptVariant: Remove regional targeting
    op.drop_index('ix_prompt_variants_regional', table_name='prompt_variants')
    op.drop_column('prompt_variants', 'regional_segment')

    # ExtractedPattern: Remove reasoning and regional tracking
    op.drop_column('extracted_patterns', 'regional_effectiveness')
    op.drop_column('extracted_patterns', 'hard_negative_examples')
    op.drop_column('extracted_patterns', 'reasoning_trace')

    # ConversationAnalysis: Remove ULTRATHINK+ fields
    op.drop_column('conversation_analyses', 'reasoning_traces')
    op.drop_column('conversation_analyses', 'hard_negatives')
