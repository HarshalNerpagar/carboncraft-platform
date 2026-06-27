"""add shipments table + order/brand shipping columns

Creates the first-class `shipments` aggregate (N orders -> 1 AWB), links orders to
it via `orders.shipment_id`, and adds per-brand Shiprocket pickup config to `brands`.
All additive/nullable -> online-safe.

Revision ID: add_shipments_001
Revises: qr_verification_001
Create Date: 2026-06-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "add_shipments_001"
down_revision: Union[str, None] = "qr_verification_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SHIPMENT_STATUS_VALUES = (
    "draft",
    "sr_order_created",
    "awb_assigned",
    "label_generated",
    "pickup_scheduled",
    "in_transit",
    "out_for_delivery",
    "delivered",
    "rto",
    "cancelled",
    "failed",
)


def upgrade() -> None:
    bind = op.get_bind()

    shipment_status = postgresql.ENUM(
        *SHIPMENT_STATUS_VALUES, name="shipmentstatus"
    )
    shipment_status.create(bind, checkfirst=True)

    op.create_table(
        "shipments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("shipment_number", sa.String(length=24), nullable=False),
        sa.Column("brand_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*SHIPMENT_STATUS_VALUES, name="shipmentstatus", create_type=False),
            nullable=False,
            server_default="draft",
        ),
        sa.Column("payment_method", sa.String(length=10), nullable=False, server_default="Prepaid"),
        sa.Column("ship_to_name", sa.String(length=100), nullable=True),
        sa.Column("ship_to_phone", sa.String(length=20), nullable=True),
        sa.Column("ship_to_address", sa.Text(), nullable=True),
        sa.Column("ship_to_city", sa.String(length=100), nullable=True),
        sa.Column("ship_to_state", sa.String(length=100), nullable=True),
        sa.Column("ship_to_pincode", sa.String(length=10), nullable=True),
        sa.Column("ship_to_landmark", sa.String(length=200), nullable=True),
        sa.Column("address_hash", sa.String(length=64), nullable=True),
        sa.Column("total_weight_kg", sa.Numeric(7, 3), nullable=True),
        sa.Column("length_cm", sa.Numeric(7, 2), nullable=True),
        sa.Column("breadth_cm", sa.Numeric(7, 2), nullable=True),
        sa.Column("height_cm", sa.Numeric(7, 2), nullable=True),
        sa.Column("sub_total", sa.Numeric(12, 2), nullable=True),
        sa.Column("item_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("shiprocket_order_id", sa.Integer(), nullable=True),
        sa.Column("shiprocket_shipment_id", sa.Integer(), nullable=True),
        sa.Column("awb_code", sa.String(length=50), nullable=True),
        sa.Column("courier_company_id", sa.Integer(), nullable=True),
        sa.Column("courier_name", sa.String(length=100), nullable=True),
        sa.Column("pickup_location_nickname", sa.String(length=100), nullable=True),
        sa.Column("pickup_token_number", sa.String(length=50), nullable=True),
        sa.Column("label_url", sa.Text(), nullable=True),
        sa.Column("manifest_url", sa.Text(), nullable=True),
        sa.Column("invoice_url", sa.Text(), nullable=True),
        sa.Column("sr_status_id", sa.Integer(), nullable=True),
        sa.Column("sr_status_label", sa.String(length=64), nullable=True),
        sa.Column("tracking_events", postgresql.JSONB(), nullable=True),
        sa.Column("edd", sa.Date(), nullable=True),
        sa.Column("last_tracked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pickup_scheduled_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_by_agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_agent_id"], ["agents.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_shipments_shipment_number", "shipments", ["shipment_number"], unique=True)
    op.create_index("ix_shipments_idempotency_key", "shipments", ["idempotency_key"], unique=True)
    op.create_index("ix_shipments_brand_id", "shipments", ["brand_id"])
    op.create_index("ix_shipments_status", "shipments", ["status"])
    op.create_index("ix_shipments_awb_code", "shipments", ["awb_code"])
    op.create_index("ix_shipments_shiprocket_order_id", "shipments", ["shiprocket_order_id"])
    op.create_index("ix_shipments_shiprocket_shipment_id", "shipments", ["shiprocket_shipment_id"])
    op.create_index("ix_shipments_address_hash", "shipments", ["address_hash"])
    op.create_index("ix_shipments_ship_to_pincode", "shipments", ["ship_to_pincode"])

    # Link orders to their shipment
    op.add_column("orders", sa.Column("shipment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_index("ix_orders_shipment_id", "orders", ["shipment_id"])
    op.create_foreign_key(
        "fk_orders_shipment_id", "orders", "shipments", ["shipment_id"], ["id"], ondelete="SET NULL"
    )

    # Per-brand Shiprocket pickup config
    op.add_column("brands", sa.Column("shiprocket_pickup_location", sa.String(length=100), nullable=True))
    op.add_column("brands", sa.Column("default_weight_kg", sa.Numeric(7, 3), nullable=True))

    # Seed pickup nicknames + default parcel weight (idempotent UPDATEs).
    op.execute(
        "UPDATE brands SET shiprocket_pickup_location = 'work', default_weight_kg = 0.2 "
        "WHERE slug = 'carboncraft'"
    )
    # MetalExpress ships from the same Nashik workshop ('work') for now; switch to a
    # verified 'MetalExpress-HQ' pickup later for a distinct seller identity.
    op.execute(
        "UPDATE brands SET shiprocket_pickup_location = 'work', default_weight_kg = 0.2 "
        "WHERE slug = 'metalexpress'"
    )


def downgrade() -> None:
    op.drop_column("brands", "default_weight_kg")
    op.drop_column("brands", "shiprocket_pickup_location")

    op.drop_constraint("fk_orders_shipment_id", "orders", type_="foreignkey")
    op.drop_index("ix_orders_shipment_id", table_name="orders")
    op.drop_column("orders", "shipment_id")

    op.drop_index("ix_shipments_ship_to_pincode", table_name="shipments")
    op.drop_index("ix_shipments_address_hash", table_name="shipments")
    op.drop_index("ix_shipments_shiprocket_shipment_id", table_name="shipments")
    op.drop_index("ix_shipments_shiprocket_order_id", table_name="shipments")
    op.drop_index("ix_shipments_awb_code", table_name="shipments")
    op.drop_index("ix_shipments_status", table_name="shipments")
    op.drop_index("ix_shipments_brand_id", table_name="shipments")
    op.drop_index("ix_shipments_idempotency_key", table_name="shipments")
    op.drop_index("ix_shipments_shipment_number", table_name="shipments")
    op.drop_table("shipments")

    postgresql.ENUM(name="shipmentstatus").drop(op.get_bind(), checkfirst=True)
