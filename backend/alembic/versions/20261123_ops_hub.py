"""Mira Ops Hub: ten new ops_* tables (ARCHITECTURE.md §3).

Additive only: new tables and their indexes. No existing table, column, type or row is touched, no enum is
created (status/kind columns are short strings). Nothing is seeded: ops_config rows fall back to code defaults
(hub.enabled = false), and staff are seeded by services/ops/staff.seed_staff() when the orchestrator chooses.
Downgrade drops exactly these ten tables.

Revision ID: ops_hub_001
Revises: owed_items_001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

revision = 'ops_hub_001'
down_revision = 'owed_items_001'
branch_labels = None
depends_on = None

EMPTY_JSON = sa.text("'{}'::jsonb")
EMPTY_TEXTS = sa.text("'{}'::text[]")


def ts(name, nullable=True, now=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, **({'server_default': sa.func.now()} if now else {}))


def uuid_fk(name, target, ondelete, nullable=True, **kw):
    return sa.Column(name, UUID(as_uuid=True), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable, **kw)


def upgrade():
    op.create_table(
        'ops_config',
        sa.Column('key', sa.String(32), primary_key=True),
        sa.Column('value', JSONB, nullable=False, server_default=EMPTY_JSON),
        ts('updated_at', False, True),
        sa.Column('updated_by', sa.String(64)),
    )
    op.create_table(
        'ops_staff',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('key', sa.String(24), nullable=False, unique=True),
        sa.Column('display_name', sa.String(64), nullable=False),
        sa.Column('roles', ARRAY(sa.Text), nullable=False, server_default=EMPTY_TEXTS),
        sa.Column('telegram_user_id', sa.BigInteger, unique=True),
        sa.Column('telegram_username', sa.String(64)),
        sa.Column('phone', sa.String(20)),
        uuid_fk('agent_id', 'agents.id', 'SET NULL'),
        sa.Column('lang', sa.String(4), nullable=False, server_default='en'),
        sa.Column('hours', JSONB),
        sa.Column('active', sa.Boolean, nullable=False, server_default=sa.text('true')),
        ts('joined_at'),
        ts('created_at', False, True),
    )
    op.create_index('ix_ops_staff_telegram_user_id', 'ops_staff', ['telegram_user_id'])
    op.create_table(
        'ops_order_state',
        uuid_fk('order_id', 'orders.id', 'CASCADE', nullable=False, primary_key=True),
        sa.Column('stage', sa.String(32), nullable=False),
        ts('stage_since', False, True),
        sa.Column('hold_reason', sa.Text),
        sa.Column('held_from_stage', sa.String(32)),
        uuid_fk('assignee_staff_id', 'ops_staff.id', 'SET NULL'),
        ts('due_at'),
        ts('promised_date'),
        sa.Column('live', sa.Boolean, nullable=False, server_default=sa.text('true')),
        ts('last_activity_at', False, True),
        sa.Column('version', sa.Integer, nullable=False, server_default='1'),
        sa.Column('flags', JSONB, nullable=False, server_default=EMPTY_JSON),
        ts('created_at', False, True),
    )
    op.create_index('ix_ops_order_state_stage_live', 'ops_order_state', ['stage'], postgresql_where=sa.text('live'))
    op.create_table(
        'ops_order_events',
        sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
        uuid_fk('order_id', 'orders.id', 'CASCADE', nullable=False),
        sa.Column('kind', sa.String(24), nullable=False),
        sa.Column('transition', sa.String(24)),
        sa.Column('from_stage', sa.String(32)),
        sa.Column('to_stage', sa.String(32)),
        sa.Column('version', sa.Integer),
        uuid_fk('actor_staff_id', 'ops_staff.id', 'SET NULL'),
        sa.Column('actor_kind', sa.String(16), nullable=False),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('payload', JSONB, nullable=False, server_default=EMPTY_JSON),
        sa.Column('note', sa.Text),
        ts('created_at', False, True),
    )
    op.create_index('ix_ops_order_events_order_created', 'ops_order_events', ['order_id', 'created_at'])
    op.create_table(
        'ops_actions',
        sa.Column('id', sa.String(8), primary_key=True),
        sa.Column('kind', sa.String(32), nullable=False),
        uuid_fk('order_id', 'orders.id', 'CASCADE'),
        sa.Column('params', JSONB, nullable=False, server_default=EMPTY_JSON),
        sa.Column('proposed_by', sa.String(24), nullable=False),
        sa.Column('allowed_roles', ARRAY(sa.Text), nullable=False, server_default=EMPTY_TEXTS),
        sa.Column('status', sa.String(16), nullable=False, server_default='pending'),
        uuid_fk('decided_by_staff_id', 'ops_staff.id', 'SET NULL'),
        ts('decided_at'),
        ts('expires_at'),
        sa.Column('result', JSONB),
        ts('created_at', False, True),
    )
    op.create_index('ix_ops_actions_status_expires', 'ops_actions', ['status', 'expires_at'])
    op.create_table(
        'ops_tg_messages',
        sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column('chat_id', sa.BigInteger, nullable=False),
        sa.Column('message_id', sa.Integer, nullable=False),
        sa.Column('thread_id', sa.Integer),
        sa.Column('kind', sa.String(16), nullable=False),
        uuid_fk('order_id', 'orders.id', 'CASCADE'),
        sa.Column('action_id', sa.String(8), sa.ForeignKey('ops_actions.id', ondelete='SET NULL')),
        sa.Column('stage', sa.String(32)),
        sa.Column('render_hash', sa.String(64)),
        ts('created_at', False, True),
        ts('edited_at'),
        sa.Column('superseded', sa.Boolean, nullable=False, server_default=sa.text('false')),
        sa.UniqueConstraint('chat_id', 'message_id', name='uq_ops_tg_messages_chat_message'),
    )
    op.create_index('ix_ops_tg_messages_order_live', 'ops_tg_messages', ['order_id'], postgresql_where=sa.text('NOT superseded'))
    op.create_table(
        'ops_tg_updates',
        sa.Column('update_id', sa.BigInteger, primary_key=True, autoincrement=False),
        sa.Column('kind', sa.String(32)),
        sa.Column('from_user_id', sa.BigInteger),
        sa.Column('chat_id', sa.BigInteger),
        ts('received_at', False, True),
        ts('processed_at'),
        sa.Column('error', sa.Text),
        sa.Column('payload', JSONB),
    )
    op.create_table(
        'ops_outbox',
        sa.Column('id', sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column('channel', sa.String(16), nullable=False, server_default='telegram'),
        sa.Column('method', sa.String(48), nullable=False),
        sa.Column('chat_id', sa.BigInteger),
        sa.Column('thread_id', sa.Integer),
        sa.Column('payload', JSONB, nullable=False, server_default=EMPTY_JSON),
        sa.Column('meta', JSONB, nullable=False, server_default=EMPTY_JSON),
        uuid_fk('order_id', 'orders.id', 'CASCADE'),
        sa.Column('dedupe_key', sa.String(128), unique=True),
        sa.Column('priority', sa.SmallInteger, nullable=False, server_default='5'),
        sa.Column('status', sa.String(12), nullable=False, server_default='queued'),
        sa.Column('attempts', sa.Integer, nullable=False, server_default='0'),
        ts('next_attempt_at', False, True),
        sa.Column('result', JSONB),
        sa.Column('last_error', sa.Text),
        ts('created_at', False, True),
    )
    op.create_index('ix_ops_outbox_status_next', 'ops_outbox', ['status', 'next_attempt_at'])
    op.create_table(
        'ops_memory',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('scope_type', sa.String(16), nullable=False),
        sa.Column('scope_id', UUID(as_uuid=True)),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('text', sa.Text, nullable=False),
        sa.Column('status', sa.String(12), nullable=False, server_default='active'),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('source_ref', sa.String(128)),
        uuid_fk('author_staff_id', 'ops_staff.id', 'SET NULL'),
        uuid_fk('approved_by_staff_id', 'ops_staff.id', 'SET NULL'),
        ts('created_at', False, True),
        ts('retired_at'),
    )
    op.create_index('ix_ops_memory_scope', 'ops_memory', ['scope_type', 'scope_id'])
    op.create_table(
        'ops_files',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        uuid_fk('order_id', 'orders.id', 'CASCADE'),
        sa.Column('kind', sa.String(24), nullable=False),
        sa.Column('storage_path', sa.Text),
        sa.Column('tg_file_id', sa.String(255)),
        sa.Column('tg_file_unique_id', sa.String(64)),
        sa.Column('sha256', sa.String(64)),
        sa.Column('mime', sa.String(100)),
        sa.Column('bytes', sa.Integer),
        uuid_fk('uploaded_by_staff_id', 'ops_staff.id', 'SET NULL'),
        ts('created_at', False, True),
        sa.UniqueConstraint('sha256', 'order_id', name='uq_ops_files_sha_order'),
    )
    op.create_index('ix_ops_files_order', 'ops_files', ['order_id'])


def downgrade():
    # Reverse dependency order; indexes and constraints go with their tables.
    for table in ('ops_files', 'ops_memory', 'ops_outbox', 'ops_tg_updates', 'ops_tg_messages', 'ops_actions',
                  'ops_order_events', 'ops_order_state', 'ops_staff', 'ops_config'):
        op.drop_table(table)
