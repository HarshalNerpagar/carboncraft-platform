"""IG Lead Bridge tables. The state row starts in shadow mode: nothing is sent."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

revision = 'ig_bridge_001'
down_revision = 'instagram_webhook_inbox_001'
branch_labels = None
depends_on = None


def upgrade():
    ts = lambda name, **kw: sa.Column(name, sa.DateTime(timezone=True), **kw)
    op.create_table('ig_reels',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('media_id', sa.String(64), nullable=False, unique=True),
        sa.Column('keyword', sa.String(40)),
        sa.Column('aliases', ARRAY(sa.String(40)), nullable=False, server_default='{}'),
        sa.Column('card_name', sa.String(80)),
        sa.Column('fact_line', sa.String(160)),
        sa.Column('mira_brief', sa.Text()),
        sa.Column('permalink', sa.String(255)),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_by', sa.String(40), nullable=False, server_default='human'),
        ts('created_at', nullable=False, server_default=sa.func.now()),
        ts('updated_at', nullable=False, server_default=sa.func.now()))
    op.create_table('ig_bridge_actions',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('idem_key', sa.String(120), nullable=False, unique=True),
        sa.Column('channel_id', UUID(as_uuid=True), nullable=False),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('kind', sa.String(24), nullable=False),
        sa.Column('intent', sa.String(32), nullable=False),
        sa.Column('reason', sa.String(240), nullable=False),
        sa.Column('author_id', sa.String(64)),
        sa.Column('comment_id', sa.String(64)),
        sa.Column('message_mid', sa.String(160)),
        sa.Column('media_id', sa.String(64)),
        sa.Column('conversation_id', UUID(as_uuid=True)),
        sa.Column('text_key', sa.String(48)),
        sa.Column('text', sa.Text()),
        sa.Column('payload', JSONB),
        sa.Column('handoff_code', sa.String(12)),
        sa.Column('mode', sa.String(12), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        ts('scheduled_at'), ts('sent_at'),
        sa.Column('approved_by', sa.String(80)),
        sa.Column('provider_message_id', sa.String(160)),
        sa.Column('error_code', sa.String(32)),
        sa.Column('error_detail', sa.String(300)),
        ts('created_at', nullable=False, server_default=sa.func.now()),
        ts('updated_at', nullable=False, server_default=sa.func.now()))
    op.create_index('ix_ig_bridge_actions_due', 'ig_bridge_actions', ['status', 'scheduled_at'])
    op.create_index('ix_ig_bridge_actions_author', 'ig_bridge_actions', ['author_id', 'created_at'])
    op.create_index('ix_ig_bridge_actions_conversation', 'ig_bridge_actions', ['conversation_id', 'created_at'])
    op.create_table('ig_handoffs',
        sa.Column('code', sa.String(12), primary_key=True),
        sa.Column('channel_id', UUID(as_uuid=True), nullable=False),
        sa.Column('author_id', sa.String(64)),
        sa.Column('ig_conversation_id', UUID(as_uuid=True)),
        sa.Column('media_id', sa.String(64)),
        sa.Column('card_name', sa.String(80)),
        sa.Column('intent', sa.String(32)),
        sa.Column('question', sa.String(300)),
        sa.Column('clicks', sa.Integer(), nullable=False, server_default='0'),
        ts('first_clicked_at'),
        sa.Column('wa_customer_id', UUID(as_uuid=True)),
        sa.Column('wa_conversation_id', UUID(as_uuid=True)),
        ts('wa_started_at'),
        ts('created_at', nullable=False, server_default=sa.func.now()))
    op.create_table('ig_bridge_state',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('mode', sa.String(12), nullable=False, server_default='shadow'),
        sa.Column('paused', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('pause_reason', sa.String(300)),
        ts('paused_at'), ts('backoff_until'),
        sa.Column('comment_flow', sa.String(12), nullable=False, server_default='two_step'),
        sa.Column('comments_enabled', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('approved_texts', JSONB, nullable=False, server_default='{}'),
        sa.Column('settings', JSONB, nullable=False, server_default='{}'),
        sa.Column('updated_by', sa.String(80)),
        ts('updated_at', nullable=False, server_default=sa.func.now()))
    op.execute("INSERT INTO ig_bridge_state (id, mode) VALUES (1, 'shadow')")


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM ig_bridge_actions WHERE status IN ('planned','awaiting_approval')")).scalar():
        raise RuntimeError('Cancel queued Instagram bridge sends before downgrading')
    for t in ('ig_bridge_state', 'ig_handoffs', 'ig_bridge_actions', 'ig_reels'):
        op.drop_table(t)
