"""Add production_conversation_analysis table for Teacher AI analysis

Revision ID: add_prod_conv_analysis_20260120
Revises: add_rubric_scores_20260120
Create Date: 2026-01-20

Adds production_conversation_analysis table to store Teacher AI (Claude Opus 4.5)
analysis results for live production conversations.

This is separate from training.ConversationAnalysis which analyzes imported
WhatsApp exports. This table tracks real-time conversation quality and effectiveness.

Fields include:
- success_score: Overall conversation success (0.0-1.0)
- conversion_likelihood: Predicted conversion probability (0.0-1.0)
- identified_patterns: JSONB of detected patterns
- key_insights: Teacher AI's analysis summary
- Quality scores: response_quality, engagement, trust_building, objection_handling
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

# revision identifiers, used by Alembic.
revision = 'add_prod_conv_analysis_20260120'
down_revision = 'add_rubric_scores_20260120'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create production_conversation_analysis table
    op.create_table(
        'production_conversation_analysis',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('conversation_id', UUID(as_uuid=True), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False, unique=True),

        # Analysis metadata
        sa.Column('analysis_date', sa.DateTime(timezone=True), nullable=False),

        # Success metrics (0.0 - 1.0)
        sa.Column('success_score', sa.Float(), nullable=True),
        sa.Column('conversion_likelihood', sa.Float(), nullable=True),

        # Pattern analysis (JSONB)
        sa.Column('identified_patterns', JSONB, nullable=True),

        # Key insights (text summary)
        sa.Column('key_insights', sa.Text(), nullable=True),

        # Detailed analysis sections (JSONB)
        sa.Column('customer_behavior', JSONB, nullable=True),
        sa.Column('ai_performance', JSONB, nullable=True),
        sa.Column('objections', JSONB, nullable=True),
        sa.Column('missed_opportunities', JSONB, nullable=True),
        sa.Column('recommendations', JSONB, nullable=True),

        # Quality scores (0.0 - 1.0)
        sa.Column('response_quality_score', sa.Float(), nullable=True),
        sa.Column('engagement_score', sa.Float(), nullable=True),
        sa.Column('trust_building_score', sa.Float(), nullable=True),
        sa.Column('objection_handling_score', sa.Float(), nullable=True),

        # Token tracking
        sa.Column('analysis_tokens_used', sa.Integer(), nullable=True, default=0),

        # Timestamps
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True, onupdate=sa.text('NOW()')),
    )

    # Create indexes for common query patterns
    op.create_index(
        'idx_prod_conv_analysis_conversation_id',
        'production_conversation_analysis',
        ['conversation_id']
    )
    op.create_index(
        'idx_prod_conv_analysis_analysis_date',
        'production_conversation_analysis',
        ['analysis_date']
    )
    op.create_index(
        'idx_prod_conv_analysis_success_score',
        'production_conversation_analysis',
        ['success_score']
    )
    op.create_index(
        'idx_prod_conv_analysis_created_at',
        'production_conversation_analysis',
        ['created_at']
    )


def downgrade() -> None:
    # Drop indexes first
    op.drop_index('idx_prod_conv_analysis_created_at', table_name='production_conversation_analysis')
    op.drop_index('idx_prod_conv_analysis_success_score', table_name='production_conversation_analysis')
    op.drop_index('idx_prod_conv_analysis_analysis_date', table_name='production_conversation_analysis')
    op.drop_index('idx_prod_conv_analysis_conversation_id', table_name='production_conversation_analysis')

    # Drop table
    op.drop_table('production_conversation_analysis')
