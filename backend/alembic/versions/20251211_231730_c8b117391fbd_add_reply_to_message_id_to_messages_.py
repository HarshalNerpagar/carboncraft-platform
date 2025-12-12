"""Add reply_to_message_id to messages table

Revision ID: c8b117391fbd
Revises: add_quick_replies_001
Create Date: 2025-12-11 23:17:30.953767

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c8b117391fbd'
down_revision: Union[str, None] = 'add_quick_replies_001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add reply_to_message_id column to messages table for reply threading
    op.add_column('messages', sa.Column(
        'reply_to_message_id',
        sa.UUID(),
        nullable=True,
        comment='Message ID this message is replying to (for threading)'
    ))
    op.create_index(
        op.f('ix_messages_reply_to_message_id'),
        'messages',
        ['reply_to_message_id'],
        unique=False
    )
    op.create_foreign_key(
        'fk_messages_reply_to_message_id',
        'messages',
        'messages',
        ['reply_to_message_id'],
        ['id'],
        ondelete='SET NULL'
    )


def downgrade() -> None:
    op.drop_constraint('fk_messages_reply_to_message_id', 'messages', type_='foreignkey')
    op.drop_index(op.f('ix_messages_reply_to_message_id'), table_name='messages')
    op.drop_column('messages', 'reply_to_message_id')
