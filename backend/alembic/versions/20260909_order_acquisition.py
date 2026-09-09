"""Persist optional website acquisition labels on orders.

Revision ID: order_acquisition_001
Revises: ad_attribution_001
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "order_acquisition_001"
down_revision = "ad_attribution_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("acquisition", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "acquisition")
