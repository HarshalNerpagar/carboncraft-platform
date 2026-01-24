"""Merge training infrastructure migrations

Revision ID: merge_training_heads_20260122
Revises: extend_training_20260121, fix_handling_quality_type
Create Date: 2026-01-22

Merges:
- extend_training_20260121: Extended training tables
- fix_handling_quality_type: Fixed handling_quality String->Float
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'merge_training_heads_20260122'
down_revision: Union[str, Sequence[str], None] = (
    'extend_training_20260121',
    'fix_handling_quality_type',
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
