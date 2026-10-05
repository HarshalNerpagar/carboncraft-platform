"""Persist separately authorized inbound DTDC trials without changing outbound."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB
revision = 'dtdc_pickup_trial_001'
down_revision = 'pilot_operations_nfc_001'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('dtdc_pickup_attempts',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('order_id', UUID(as_uuid=True), sa.ForeignKey('orders.id'), unique=True, nullable=False),
        sa.Column('awb', sa.String(30), sa.ForeignKey('dtdc_awbs.awb'), unique=True, nullable=False),
        sa.Column('state', sa.String(32), nullable=False),
        sa.Column('approval_note', sa.Text, nullable=False),
        sa.Column('payload', JSONB, nullable=False),
        sa.Column('response', JSONB), sa.Column('tracking', JSONB),
        sa.Column('error', sa.Text), sa.Column('label_pdf', sa.LargeBinary),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))

def downgrade():
    if op.get_bind().execute(sa.text('SELECT count(*) FROM dtdc_pickup_attempts')).scalar():
        raise RuntimeError('Preserve inbound trial history and reserved dockets')
    op.drop_table('dtdc_pickup_attempts')
