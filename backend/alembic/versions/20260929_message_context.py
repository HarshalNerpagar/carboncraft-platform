"""Preserve provider chronology and unresolved WhatsApp quote references."""
from alembic import op
import sqlalchemy as sa
revision = 'message_context_001'
down_revision = 'customer_pilot_production_001'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('messages', sa.Column('provider_sent_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('messages', sa.Column('reply_to_whatsapp_id', sa.String(100), nullable=True))

def downgrade():
    op.drop_column('messages', 'reply_to_whatsapp_id')
    op.drop_column('messages', 'provider_sent_at')
