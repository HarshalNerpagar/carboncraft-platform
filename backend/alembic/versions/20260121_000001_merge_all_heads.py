"""Merge all heads

Revision ID: merge_heads_20260121
Revises: add_pattern_fields_20260120, add_conv_value_20260120, add_learning_alerts, add_learning_cycle_fields_20260120, 0f8883ecda26
Create Date: 2026-01-21

Merges all outstanding migration heads into a single head for the training system.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'merge_heads_20260121'
down_revision: Union[str, Sequence[str], None] = (
    'add_pattern_fields_20260120',
    'add_conv_value_20260120',
    'add_learning_alerts',
    'add_learning_cycle_fields_20260120',
    '0f8883ecda26',
    'ultrathink_001'
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
