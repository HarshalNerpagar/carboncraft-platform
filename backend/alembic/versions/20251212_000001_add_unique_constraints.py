"""Add unique constraints for deduplication

Revision ID: add_unique_constraints
Revises: 5d6d8ba6a786
Create Date: 2025-12-12 00:00:00.000000

CRITICAL FIX: Adds database-level unique constraints to prevent:
1. Duplicate messages when WhatsApp retries webhook
2. Duplicate customers with same phone number

These constraints replace application-level deduplication which has race conditions.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'add_unique_constraints'
down_revision: Union[str, None] = 'c8b117391fbd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add unique constraint on customers.phone
    # This prevents duplicate customer records with the same phone number
    # Note: We use CREATE UNIQUE INDEX ... WHERE phone IS NOT NULL to allow NULL values
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS ix_customers_phone_unique
        ON customers (phone)
        WHERE phone IS NOT NULL
    """)

    # Add unique constraint on messages for whatsapp_message_id + conversation_id
    # This prevents duplicate messages when WhatsApp retries webhook delivery
    # Note: whatsapp_message_id can be NULL for messages not from WhatsApp
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS ix_messages_whatsapp_conversation_unique
        ON messages (whatsapp_message_id, conversation_id)
        WHERE whatsapp_message_id IS NOT NULL
    """)


def downgrade() -> None:
    # Remove unique indexes
    op.execute("DROP INDEX IF EXISTS ix_messages_whatsapp_conversation_unique")
    op.execute("DROP INDEX IF EXISTS ix_customers_phone_unique")
