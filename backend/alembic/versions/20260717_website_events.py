"""Add website_events table (first-party storefront analytics).

One row per client analytics beacon (page_view + funnel events) from the brand
storefronts, powering the admin-only Website Analytics dashboard. Privacy-clean
(Plausible-style): visitor_id is a daily-rotating hash derived at ingest; raw
IP/UA are never stored. Additive only; safe to apply online.

Revision ID: website_events_001
Revises: razorpay_order_uidx_001
Create Date: 2026-07-17
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "website_events_001"
down_revision: Union[str, None] = "razorpay_order_uidx_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "website_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "brand_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("brands.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event", sa.String(48), nullable=False),
        sa.Column("session_id", sa.String(64), nullable=False),
        sa.Column("visitor_id", sa.String(64), nullable=False),
        sa.Column("path", sa.String(500), nullable=False, server_default="/"),
        sa.Column("referrer", sa.String(500), nullable=True),
        sa.Column("utm_source", sa.String(100), nullable=True),
        sa.Column("utm_medium", sa.String(100), nullable=True),
        sa.Column("utm_campaign", sa.String(100), nullable=True),
        sa.Column("country", sa.String(2), nullable=True),
        sa.Column("device", sa.String(16), nullable=True),
        sa.Column("browser", sa.String(24), nullable=True),
        sa.Column("value", sa.Numeric(10, 2), nullable=True),
        sa.Column("meta", postgresql.JSONB, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    # Every aggregate query filters brand + time window first.
    op.create_index("ix_website_events_brand_created", "website_events", ["brand_id", "created_at"])
    # Session rollups (bounce/duration) group by session.
    op.create_index("ix_website_events_session", "website_events", ["session_id"])
    # Funnel steps count sessions per event name in a window.
    op.create_index("ix_website_events_event_created", "website_events", ["event", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_website_events_event_created", table_name="website_events")
    op.drop_index("ix_website_events_session", table_name="website_events")
    op.drop_index("ix_website_events_brand_created", table_name="website_events")
    op.drop_table("website_events")
