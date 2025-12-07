"""add_conversation_locks_table

Revision ID: 4427e2749b2b
Revises: 5d6d8ba6a786
Create Date: 2025-12-07 12:09:19.327338

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '4427e2749b2b'
down_revision: Union[str, None] = '5d6d8ba6a786'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create the enum type first
    locktype_enum = postgresql.ENUM('typing', 'responding', 'editing', name='locktype', create_type=False)
    locktype_enum.create(op.get_bind(), checkfirst=True)

    # Create the table
    op.create_table('conversation_locks',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('conversation_id', sa.UUID(), nullable=False),
        sa.Column('locked_by_id', sa.UUID(), nullable=False),
        sa.Column('lock_type', locktype_enum, nullable=False),
        sa.Column('locked_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("lock_type IN ('typing', 'responding', 'editing')", name='valid_lock_type'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['locked_by_id'], ['agents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_conversation_locks_conversation_id'), 'conversation_locks', ['conversation_id'], unique=True)
    op.create_index('ix_conversation_locks_expires', 'conversation_locks', ['expires_at'], unique=False)
    op.create_index(op.f('ix_conversation_locks_expires_at'), 'conversation_locks', ['expires_at'], unique=False)
    op.create_index(op.f('ix_conversation_locks_locked_by_id'), 'conversation_locks', ['locked_by_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_conversation_locks_locked_by_id'), table_name='conversation_locks')
    op.drop_index(op.f('ix_conversation_locks_expires_at'), table_name='conversation_locks')
    op.drop_index('ix_conversation_locks_expires', table_name='conversation_locks')
    op.drop_index(op.f('ix_conversation_locks_conversation_id'), table_name='conversation_locks')
    op.drop_table('conversation_locks')

    # Drop the enum type
    locktype_enum = postgresql.ENUM('typing', 'responding', 'editing', name='locktype', create_type=False)
    locktype_enum.drop(op.get_bind(), checkfirst=True)
