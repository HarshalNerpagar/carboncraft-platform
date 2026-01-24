"""Add pattern_text, confidence_score, and metadata to extracted_patterns

Revision ID: add_pattern_fields_20260120
Revises: add_rubric_scores_20260120
Create Date: 2026-01-20 16:20:00

Adds missing fields to extracted_patterns table:
- pattern_text: Human-readable text representation of the pattern
- confidence_score: Statistical confidence in this pattern (0.0-1.0)
- metadata: Flexible JSONB field for customer_sentiment, product_context, etc.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_pattern_fields_20260120'
down_revision = 'add_rubric_scores_20260120'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add pattern_text column for simple text representation
    op.add_column(
        'extracted_patterns',
        sa.Column('pattern_text', sa.Text(), nullable=True, comment='Human-readable text version of the pattern')
    )

    # Add confidence_score for statistical confidence (0.0-1.0)
    op.add_column(
        'extracted_patterns',
        sa.Column('confidence_score', sa.Float(), nullable=True, comment='Statistical confidence in this pattern (0.0-1.0)')
    )

    # Add metadata JSONB column for flexible context storage
    op.add_column(
        'extracted_patterns',
        sa.Column('metadata', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment='Flexible metadata: customer_sentiment, product_context, urgency_level, etc.')
    )


def downgrade() -> None:
    # Drop columns in reverse order
    op.drop_column('extracted_patterns', 'metadata')
    op.drop_column('extracted_patterns', 'confidence_score')
    op.drop_column('extracted_patterns', 'pattern_text')
