"""Add direct UPI profiles and requests, without creating any payments."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision = "direct_upi_001"
down_revision = "qualification_live_001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("upi_profiles",
        sa.Column("brand_id", UUID(as_uuid=True), sa.ForeignKey("brands.id"), primary_key=True),
        sa.Column("upi_id", sa.String(100), nullable=False),
        sa.Column("recipient_name", sa.String(100), nullable=False),
        sa.Column("account_type", sa.String(20), nullable=False),
        sa.Column("whatsapp_number", sa.String(15), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_by", UUID(as_uuid=True), sa.ForeignKey("agents.id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_table("upi_requests",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("token", sa.String(64), unique=True, nullable=False),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("amount", sa.Numeric(10,2), nullable=False),
        sa.Column("paid_at_creation", sa.Numeric(10,2), nullable=False),
        sa.Column("upi_id", sa.String(100), nullable=False),
        sa.Column("recipient_name", sa.String(100), nullable=False),
        sa.Column("whatsapp_number", sa.String(15), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("agents.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reported_at", sa.DateTime(timezone=True)),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("verified_by", UUID(as_uuid=True), sa.ForeignKey("agents.id")),
        sa.Column("bank_reference", sa.String(100), unique=True),
        sa.Column("payment_id", UUID(as_uuid=True), sa.ForeignKey("payments.id"), unique=True),
        sa.CheckConstraint("amount > 0", name="upi_request_positive_amount"))
    op.create_index("ix_upi_requests_order_id", "upi_requests", ["order_id"])


def downgrade():
    op.drop_table("upi_requests")
    op.drop_table("upi_profiles")
