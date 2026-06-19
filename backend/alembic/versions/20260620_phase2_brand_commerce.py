"""Phase 2: brand-scope products/orders/payments + order_prefix + seed ME products

Additive and reversible:
- Adds nullable brand_id FK to products, orders, payments.
- Adds brands.order_prefix and sets it (carboncraft->CC, metalexpress->ME).
- Backfills existing products/orders/payments to CarbonCraft.
- Seeds the 5 MetalExpress products (AmEx metal conversions).

NOT NULL on the brand_id columns is deferred to a follow-up migration after the
app is verified writing them (mirrors Phase 1).

Revision ID: phase2_brand_commerce_001
Revises: brands_channels_notnull_001
Create Date: 2026-06-20
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "phase2_brand_commerce_001"
down_revision = "brands_channels_notnull_001"
branch_labels = None
depends_on = None

CARBONCRAFT_BRAND_ID = "11111111-1111-1111-1111-111111111111"
METALEXPRESS_BRAND_ID = "22222222-2222-2222-2222-222222222222"

# MetalExpress catalog (prices in INR). compare_at is the strike-through MRP.
ME_PRODUCTS = [
    ("ME-AMEX-PLATINUM", "AMEX Platinum", "amex-platinum", 2999, 4999),
    ("ME-AMEX-GOLD", "AMEX Gold", "amex-gold", 2999, 4999),
    ("ME-BLACK-CENTURION", "Black Centurion", "black-centurion", 3499, 5999),
    ("ME-BLACK-CENTURION-FOREST", "Black Centurion Forest", "black-centurion-forest", 3499, 5999),
    ("ME-AMEX-SATELLITE", "AMEX Satellite", "amex-satellite", 3499, 5999),
]


def upgrade() -> None:
    # --- brands.order_prefix ---
    op.add_column(
        "brands",
        sa.Column("order_prefix", sa.String(8), nullable=False, server_default="CC"),
    )
    op.execute(
        sa.text("UPDATE brands SET order_prefix = 'ME' WHERE slug = 'metalexpress'")
    )

    # --- brand_id on products / orders / payments (nullable + indexed) ---
    for table in ("products", "orders", "payments"):
        op.add_column(
            table,
            sa.Column("brand_id", postgresql.UUID(as_uuid=True), nullable=True),
        )
        op.create_foreign_key(
            f"fk_{table}_brand_id", table, "brands", ["brand_id"], ["id"], ondelete="RESTRICT"
        )
        op.create_index(f"ix_{table}_brand_id", table, ["brand_id"])
        # Backfill existing rows to CarbonCraft (all current commerce is CarbonCraft).
        op.execute(
            sa.text(
                f"UPDATE {table} SET brand_id = CAST(:bid AS uuid) WHERE brand_id IS NULL"
            ).bindparams(bid=CARBONCRAFT_BRAND_ID)
        )

    # --- seed MetalExpress products ---
    for sku, name, slug, price, compare_at in ME_PRODUCTS:
        op.execute(
            sa.text(
                "INSERT INTO products "
                "(id, brand_id, sku, name, display_name, base_price, discount_percentage, "
                " final_price, compare_at_price, category, card_type, has_nfc, stock, "
                " low_stock_threshold, track_inventory, is_active, is_featured, display_order, "
                " slug, created_at, updated_at) "
                "VALUES (gen_random_uuid(), CAST(:bid AS uuid), :sku, :name, :name, :price, 0, "
                " :price, :compare_at, 'metal_card', 'american_express', false, 100, "
                " 10, true, true, false, 0, :slug, now(), now())"
            ).bindparams(
                bid=METALEXPRESS_BRAND_ID,
                sku=sku,
                name=name,
                price=price,
                compare_at=compare_at,
                slug=slug,
            )
        )


def downgrade() -> None:
    op.execute(
        sa.text("DELETE FROM products WHERE brand_id = CAST(:bid AS uuid)").bindparams(
            bid=METALEXPRESS_BRAND_ID
        )
    )
    for table in ("payments", "orders", "products"):
        op.drop_index(f"ix_{table}_brand_id", table_name=table)
        op.drop_constraint(f"fk_{table}_brand_id", table, type_="foreignkey")
        op.drop_column(table, "brand_id")
    op.drop_column("brands", "order_prefix")
