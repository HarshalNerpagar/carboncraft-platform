"""Add performance indexes

Revision ID: add_performance_idx_20260120
Revises: 20251218_learning
Create Date: 2026-01-20

Adds CONCURRENT indexes for zero-downtime optimization:

1. conversations(status, created_at DESC) - Filter and sort by status
2. conversations(customer_id, status) - Customer conversation lookup
3. messages(conversation_id, created_at DESC) - Message timeline queries
4. customers(lead_status, lead_score DESC) - Lead prioritization

All indexes use CONCURRENTLY to avoid blocking production queries.
"""

from alembic import op


# revision identifiers, used by Alembic.
revision = 'add_performance_idx_20260120'
down_revision = '20251218_learning'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Index 1: Filter conversations by status and sort by creation date
    # Supports queries like: SELECT * FROM conversations WHERE status = 'UNREAD' ORDER BY created_at DESC
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_conversations_status_created
        ON conversations(status, created_at DESC);
    """)

    # Index 2: Lookup conversations by customer and status
    # Supports queries like: SELECT * FROM conversations WHERE customer_id = X AND status = 'UNREAD'
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_conversations_customer_status
        ON conversations(customer_id, status);
    """)

    # Index 3: Fetch messages for a conversation ordered by time
    # Supports queries like: SELECT * FROM messages WHERE conversation_id = X ORDER BY created_at DESC
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_messages_conversation_created
        ON messages(conversation_id, created_at DESC);
    """)

    # Index 4: Sort customers by lead status and score
    # Supports queries like: SELECT * FROM customers WHERE lead_status = 'HOT' ORDER BY lead_score DESC
    op.execute("""
        CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_customers_lead_status_score
        ON customers(lead_status, lead_score DESC);
    """)


def downgrade() -> None:
    # Drop all indexes created in upgrade
    # Also use CONCURRENTLY to avoid blocking production
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS idx_conversations_status_created;")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS idx_conversations_customer_status;")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS idx_messages_conversation_created;")
    op.execute("DROP INDEX CONCURRENTLY IF EXISTS idx_customers_lead_status_score;")
