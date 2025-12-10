"""add conversation indexes

Revision ID: add_conv_indexes
Revises:
Create Date: 2025-12-08

Adds performance indexes to conversations table:
- status: Frequently filtered by status
- needs_attention: Agent attention queue filtering
- started_at: Date sorting/filtering
- last_customer_message_at: Inbox ordering
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'add_conv_indexes'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create indexes if they don't exist
    # Using IF NOT EXISTS pattern for idempotency

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_conversations_status
        ON conversations (status);
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_conversations_needs_attention
        ON conversations (needs_attention);
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_conversations_started_at
        ON conversations (started_at);
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_conversations_last_customer_message_at
        ON conversations (last_customer_message_at);
    """)

    # Composite index for common inbox query pattern
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_conversations_status_last_msg
        ON conversations (status, last_customer_message_at DESC NULLS LAST);
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_conversations_status;")
    op.execute("DROP INDEX IF EXISTS ix_conversations_needs_attention;")
    op.execute("DROP INDEX IF EXISTS ix_conversations_started_at;")
    op.execute("DROP INDEX IF EXISTS ix_conversations_last_customer_message_at;")
    op.execute("DROP INDEX IF EXISTS ix_conversations_status_last_msg;")
