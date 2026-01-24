"""merge_heads

Revision ID: 2637a1f02ffc
Revises: perf_indexes_20250114, add_prod_conv_analysis_20260120
Create Date: 2026-01-20 18:29:40.696894

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2637a1f02ffc'
down_revision: Union[str, None] = ('perf_indexes_20250114', 'add_prod_conv_analysis_20260120')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
