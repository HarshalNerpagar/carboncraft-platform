"""Add failed_at / failure_reason to messages (WhatsApp delivery receipts)

WhatsApp Cloud API status webhooks (delivered/read/failed) are now written back
onto the originating message row so the dashboard can render real ticks.
delivered_at/read_at already exist; this adds the failure pair.

Index note: status lookups query messages by whatsapp_message_id on every
webhook. That column is ALREADY indexed twice — ix_messages_whatsapp_message_id
(from the initial migration's index=True) and the partial unique index
ix_messages_whatsapp_message_id_unique (20251211, used by deduplication) — so
no new index is created here.

Additive only; safe to apply online.

Revision ID: msg_delivery_failure_001
Revises: website_events_001
Create Date: 2026-07-25
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "msg_delivery_failure_001"
down_revision: Union[str, None] = "website_events_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # IF NOT EXISTS keeps the migration re-runnable (same safety pattern as the
    # whatsapp_message_id unique-index migration).
    op.execute(
        "ALTER TABLE messages ADD COLUMN IF NOT EXISTS failed_at TIMESTAMPTZ NULL"
    )
    op.execute(
        "ALTER TABLE messages ADD COLUMN IF NOT EXISTS failure_reason VARCHAR(255) NULL"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS failure_reason")
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS failed_at")
