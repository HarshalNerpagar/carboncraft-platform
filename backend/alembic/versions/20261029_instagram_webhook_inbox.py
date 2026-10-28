"""Persist signed Instagram deliveries before acknowledgement; track IG token life."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = 'instagram_webhook_inbox_001'
down_revision = 'reengage_ledger_001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('instagram_webhook_inbox',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('body', JSONB, nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('last_error', sa.String(120)))
    op.create_index('ix_instagram_webhook_inbox_recovery', 'instagram_webhook_inbox', ['status', 'available_at'])
    op.create_index('ix_instagram_webhook_inbox_cleanup', 'instagram_webhook_inbox', ['updated_at'],
        postgresql_where=sa.text("status = 'complete' AND body <> '{}'::jsonb"))
    op.add_column('channels', sa.Column('token_expires_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('channels', sa.Column('token_refreshed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM instagram_webhook_inbox WHERE status != 'complete'")).scalar():
        raise RuntimeError('Preserve unprocessed Instagram deliveries')
    op.drop_column('channels', 'token_refreshed_at')
    op.drop_column('channels', 'token_expires_at')
    op.drop_table('instagram_webhook_inbox')
