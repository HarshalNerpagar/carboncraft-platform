"""add_card_design_to_orders

Revision ID: ede628646e07
Revises: 3be83a079b07
Create Date: 2025-12-01 15:15:21.704963

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'ede628646e07'
down_revision: Union[str, None] = '3be83a079b07'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add card_design column to orders table
    op.add_column('orders', sa.Column('card_design', sa.String(length=200), nullable=True, comment="Product/design name (e.g., 'Matte Black Metal Card')"))


def downgrade() -> None:
    op.drop_column('orders', 'card_design')
