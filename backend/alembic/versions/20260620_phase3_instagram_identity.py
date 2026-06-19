"""Phase 3: Instagram identity — phone nullable + instagram fields

Additive and reversible:
- customers.phone -> nullable (UNIQUE kept; Postgres allows many NULLs so WhatsApp
  de-duplication still holds). Lets Instagram-origin customers (no phone) exist.
- Add customers.instagram_id (unique, nullable) + customers.instagram_username.
- Add messages.instagram_message_id (nullable, indexed) for Instagram dedup.

Revision ID: phase3_instagram_identity_001
Revises: phase2_brand_notnull_001
Create Date: 2026-06-20
"""

import sqlalchemy as sa
from alembic import op

revision = "phase3_instagram_identity_001"
down_revision = "phase2_brand_notnull_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # phone: NOT NULL -> NULL (unique constraint stays)
    op.alter_column("customers", "phone", existing_type=sa.String(15), nullable=True)

    # Instagram identity columns
    op.add_column("customers", sa.Column("instagram_id", sa.String(50), nullable=True))
    op.add_column("customers", sa.Column("instagram_username", sa.String(100), nullable=True))
    op.create_index("ix_customers_instagram_id", "customers", ["instagram_id"], unique=True)

    # Instagram message id for dedup
    op.add_column("messages", sa.Column("instagram_message_id", sa.String(100), nullable=True))
    op.create_index("ix_messages_instagram_message_id", "messages", ["instagram_message_id"])


def downgrade() -> None:
    op.drop_index("ix_messages_instagram_message_id", table_name="messages")
    op.drop_column("messages", "instagram_message_id")
    op.drop_index("ix_customers_instagram_id", table_name="customers")
    op.drop_column("customers", "instagram_username")
    op.drop_column("customers", "instagram_id")
    # Best-effort: only valid if no NULL-phone (Instagram) customers exist.
    op.alter_column("customers", "phone", existing_type=sa.String(15), nullable=False)
