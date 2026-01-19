"""Add performance indexes for inbox optimization

Revision ID: perf_indexes_20250114
Revises: add_conv_indexes
Create Date: 2025-01-14

Adds critical composite indexes to fix slow inbox loading:

1. conversations(status, last_customer_message_at DESC) - Inbox list sorting
2. messages(conversation_id, created_at DESC) - Last message batch queries
3. conversations(assigned_to_id, status, last_customer_message_at DESC) - Agent inbox
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'perf_indexes_20250114'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Composite index for inbox list query: WHERE status = X ORDER BY last_customer_message_at DESC
    # This is the most common query pattern in the inbox
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_conversations_status_last_msg
        ON conversations (status, last_customer_message_at DESC NULLS LAST);
    """)

    # Composite index for messages batch query: WHERE conversation_id IN (...) ORDER BY created_at DESC
    # Critical for the _batch_fetch_message_data function that uses ROW_NUMBER() window function
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_messages_conv_created_desc
        ON messages (conversation_id, created_at DESC);
    """)

    # Composite index for agent's assigned conversations query
    # Supports: WHERE assigned_to_id = X ORDER BY last_customer_message_at DESC
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_conversations_agent_last_msg
        ON conversations (assigned_to_id, last_customer_message_at DESC NULLS LAST)
        WHERE assigned_to_id IS NOT NULL;
    """)

    # Composite index for unassigned conversations query
    # Supports: WHERE assigned_to_id IS NULL AND status != 'closed' ORDER BY last_customer_message_at DESC
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_conversations_unassigned
        ON conversations (last_customer_message_at DESC NULLS LAST)
        WHERE assigned_to_id IS NULL;
    """)


def downgrade() -> None:
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_conversations_status_last_msg;")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_messages_conv_created_desc;")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_conversations_agent_last_msg;")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_conversations_unassigned;")
