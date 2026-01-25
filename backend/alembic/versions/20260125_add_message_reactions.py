"""Add customer reaction fields to messages table

Revision ID: add_message_reactions
Revises: add_scratchpad_storage
Create Date: 2026-01-25

Adds:
- customer_reaction_emoji: The emoji the customer reacted with (e.g., thumbs up, heart)
- customer_reaction_at: Timestamp when the customer reacted

This enables displaying customer reactions on AI/agent messages in the dashboard.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'add_message_reactions'
down_revision: Union[str, Sequence[str], None] = 'add_scratchpad_storage'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add reaction fields to messages table
    op.add_column(
        'messages',
        sa.Column('customer_reaction_emoji', sa.String(10), nullable=True,
                  comment='Emoji the customer reacted with (e.g., thumbs up, heart)')
    )
    op.add_column(
        'messages',
        sa.Column('customer_reaction_at', sa.DateTime(timezone=True), nullable=True,
                  comment='Timestamp when the customer reacted')
    )

    # Index for finding messages with reactions (useful for analytics)
    op.create_index(
        'ix_messages_customer_reaction',
        'messages',
        ['customer_reaction_emoji'],
        postgresql_where=sa.text('customer_reaction_emoji IS NOT NULL')
    )


def downgrade() -> None:
    op.drop_index('ix_messages_customer_reaction', table_name='messages')
    op.drop_column('messages', 'customer_reaction_at')
    op.drop_column('messages', 'customer_reaction_emoji')
