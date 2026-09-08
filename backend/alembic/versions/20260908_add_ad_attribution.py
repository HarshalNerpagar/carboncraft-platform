"""Add ad attribution capture (ad_referrals, meta_ad_labels, first_ad_* columns)

Makes the CRM record where a conversation came from, so the ads engine can put a
real cost against a real conversation:
- `ad_referrals` — append-only raw capture, one row per ad touch, idempotent on
  the provider message id so a webhook retry can never double-count.
- `meta_ad_labels` — readable ad/ad set/campaign names, pushed in by the ads
  engine (the CRM never calls the Graph API).
- `conversations.first_ad_*` / `customers.first_ad_*` — the FIRST touch, frozen.

Everything is additive and every added column is NULLable, so on PG 15 the
ALTER TABLEs are metadata-only (no table rewrite, no lock held while rows are
scanned) and the migration is instant on the live inbox tables.

The three indexes are PARTIAL (WHERE ... IS NOT NULL): almost every conversation
is organic, so the ad indexes only carry the rows the ad views actually read.

Revision ID: ad_attribution_001
Revises: msg_delivery_failure_001
Create Date: 2026-09-08
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "ad_attribution_001"
down_revision: Union[str, None] = "msg_delivery_failure_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- ad_referrals: append-only raw capture ---
    op.create_table(
        "ad_referrals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # SET NULL: a purged message must not erase the fact that the ad was clicked.
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "brand_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("brands.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        # Provider message id: WhatsApp wamid OR Instagram mid. 255 (not 128)
        # because IG mids run ~150+ chars — see messages.instagram_message_id.
        sa.Column("wamid", sa.String(255), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("source_type", sa.String(16), nullable=True),
        sa.Column("source_id", sa.String(64), nullable=True),
        sa.Column("ctwa_clid", sa.String(512), nullable=True),
        sa.Column("headline", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("media_type", sa.String(16), nullable=True),
        sa.Column("ad_slug", sa.String(64), nullable=True),
        sa.Column("raw", postgresql.JSONB, nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    # The idempotency key: webhook retries and arq redelivery both replay a touch.
    op.create_index("ix_ad_referrals_wamid", "ad_referrals", ["wamid"], unique=True)
    op.create_index("ix_ad_referrals_conversation_id", "ad_referrals", ["conversation_id"])
    op.create_index("ix_ad_referrals_customer_id", "ad_referrals", ["customer_id"])
    op.create_index("ix_ad_referrals_source_id", "ad_referrals", ["source_id"])
    op.create_index("ix_ad_referrals_ad_slug", "ad_referrals", ["ad_slug"])
    op.create_index("ix_ad_referrals_received_at", "ad_referrals", ["received_at"])

    # --- meta_ad_labels: readable names, pushed by the ads engine ---
    op.create_table(
        "meta_ad_labels",
        sa.Column("ad_id", sa.String(64), primary_key=True),
        sa.Column("ad_name", sa.String(255), nullable=True),
        sa.Column("adset_name", sa.String(255), nullable=True),
        sa.Column("campaign_name", sa.String(255), nullable=True),
        sa.Column("creative_slug", sa.String(64), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    # --- first-touch attribution columns (all nullable -> metadata-only ALTERs) ---
    op.add_column("conversations", sa.Column("first_ad_slug", sa.String(64), nullable=True))
    op.add_column("conversations", sa.Column("first_ad_id", sa.String(64), nullable=True))
    op.add_column(
        "conversations", sa.Column("first_ad_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("conversations", sa.Column("first_ad_source", sa.String(16), nullable=True))

    op.add_column("customers", sa.Column("first_ad_slug", sa.String(64), nullable=True))
    op.add_column("customers", sa.Column("first_ad_id", sa.String(64), nullable=True))
    op.add_column(
        "customers", sa.Column("first_ad_at", sa.DateTime(timezone=True), nullable=True)
    )

    # --- partial indexes (raw SQL: DESC ordering + WHERE, exactly as specified) ---
    # Inbox "Ads" folder: brand-scoped, newest first.
    op.execute(
        "CREATE INDEX ix_conversations_first_ad ON conversations "
        "(brand_id, first_ad_at DESC) WHERE first_ad_at IS NOT NULL"
    )
    # Narrowing to one creative (the ad_slug chip).
    op.execute(
        "CREATE INDEX ix_conversations_first_ad_slug ON conversations "
        "(first_ad_slug) WHERE first_ad_slug IS NOT NULL"
    )
    # Ads-engine sync: ad-sourced customers by recency.
    op.execute(
        "CREATE INDEX ix_customers_first_ad ON customers "
        "(first_ad_at DESC) WHERE first_ad_at IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_customers_first_ad")
    op.execute("DROP INDEX IF EXISTS ix_conversations_first_ad_slug")
    op.execute("DROP INDEX IF EXISTS ix_conversations_first_ad")

    op.drop_column("customers", "first_ad_at")
    op.drop_column("customers", "first_ad_id")
    op.drop_column("customers", "first_ad_slug")

    op.drop_column("conversations", "first_ad_source")
    op.drop_column("conversations", "first_ad_at")
    op.drop_column("conversations", "first_ad_id")
    op.drop_column("conversations", "first_ad_slug")

    op.drop_table("meta_ad_labels")

    op.drop_index("ix_ad_referrals_received_at", table_name="ad_referrals")
    op.drop_index("ix_ad_referrals_ad_slug", table_name="ad_referrals")
    op.drop_index("ix_ad_referrals_source_id", table_name="ad_referrals")
    op.drop_index("ix_ad_referrals_customer_id", table_name="ad_referrals")
    op.drop_index("ix_ad_referrals_conversation_id", table_name="ad_referrals")
    op.drop_index("ix_ad_referrals_wamid", table_name="ad_referrals")
    op.drop_table("ad_referrals")
