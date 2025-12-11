"""Add unique constraint on whatsapp_message_id

Revision ID: unique_wa_msg_id_001
Revises: claude_tracking_001
Create Date: 2025-12-11

Adds a partial unique constraint on messages.whatsapp_message_id to prevent
duplicate messages from being inserted when Redis deduplication fails.
WhatsApp webhooks can deliver the same message multiple times, and this
database constraint provides a safety net at the database level.
"""
from alembic import op

# revision identifiers, used by Alembic.
revision = 'unique_wa_msg_id_001'
down_revision = 'claude_tracking_001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add a partial unique index on whatsapp_message_id where it's not NULL
    # This prevents duplicate messages while allowing multiple NULL values
    # (for messages not sent via WhatsApp)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS ix_messages_whatsapp_message_id_unique
        ON messages (whatsapp_message_id)
        WHERE whatsapp_message_id IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_messages_whatsapp_message_id_unique")
