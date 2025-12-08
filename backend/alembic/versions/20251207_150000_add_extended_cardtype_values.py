"""add_extended_cardtype_values

Revision ID: a1b2c3d4e5f6
Revises: 4427e2749b2b
Create Date: 2025-12-07 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '4427e2749b2b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add extended enum values to cardtype
    # Current values: matte_black, glossy, gold, rose_gold, custom
    # Need to add: american_express, website_design, custom_design

    # PostgreSQL requires ALTER TYPE to add new enum values
    op.execute("ALTER TYPE cardtype ADD VALUE IF NOT EXISTS 'american_express'")
    op.execute("ALTER TYPE cardtype ADD VALUE IF NOT EXISTS 'website_design'")
    op.execute("ALTER TYPE cardtype ADD VALUE IF NOT EXISTS 'custom_design'")


def downgrade() -> None:
    # Note: PostgreSQL does not support removing enum values directly
    # To downgrade, you would need to:
    # 1. Create a new enum type without the values
    # 2. Update all tables to use the new type
    # 3. Drop the old type
    # This is intentionally left as a no-op for safety
    pass
