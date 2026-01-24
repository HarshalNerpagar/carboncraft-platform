"""add_prompt_variants_for_ab_testing

Revision ID: 0f8883ecda26
Revises: 2637a1f02ffc
Create Date: 2026-01-20 18:30:38.000444

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0f8883ecda26'
down_revision: Union[str, None] = '2637a1f02ffc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """
    Add prompt_variants table for A/B testing prompt variations.

    Implements Thompson Sampling (multi-armed bandit) for intelligent traffic allocation.
    """
    # Create prompt_variants table
    op.create_table(
        'prompt_variants',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('prompt_version_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('variant_name', sa.String(length=100), nullable=False),
        sa.Column('variant_content', sa.Text(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('hypothesis', sa.Text(), nullable=True),
        sa.Column('success_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('failure_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_uses', sa.Integer(), nullable=False, server_default='0'),
        sa.Column(
            'conversion_rate',
            sa.Float(),
            sa.Computed(
                """
                CASE
                    WHEN (success_count + failure_count) = 0 THEN NULL
                    ELSE CAST(success_count AS FLOAT) / NULLIF(success_count + failure_count, 0)
                END
                """,
                persisted=True
            ),
            nullable=True
        ),
        sa.Column('alpha_param', sa.Float(), nullable=False, server_default='1.0'),
        sa.Column('beta_param', sa.Float(), nullable=False, server_default='1.0'),
        sa.Column('confidence_score', sa.Float(), nullable=True),
        sa.Column('sample_size_needed', sa.Integer(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('is_winner', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('traffic_percentage', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('retired_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ['prompt_version_id'],
            ['prompt_versions.id'],
            ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id')
    )

    # Create indexes for fast variant selection
    # Index on prompt_version_id for FK lookups
    op.create_index(
        'ix_prompt_variants_prompt_version_id',
        'prompt_variants',
        ['prompt_version_id']
    )

    # Partial index on is_active for fast filtering of active variants
    op.create_index(
        'ix_prompt_variants_is_active',
        'prompt_variants',
        ['is_active']
    )

    # Composite partial index for fast lookup of active variants per version
    op.create_index(
        'ix_prompt_variants_version_active',
        'prompt_variants',
        ['prompt_version_id', 'is_active'],
        postgresql_where=sa.text('is_active = true')
    )

    # Partial index for fast lookup of winning variants
    op.create_index(
        'ix_prompt_variants_winner',
        'prompt_variants',
        ['is_winner'],
        postgresql_where=sa.text('is_winner = true')
    )

    # Unique constraint: variant_name must be unique within a prompt_version
    op.create_index(
        'uq_prompt_variants_version_name',
        'prompt_variants',
        ['prompt_version_id', 'variant_name'],
        unique=True
    )


def downgrade() -> None:
    """
    Remove prompt_variants table and all indexes.
    """
    # Drop indexes first
    op.drop_index('uq_prompt_variants_version_name', table_name='prompt_variants')
    op.drop_index('ix_prompt_variants_winner', table_name='prompt_variants')
    op.drop_index('ix_prompt_variants_version_active', table_name='prompt_variants')
    op.drop_index('ix_prompt_variants_is_active', table_name='prompt_variants')
    op.drop_index('ix_prompt_variants_prompt_version_id', table_name='prompt_variants')

    # Drop table
    op.drop_table('prompt_variants')
