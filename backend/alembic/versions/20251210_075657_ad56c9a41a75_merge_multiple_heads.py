"""merge_multiple_heads

Revision ID: ad56c9a41a75
Revises: a1b2c3d4e5f6, add_conv_indexes
Create Date: 2025-12-10 07:56:57.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ad56c9a41a75'
down_revision: Union[str, Sequence[str], None] = ('a1b2c3d4e5f6', 'add_conv_indexes')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
