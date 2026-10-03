"""Durable temporary human control and automatic handback evidence."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = 'pilot_handback_001'
down_revision = 'pilot_followups_v2_001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('customer_pilot_sessions', sa.Column('handback_state', JSONB()))
    op.add_column('customer_pilot_sessions', sa.Column('handback_due_at', sa.DateTime(timezone=True)))
    op.create_index('ix_pilot_handback_due', 'customer_pilot_sessions', ['handback_due_at'],
        postgresql_where=sa.text('handback_due_at IS NOT NULL'))
    op.create_table('customer_pilot_control_events',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('conversation_id', UUID(as_uuid=True), sa.ForeignKey('conversations.id'), nullable=False),
        sa.Column('session_id', UUID(as_uuid=True), sa.ForeignKey('customer_pilot_sessions.id')),
        sa.Column('actor_id', UUID(as_uuid=True), sa.ForeignKey('agents.id')),
        sa.Column('message_id', UUID(as_uuid=True), sa.ForeignKey('messages.id')),
        sa.Column('from_mode', sa.String(24), nullable=False),
        sa.Column('to_mode', sa.String(24), nullable=False),
        sa.Column('reason', sa.String(120), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('details', JSONB()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_pilot_control_conversation_created', 'customer_pilot_control_events',
        ['conversation_id', 'created_at'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT count(*) FROM customer_pilot_control_events')).scalar():
        raise RuntimeError('Handback audit exists; disable auto_handback_enabled instead of deleting evidence.')
    op.drop_table('customer_pilot_control_events')
    op.drop_index('ix_pilot_handback_due', table_name='customer_pilot_sessions')
    op.drop_column('customer_pilot_sessions', 'handback_due_at')
    op.drop_column('customer_pilot_sessions', 'handback_state')
