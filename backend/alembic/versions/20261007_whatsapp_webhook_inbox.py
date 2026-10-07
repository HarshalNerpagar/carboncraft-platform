"""Persist signed WhatsApp deliveries before acknowledgement."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = 'whatsapp_webhook_inbox_001'
down_revision = 'pickup_operations_001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('whatsapp_webhook_inbox',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('body', JSONB, nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('last_error', sa.String(120)))
    op.create_index('ix_whatsapp_webhook_inbox_recovery', 'whatsapp_webhook_inbox', ['status', 'available_at'])
    op.create_index('ix_whatsapp_webhook_inbox_cleanup', 'whatsapp_webhook_inbox', ['updated_at'],
        postgresql_where=sa.text("status = 'complete' AND body <> '{}'::jsonb"))


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM whatsapp_webhook_inbox WHERE status != 'complete'")).scalar():
        raise RuntimeError('Preserve unprocessed WhatsApp deliveries')
    op.drop_table('whatsapp_webhook_inbox')
