"""Persist new-order card counts and physical inbound workshop receipts."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = 'pickup_operations_001'
down_revision = 'shiprocket_trial_intake_001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('orders', sa.Column('card_quantity', sa.Integer(), nullable=True))
    op.create_check_constraint('ck_order_card_quantity', 'orders', 'card_quantity IS NULL OR card_quantity > 0')
    op.create_table('shiprocket_pickup_receipts',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('intent_id', UUID(as_uuid=True), sa.ForeignKey('shiprocket_pickup_intents.id'), unique=True, nullable=False),
        sa.Column('order_id', UUID(as_uuid=True), sa.ForeignKey('orders.id'), nullable=False),
        sa.Column('agent_id', UUID(as_uuid=True), sa.ForeignKey('agents.id'), nullable=False),
        sa.Column('card_count', sa.Integer(), nullable=False),
        sa.Column('note', sa.String(500)),
        sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('card_count > 0', name='ck_shiprocket_pickup_receipt_cards'))
    op.create_index('ix_shiprocket_pickup_receipts_order_id', 'shiprocket_pickup_receipts', ['order_id'])
    op.create_table('shiprocket_pickup_tracking_events',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('intent_id', UUID(as_uuid=True), sa.ForeignKey('shiprocket_pickup_intents.id'), nullable=False),
        sa.Column('status', sa.String(120), nullable=False),
        sa.Column('provider_at', sa.DateTime(timezone=True)),
        sa.Column('recorded_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.UniqueConstraint('intent_id', 'fingerprint', name='uq_shiprocket_pickup_tracking_fingerprint'),
        sa.CheckConstraint("source IN ('poll','webhook')", name='ck_shiprocket_pickup_tracking_source'))
    op.create_index('ix_shiprocket_pickup_tracking_events_intent_id', 'shiprocket_pickup_tracking_events', ['intent_id'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT count(*) FROM shiprocket_pickup_receipts')).scalar() or op.get_bind().execute(sa.text('SELECT count(*) FROM shiprocket_pickup_tracking_events')).scalar():
        raise RuntimeError('Preserve staff receipt evidence')
    op.drop_table('shiprocket_pickup_tracking_events')
    op.drop_table('shiprocket_pickup_receipts')
    op.drop_constraint('ck_order_card_quantity', 'orders', type_='check')
    op.drop_column('orders', 'card_quantity')
