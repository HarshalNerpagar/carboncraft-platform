"""add_dashboard_to_customersource_enum

Revision ID: 5d6d8ba6a786
Revises: 57f3538ab1a5
Create Date: 2025-12-04 21:06:58.670053

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5d6d8ba6a786'
down_revision: Union[str, None] = '57f3538ab1a5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add 'dashboard' value to customersource enum
    op.execute("ALTER TYPE customersource ADD VALUE IF NOT EXISTS 'dashboard'")


def downgrade() -> None:
    # PostgreSQL doesn't support removing enum values easily
    # This would require recreating the type and updating all references
    # For safety, we leave this as a no-op
    pass
