"""Durable checkout recovery and replay-safe browser observations."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision = "journey_checkout_001"
down_revision = "pilot_collaboration_001"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("journey_checkout_intents",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("brand_id", pg.UUID(as_uuid=True), sa.ForeignKey("brands.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("cart_hash", sa.String(64), nullable=False),
        sa.Column("cart", pg.JSONB(), nullable=False), sa.Column("context", pg.JSONB()),
        sa.Column("context_status", sa.String(16), nullable=False),
        sa.Column("session_id", sa.String(64)), sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False), sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("provider_order_id", sa.String(64), unique=True),
        sa.Column("order_id", pg.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="SET NULL")),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("brand_id", "request_key", name="uq_journey_checkout_request"))
    for column in ("brand_id", "session_id", "order_id"):
        op.create_index("ix_journey_checkout_intents_" + column, "journey_checkout_intents", [column])
    op.add_column("website_events", sa.Column("event_id", pg.UUID(as_uuid=True)))
    op.add_column("website_events", sa.Column("occurred_at", sa.DateTime(timezone=True)))
    op.create_unique_constraint("uq_website_event_producer", "website_events", ["brand_id", "event_id"])

def downgrade():
    op.drop_constraint("uq_website_event_producer", "website_events", type_="unique")
    op.drop_column("website_events", "occurred_at")
    op.drop_column("website_events", "event_id")
    op.drop_table("journey_checkout_intents")
