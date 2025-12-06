"""update_orderstatus_enum_values

Revision ID: d514cf34357c
Revises: ede628646e07
Create Date: 2025-12-01 15:17:44.991260

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd514cf34357c'
down_revision: Union[str, None] = 'ede628646e07'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add missing enum values to orderstatus
    # Current values: pending, advance_received, in_production, shipped, delivered, cancelled
    # Need to add: confirmed, design_pending, design_approved, quality_check, ready_to_ship, refunded

    # PostgreSQL requires ALTER TYPE to add new enum values
    op.execute("ALTER TYPE orderstatus ADD VALUE IF NOT EXISTS 'confirmed' AFTER 'pending'")
    op.execute("ALTER TYPE orderstatus ADD VALUE IF NOT EXISTS 'design_pending' AFTER 'advance_received'")
    op.execute("ALTER TYPE orderstatus ADD VALUE IF NOT EXISTS 'design_approved' AFTER 'design_pending'")
    op.execute("ALTER TYPE orderstatus ADD VALUE IF NOT EXISTS 'quality_check' AFTER 'in_production'")
    op.execute("ALTER TYPE orderstatus ADD VALUE IF NOT EXISTS 'ready_to_ship' AFTER 'quality_check'")
    op.execute("ALTER TYPE orderstatus ADD VALUE IF NOT EXISTS 'refunded' AFTER 'cancelled'")


def downgrade() -> None:
    # Note: PostgreSQL does not support removing enum values directly
    # To downgrade, you would need to:
    # 1. Create a new enum type without the values
    # 2. Update all tables to use the new type
    # 3. Drop the old type
    # This is intentionally left as a no-op for safety
    pass
