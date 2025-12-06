"""Initial migration - Create all tables

Revision ID: 001
Revises:
Create Date: 2024-11-26

Creates tables for:
- customers
- conversations
- messages
- orders
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create ENUM types
    leadstatus_enum = postgresql.ENUM(
        "new_lead",
        "warm_lead",
        "hot_lead",
        "payment",
        "customer",
        "closed_won",
        "closed_lost",
        name="leadstatus",
        create_type=False,
    )
    leadstatus_enum.create(op.get_bind(), checkfirst=True)

    customersource_enum = postgresql.ENUM(
        "whatsapp",
        "instagram",
        "website",
        name="customersource",
        create_type=False,
    )
    customersource_enum.create(op.get_bind(), checkfirst=True)

    conversationstatus_enum = postgresql.ENUM(
        "active",
        "closed",
        "escalated",
        name="conversationstatus",
        create_type=False,
    )
    conversationstatus_enum.create(op.get_bind(), checkfirst=True)

    conversationchannel_enum = postgresql.ENUM(
        "whatsapp",
        "instagram",
        name="conversationchannel",
        create_type=False,
    )
    conversationchannel_enum.create(op.get_bind(), checkfirst=True)

    sendertype_enum = postgresql.ENUM(
        "customer",
        "ai",
        "agent",
        name="sendertype",
        create_type=False,
    )
    sendertype_enum.create(op.get_bind(), checkfirst=True)

    messagetype_enum = postgresql.ENUM(
        "text",
        "image",
        "audio",
        "video",
        "document",
        "sticker",
        "location",
        name="messagetype",
        create_type=False,
    )
    messagetype_enum.create(op.get_bind(), checkfirst=True)

    orderstatus_enum = postgresql.ENUM(
        "pending",
        "advance_received",
        "in_production",
        "shipped",
        "delivered",
        "cancelled",
        name="orderstatus",
        create_type=False,
    )
    orderstatus_enum.create(op.get_bind(), checkfirst=True)

    cardtype_enum = postgresql.ENUM(
        "matte_black",
        "glossy",
        "gold",
        "rose_gold",
        "custom",
        name="cardtype",
        create_type=False,
    )
    cardtype_enum.create(op.get_bind(), checkfirst=True)

    # Create customers table
    op.create_table(
        "customers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("phone", sa.String(15), nullable=False, unique=True, index=True),
        sa.Column("name", sa.String(100), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column(
            "lead_status",
            postgresql.ENUM(
                "new_lead",
                "warm_lead",
                "hot_lead",
                "payment",
                "customer",
                "closed_won",
                "closed_lost",
                name="leadstatus",
                create_type=False,
            ),
            nullable=False,
            server_default="new_lead",
        ),
        sa.Column("lead_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "source",
            postgresql.ENUM(
                "whatsapp",
                "instagram",
                "website",
                name="customersource",
                create_type=False,
            ),
            nullable=False,
            server_default="whatsapp",
        ),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("state", sa.String(100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )

    # Create conversations table
    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "status",
            postgresql.ENUM(
                "active",
                "closed",
                "escalated",
                name="conversationstatus",
                create_type=False,
            ),
            nullable=False,
            server_default="active",
        ),
        sa.Column(
            "channel",
            postgresql.ENUM(
                "whatsapp",
                "instagram",
                name="conversationchannel",
                create_type=False,
            ),
            nullable=False,
            server_default="whatsapp",
        ),
        sa.Column("assigned_to", sa.String(100), nullable=True),
        sa.Column("ai_handled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
    )

    # Create messages table
    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "sender_type",
            postgresql.ENUM(
                "customer",
                "ai",
                "agent",
                name="sendertype",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "message_type",
            postgresql.ENUM(
                "text",
                "image",
                "audio",
                "video",
                "document",
                "sticker",
                "location",
                name="messagetype",
                create_type=False,
            ),
            nullable=False,
            server_default="text",
        ),
        sa.Column("whatsapp_message_id", sa.String(100), nullable=True, index=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
            index=True,
        ),
    )

    # Create orders table
    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "card_type",
            postgresql.ENUM(
                "matte_black",
                "glossy",
                "gold",
                "rose_gold",
                "custom",
                name="cardtype",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("design_description", sa.Text(), nullable=True),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column(
            "advance_paid", sa.Numeric(10, 2), nullable=False, server_default="0"
        ),
        sa.Column(
            "status",
            postgresql.ENUM(
                "pending",
                "advance_received",
                "in_production",
                "shipped",
                "delivered",
                "cancelled",
                name="orderstatus",
                create_type=False,
            ),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("tracking_number", sa.String(100), nullable=True),
        sa.Column("shipping_address", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    # Drop tables in reverse order
    op.drop_table("orders")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("customers")

    # Drop ENUM types
    op.execute("DROP TYPE IF EXISTS cardtype")
    op.execute("DROP TYPE IF EXISTS orderstatus")
    op.execute("DROP TYPE IF EXISTS messagetype")
    op.execute("DROP TYPE IF EXISTS sendertype")
    op.execute("DROP TYPE IF EXISTS conversationchannel")
    op.execute("DROP TYPE IF EXISTS conversationstatus")
    op.execute("DROP TYPE IF EXISTS customersource")
    op.execute("DROP TYPE IF EXISTS leadstatus")
