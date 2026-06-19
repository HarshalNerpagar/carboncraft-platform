"""Add brands + channels tables and brand/channel FKs on conversations

Phase 1 of the multi-brand unified inbox. Additive and reversible:
- Creates `brands` and `channels` (connected-account registry).
- Seeds the CarbonCraft + Metal Express brands and the CarbonCraft WhatsApp
  channel (from env WHATSAPP_PHONE_NUMBER_ID). The Metal Express channel is
  seeded later, once its phone_number_id is known.
- Adds nullable channel_id/brand_id FKs to conversations and backfills every
  existing conversation to CarbonCraft (all current data is CarbonCraft/WhatsApp).

NOT NULL is deferred to a follow-up migration (add_brands_channels_notnull) so a
resolver bug can never force a mandatory column before the app is verified.

Revision ID: add_brands_channels_001
Revises: drop_ai_learning_001
Create Date: 2026-06-20
"""

import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "add_brands_channels_001"
down_revision = "drop_ai_learning_001"
branch_labels = None
depends_on = None

# Deterministic seed UUIDs — stable references for the backfill and for later inserts.
CARBONCRAFT_BRAND_ID = "11111111-1111-1111-1111-111111111111"
METALEXPRESS_BRAND_ID = "22222222-2222-2222-2222-222222222222"
CARBONCRAFT_CHANNEL_ID = "33333333-3333-3333-3333-333333333333"
METALEXPRESS_CHANNEL_ID = "44444444-4444-4444-4444-444444444444"

# Metal Express WhatsApp Cloud API identity (discovered from the Meta business
# portfolio that owns both WABAs; the shared env token can send for it).
METALEXPRESS_PHONE_NUMBER_ID = "1128312703707724"
METALEXPRESS_DISPLAY_NUMBER = "+91 89997 37017"


def upgrade() -> None:
    # Fail loud rather than seed a guessed/empty number — an empty phone_number_id
    # would silently break inbound routing for the existing CarbonCraft line.
    cc_phone_number_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if not cc_phone_number_id:
        raise RuntimeError(
            "WHATSAPP_PHONE_NUMBER_ID is not set; cannot seed the CarbonCraft channel. "
            "Set it in the environment before running this migration."
        )

    # --- brands ---
    op.create_table(
        "brands",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("slug", sa.String(50), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("color", sa.String(20), nullable=False, server_default="#6b7280"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_brands_slug", "brands", ["slug"], unique=True)

    # --- channels (reuses the existing 'conversationchannel' enum type) ---
    channel_type_enum = postgresql.ENUM(
        "whatsapp", "instagram", name="conversationchannel", create_type=False
    )
    op.create_table(
        "channels",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "brand_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("brands.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "channel_type",
            channel_type_enum,
            nullable=False,
            server_default="whatsapp",
        ),
        sa.Column("phone_number_id", sa.String(64), nullable=False),
        sa.Column("display_phone_number", sa.String(32), nullable=True),
        sa.Column("access_token", sa.String(512), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_channels_brand_id", "channels", ["brand_id"])
    op.create_index(
        "ix_channels_phone_number_id", "channels", ["phone_number_id"], unique=True
    )

    # --- seed brands ---
    op.execute(
        sa.text(
            "INSERT INTO brands (id, slug, name, color, is_active, created_at) VALUES "
            "(CAST(:cc_id AS uuid), 'carboncraft', 'CarbonCraft', '#16a34a', true, now()), "
            "(CAST(:me_id AS uuid), 'metalexpress', 'Metal Express', '#a16207', true, now())"
        ).bindparams(cc_id=CARBONCRAFT_BRAND_ID, me_id=METALEXPRESS_BRAND_ID)
    )

    # --- seed the CarbonCraft WhatsApp channel (existing live number) ---
    op.execute(
        sa.text(
            "INSERT INTO channels "
            "(id, brand_id, channel_type, phone_number_id, display_phone_number, "
            "is_active, created_at) "
            "VALUES (CAST(:ch_id AS uuid), CAST(:brand_id AS uuid), 'whatsapp', "
            ":pnid, :disp, true, now())"
        ).bindparams(
            ch_id=CARBONCRAFT_CHANNEL_ID,
            brand_id=CARBONCRAFT_BRAND_ID,
            pnid=cc_phone_number_id,
            disp="+91 89990 10753",
        )
    )

    # --- seed the Metal Express WhatsApp channel (new number, shared token) ---
    # The row is safe to create now: it simply enables correct routing once the
    # Chat_Bot app is subscribed to the Metal Express WABA's webhooks.
    op.execute(
        sa.text(
            "INSERT INTO channels "
            "(id, brand_id, channel_type, phone_number_id, display_phone_number, "
            "is_active, created_at) "
            "VALUES (CAST(:ch_id AS uuid), CAST(:brand_id AS uuid), 'whatsapp', "
            ":pnid, :disp, true, now())"
        ).bindparams(
            ch_id=METALEXPRESS_CHANNEL_ID,
            brand_id=METALEXPRESS_BRAND_ID,
            pnid=METALEXPRESS_PHONE_NUMBER_ID,
            disp=METALEXPRESS_DISPLAY_NUMBER,
        )
    )

    # --- conversations: nullable FKs + indexes (metadata-only ADD COLUMN in PG11+) ---
    op.add_column(
        "conversations",
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "conversations",
        sa.Column("brand_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_conversations_channel_id",
        "conversations",
        "channels",
        ["channel_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_conversations_brand_id",
        "conversations",
        "brands",
        ["brand_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_conversations_channel_id", "conversations", ["channel_id"])
    op.create_index("ix_conversations_brand_id", "conversations", ["brand_id"])

    # --- backfill: all existing conversations belong to CarbonCraft ---
    op.execute(
        sa.text(
            "UPDATE conversations SET channel_id = CAST(:ch_id AS uuid), "
            "brand_id = CAST(:brand_id AS uuid) WHERE channel_id IS NULL"
        ).bindparams(ch_id=CARBONCRAFT_CHANNEL_ID, brand_id=CARBONCRAFT_BRAND_ID)
    )


def downgrade() -> None:
    op.drop_index("ix_conversations_brand_id", table_name="conversations")
    op.drop_index("ix_conversations_channel_id", table_name="conversations")
    op.drop_constraint("fk_conversations_brand_id", "conversations", type_="foreignkey")
    op.drop_constraint(
        "fk_conversations_channel_id", "conversations", type_="foreignkey"
    )
    op.drop_column("conversations", "brand_id")
    op.drop_column("conversations", "channel_id")
    op.drop_index("ix_channels_phone_number_id", table_name="channels")
    op.drop_index("ix_channels_brand_id", table_name="channels")
    op.drop_table("channels")
    op.drop_index("ix_brands_slug", table_name="brands")
    op.drop_table("brands")
    # The shared 'conversationchannel' enum type is intentionally left intact — it
    # predates this migration and is still used by conversations.channel.
