"""Add customer profile enhancements for ULTRATHINK+

Revision ID: add_customer_profile_enhancements
Revises: add_ultrathink_plus_fields
Create Date: 2026-01-23

Adds:
- Customer: language_matrix JSONB for tracking language usage patterns
- Customer: buying_temperature for purchase momentum tracking
- Customer: regional_classification for regional segmentation
- Customer: language_matrix_updated_at timestamp
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision: str = 'add_customer_profile_enhancements'
down_revision: Union[str, Sequence[str], None] = 'add_ultrathink_plus_fields'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Customer: Add language matrix for tracking language usage patterns
    # Format: {"hindi": 0.4, "english": 0.3, "hinglish": 0.3, "dominant": "hindi"}
    op.add_column(
        'customers',
        sa.Column('language_matrix', JSONB, server_default='{}', nullable=True)
    )

    # Customer: Add buying temperature (0.0 = cold, 1.0 = hot)
    # Calculated from recency, frequency, and engagement signals
    op.add_column(
        'customers',
        sa.Column('buying_temperature', sa.Float, server_default='0.0', nullable=True)
    )

    # Customer: Add regional classification for regional A/B testing
    # Values: "delhi_ncr", "mumbai", "bangalore", "tier2", "tier3", etc.
    op.add_column(
        'customers',
        sa.Column('regional_classification', sa.String(50), nullable=True)
    )

    # Customer: Track when language matrix was last updated
    op.add_column(
        'customers',
        sa.Column('language_matrix_updated_at', sa.DateTime(timezone=True), nullable=True)
    )

    # Create indexes for regional analysis
    op.create_index(
        'ix_customers_regional_classification',
        'customers',
        ['regional_classification']
    )

    op.create_index(
        'ix_customers_buying_temperature',
        'customers',
        ['buying_temperature']
    )


def downgrade() -> None:
    # Drop indexes
    op.drop_index('ix_customers_buying_temperature', table_name='customers')
    op.drop_index('ix_customers_regional_classification', table_name='customers')

    # Drop columns
    op.drop_column('customers', 'language_matrix_updated_at')
    op.drop_column('customers', 'regional_classification')
    op.drop_column('customers', 'buying_temperature')
    op.drop_column('customers', 'language_matrix')
