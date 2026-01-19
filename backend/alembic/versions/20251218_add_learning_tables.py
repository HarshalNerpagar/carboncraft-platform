"""Add learning system tables for self-improvement

Revision ID: 20251218_learning
Revises: 20251212_000001_add_unique_constraints
Create Date: 2025-12-18

Tables added:
- learning_insights: Store discovered patterns and insights
- response_variants: A/B test response templates
- ab_test_results: Track outcomes per variant
- daily_analysis_reports: Store daily analysis reports
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB


# revision identifiers, used by Alembic.
revision = '20251218_learning'
down_revision = 'add_unique_constraints'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Learning insights table - stores discovered patterns
    op.create_table(
        'learning_insights',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('analysis_date', sa.Date(), nullable=False),
        sa.Column('insight_type', sa.String(50), nullable=False),  # success_pattern, failure_pattern, psychology
        sa.Column('category', sa.String(100), nullable=True),  # price, trust, closing, etc.
        sa.Column('title', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('evidence', JSONB, nullable=True),  # Conversation IDs and quotes
        sa.Column('impact_score', sa.Numeric(3, 2), nullable=True),  # 0.00 to 1.00
        sa.Column('applied_to_training', sa.Boolean(), default=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
    )
    op.create_index('idx_learning_insights_date', 'learning_insights', ['analysis_date'])
    op.create_index('idx_learning_insights_type', 'learning_insights', ['insight_type'])
    op.create_index('idx_learning_insights_impact', 'learning_insights', ['impact_score'])

    # Response variants table - A/B test templates
    op.create_table(
        'response_variants',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('scenario', sa.String(100), nullable=False),  # price_objection, trust_objection, etc.
        sa.Column('variant_name', sa.String(50), nullable=False),  # A, B, C
        sa.Column('response_template', sa.Text(), nullable=False),
        sa.Column('is_active', sa.Boolean(), default=True),
        sa.Column('uses_count', sa.Integer(), default=0),
        sa.Column('success_count', sa.Integer(), default=0),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
    )
    op.create_index('idx_response_variants_scenario', 'response_variants', ['scenario'])
    op.create_index('idx_response_variants_active', 'response_variants', ['is_active'])

    # A/B test results table - track outcomes per variant
    op.create_table(
        'ab_test_results',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('variant_id', UUID(as_uuid=True), sa.ForeignKey('response_variants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('conversation_id', UUID(as_uuid=True), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('scenario', sa.String(100), nullable=False),
        sa.Column('outcome', sa.String(50), nullable=True),  # converted, continued, dropped, objected
        sa.Column('response_used', sa.Text(), nullable=True),
        sa.Column('customer_response', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
    )
    op.create_index('idx_ab_test_results_variant', 'ab_test_results', ['variant_id'])
    op.create_index('idx_ab_test_results_conversation', 'ab_test_results', ['conversation_id'])
    op.create_index('idx_ab_test_results_date', 'ab_test_results', ['created_at'])
    op.create_index('idx_ab_test_results_scenario', 'ab_test_results', ['scenario'])

    # Daily analysis reports table
    op.create_table(
        'daily_analysis_reports',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('analysis_date', sa.Date(), unique=True, nullable=False),
        sa.Column('total_conversations', sa.Integer(), nullable=True),
        sa.Column('ai_handled_conversations', sa.Integer(), nullable=True),
        sa.Column('conversions', sa.Integer(), nullable=True),
        sa.Column('conversion_rate', sa.Numeric(5, 4), nullable=True),
        sa.Column('hot_leads_lost', sa.Integer(), nullable=True),
        sa.Column('top_objections', JSONB, nullable=True),
        sa.Column('top_drop_off_points', JSONB, nullable=True),
        sa.Column('winning_patterns', JSONB, nullable=True),
        sa.Column('losing_patterns', JSONB, nullable=True),
        sa.Column('customer_sentiment_summary', JSONB, nullable=True),
        sa.Column('recommendations', JSONB, nullable=True),
        sa.Column('claude_md_changes', JSONB, nullable=True),
        sa.Column('report_markdown', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
    )
    op.create_index('idx_daily_reports_date', 'daily_analysis_reports', ['analysis_date'])


def downgrade() -> None:
    op.drop_table('ab_test_results')
    op.drop_table('response_variants')
    op.drop_table('learning_insights')
    op.drop_table('daily_analysis_reports')
