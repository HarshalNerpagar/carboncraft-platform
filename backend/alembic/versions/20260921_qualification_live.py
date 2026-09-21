"""Add durable qualification sessions, evidence and single-attempt outbox.

No enrollment or outbound messages are created by this migration.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision = 'qualification_live_001'
down_revision = 'canonical_customer_phones_001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('system_settings', sa.Column('qualification_flow_live', pg.JSONB(), nullable=True))
    op.create_table('qualification_sessions',
        sa.Column('id', pg.UUID(as_uuid=True), primary_key=True),
        sa.Column('conversation_id', pg.UUID(as_uuid=True), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('brand_id', pg.UUID(as_uuid=True), sa.ForeignKey('brands.id'), nullable=False),
        sa.Column('channel_id', pg.UUID(as_uuid=True), sa.ForeignKey('channels.id'), nullable=False),
        sa.Column('state', pg.JSONB(), nullable=False),
        sa.Column('flow_version', sa.String(40), nullable=False),
        sa.Column('status', sa.String(24), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_qualification_sessions_brand_id', 'qualification_sessions', ['brand_id'])
    op.create_index('ix_qualification_sessions_status', 'qualification_sessions', ['status'])
    op.create_table('qualification_events',
        sa.Column('id', pg.UUID(as_uuid=True), primary_key=True),
        sa.Column('session_id', pg.UUID(as_uuid=True), sa.ForeignKey('qualification_sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(40), nullable=False),
        sa.Column('action', sa.String(80)), sa.Column('dedupe_key', sa.String(255), unique=True),
        sa.Column('message_id', sa.String(255)), sa.Column('details', pg.JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    for field in ('session_id','kind','created_at'):
        op.create_index('ix_qualification_events_'+field, 'qualification_events', [field])
    op.create_table('qualification_outbox',
        sa.Column('id', pg.UUID(as_uuid=True), primary_key=True),
        sa.Column('session_id', pg.UUID(as_uuid=True), sa.ForeignKey('qualification_sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_message_id', pg.UUID(as_uuid=True), sa.ForeignKey('messages.id', ondelete='CASCADE'), nullable=False),
        sa.Column('ordinal', sa.Integer(), nullable=False), sa.Column('message', pg.JSONB(), nullable=False),
        sa.Column('status', sa.String(24), nullable=False), sa.Column('provider_message_id', sa.String(255)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('attempted_at', sa.DateTime(timezone=True)), sa.Column('sent_at', sa.DateTime(timezone=True)),
        sa.UniqueConstraint('source_message_id', 'ordinal', name='uq_qualification_source_ordinal'))
    for field in ('session_id','status','provider_message_id'):
        op.create_index('ix_qualification_outbox_'+field, 'qualification_outbox', [field])


def downgrade():
    op.drop_table('qualification_outbox')
    op.drop_table('qualification_events')
    op.drop_table('qualification_sessions')
    op.drop_column('system_settings','qualification_flow_live')
