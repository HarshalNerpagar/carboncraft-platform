"""Fix handling_quality type from String to Float

Revision ID: fix_handling_quality_type
Revises: add_processing_heartbeat
Create Date: 2026-01-22

Root cause fix: handling_quality was defined as String(500) but code treats it
as a numeric score (0.0-1.0). This causes type mismatches in comparisons.

This migration:
1. Adds handling_quality_numeric as Float
2. Attempts to migrate any valid numeric strings
3. Renames original to handling_quality_notes (for text descriptions)
4. Renames numeric to handling_quality
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'fix_handling_quality_type'
down_revision = 'add_processing_heartbeat'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Step 1: Add new numeric column
    op.add_column(
        'conversation_analyses',
        sa.Column('handling_quality_numeric', sa.Float(), nullable=True)
    )

    # Step 2: Migrate data where possible (if any valid numeric values exist)
    # This safely handles cases where the string isn't a valid number
    op.execute('''
        UPDATE conversation_analyses
        SET handling_quality_numeric = CASE
            WHEN handling_quality ~ '^[0-9]+\\.?[0-9]*$'
            THEN CAST(handling_quality AS FLOAT)
            ELSE NULL
        END
    ''')

    # Step 3: Rename original string column to handling_quality_notes
    op.alter_column(
        'conversation_analyses',
        'handling_quality',
        new_column_name='handling_quality_notes',
        type_=sa.String(500)
    )

    # Step 4: Rename numeric column to handling_quality
    op.alter_column(
        'conversation_analyses',
        'handling_quality_numeric',
        new_column_name='handling_quality'
    )


def downgrade() -> None:
    # Step 1: Rename handling_quality back to handling_quality_numeric
    op.alter_column(
        'conversation_analyses',
        'handling_quality',
        new_column_name='handling_quality_numeric'
    )

    # Step 2: Rename handling_quality_notes back to handling_quality
    op.alter_column(
        'conversation_analyses',
        'handling_quality_notes',
        new_column_name='handling_quality'
    )

    # Step 3: Drop the numeric column
    op.drop_column('conversation_analyses', 'handling_quality_numeric')
