"""Fix analysis column sizes to prevent truncation errors

Revision ID: fix_analysis_column_sizes
Revises: add_hard_negatives_table
Create Date: 2026-01-22

Problem: 56% of training conversations (2,408 out of 4,301) failed analysis
because database columns were too small for AI-generated content.

Expands:
- urgency_level: VARCHAR(50) -> VARCHAR(100)
- language_preference: VARCHAR(50) -> VARCHAR(200)
- customer_intent: VARCHAR(200) -> VARCHAR(500)
- budget_flexibility: VARCHAR(200) -> TEXT
- customer_psychology: VARCHAR(500) -> TEXT
- trust_progression: VARCHAR(500) -> TEXT
- conversion_reason: VARCHAR(500) -> TEXT
- key_turning_point: VARCHAR(500) -> TEXT
- handling_quality_notes: VARCHAR(500) -> TEXT
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fix_analysis_column_sizes'
down_revision: Union[str, Sequence[str], None] = 'add_hard_negatives_table'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Expand urgency_level from VARCHAR(50) to VARCHAR(100)
    op.alter_column(
        'conversation_analyses',
        'urgency_level',
        type_=sa.String(100),
        existing_type=sa.String(50),
        existing_nullable=True
    )

    # Expand language_preference from VARCHAR(50) to VARCHAR(200)
    op.alter_column(
        'conversation_analyses',
        'language_preference',
        type_=sa.String(200),
        existing_type=sa.String(50),
        existing_nullable=True
    )

    # Expand customer_intent from VARCHAR(200) to VARCHAR(500)
    op.alter_column(
        'conversation_analyses',
        'customer_intent',
        type_=sa.String(500),
        existing_type=sa.String(200),
        existing_nullable=True
    )

    # Expand budget_flexibility from VARCHAR(200) to TEXT
    op.alter_column(
        'conversation_analyses',
        'budget_flexibility',
        type_=sa.Text(),
        existing_type=sa.String(200),
        existing_nullable=True
    )

    # Expand customer_psychology from VARCHAR(500) to TEXT
    op.alter_column(
        'conversation_analyses',
        'customer_psychology',
        type_=sa.Text(),
        existing_type=sa.String(500),
        existing_nullable=True
    )

    # Expand trust_progression from VARCHAR(500) to TEXT
    op.alter_column(
        'conversation_analyses',
        'trust_progression',
        type_=sa.Text(),
        existing_type=sa.String(500),
        existing_nullable=True
    )

    # Expand conversion_reason from VARCHAR(500) to TEXT
    op.alter_column(
        'conversation_analyses',
        'conversion_reason',
        type_=sa.Text(),
        existing_type=sa.String(500),
        existing_nullable=True
    )

    # Expand key_turning_point from VARCHAR(500) to TEXT
    op.alter_column(
        'conversation_analyses',
        'key_turning_point',
        type_=sa.Text(),
        existing_type=sa.String(500),
        existing_nullable=True
    )

    # Expand handling_quality_notes from VARCHAR(500) to TEXT
    op.alter_column(
        'conversation_analyses',
        'handling_quality_notes',
        type_=sa.Text(),
        existing_type=sa.String(500),
        existing_nullable=True
    )


def downgrade() -> None:
    # Revert handling_quality_notes to VARCHAR(500)
    op.alter_column(
        'conversation_analyses',
        'handling_quality_notes',
        type_=sa.String(500),
        existing_type=sa.Text(),
        existing_nullable=True
    )

    # Revert key_turning_point to VARCHAR(500)
    op.alter_column(
        'conversation_analyses',
        'key_turning_point',
        type_=sa.String(500),
        existing_type=sa.Text(),
        existing_nullable=True
    )

    # Revert conversion_reason to VARCHAR(500)
    op.alter_column(
        'conversation_analyses',
        'conversion_reason',
        type_=sa.String(500),
        existing_type=sa.Text(),
        existing_nullable=True
    )

    # Revert trust_progression to VARCHAR(500)
    op.alter_column(
        'conversation_analyses',
        'trust_progression',
        type_=sa.String(500),
        existing_type=sa.Text(),
        existing_nullable=True
    )

    # Revert customer_psychology to VARCHAR(500)
    op.alter_column(
        'conversation_analyses',
        'customer_psychology',
        type_=sa.String(500),
        existing_type=sa.Text(),
        existing_nullable=True
    )

    # Revert budget_flexibility to VARCHAR(200)
    op.alter_column(
        'conversation_analyses',
        'budget_flexibility',
        type_=sa.String(200),
        existing_type=sa.Text(),
        existing_nullable=True
    )

    # Revert customer_intent to VARCHAR(200)
    op.alter_column(
        'conversation_analyses',
        'customer_intent',
        type_=sa.String(200),
        existing_type=sa.String(500),
        existing_nullable=True
    )

    # Revert language_preference to VARCHAR(50)
    op.alter_column(
        'conversation_analyses',
        'language_preference',
        type_=sa.String(50),
        existing_type=sa.String(200),
        existing_nullable=True
    )

    # Revert urgency_level to VARCHAR(50)
    op.alter_column(
        'conversation_analyses',
        'urgency_level',
        type_=sa.String(50),
        existing_type=sa.String(100),
        existing_nullable=True
    )
