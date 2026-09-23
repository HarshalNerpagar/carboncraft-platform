"""Persist original currency and destination for staged UAE checkout."""
from alembic import op
import sqlalchemy as sa
revision = "uae_order_market_001"
down_revision = "direct_upi_001"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("orders", sa.Column("currency", sa.String(3), nullable=False, server_default="INR"))
    op.add_column("orders", sa.Column("market", sa.String(2), nullable=False, server_default="IN"))
    op.add_column("orders", sa.Column("shipping_country", sa.String(2), nullable=False, server_default="IN"))

def downgrade():
    for column in ("shipping_country", "market", "currency"):
        op.drop_column("orders", column)
