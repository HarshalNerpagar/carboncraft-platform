"""Separate durable forward inbound pickup and serialized courier OTP state."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = 'shiprocket_forward_pickup_001'
down_revision = 'dtdc_pickup_trial_001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('shiprocket_pickup_intents',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('brand_id', UUID(as_uuid=True), sa.ForeignKey('brands.id'), nullable=False),
        sa.Column('order_id', UUID(as_uuid=True), sa.ForeignKey('orders.id'), unique=True),
        sa.Column('purpose', sa.String(24), nullable=False),
        sa.Column('state', sa.String(32), nullable=False),
        sa.Column('address', JSONB), sa.Column('address_digest', sa.String(64)),
        sa.Column('order_address_digest', sa.String(64)),
        sa.Column('confirmed_at', sa.DateTime(timezone=True)), sa.Column('parcel', JSONB, nullable=False),
        sa.Column('location_name', sa.String(36)), sa.Column('location_id', sa.Integer),
        sa.Column('phone_verified', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('otp_requested', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('otp_guesses', sa.Integer, nullable=False, server_default='0'),
        sa.Column('otp_expires_at', sa.DateTime(timezone=True)),
        sa.Column('otp_next_send_at', sa.DateTime(timezone=True)),
        sa.Column('provider_reference', sa.String(40), unique=True, nullable=False),
        sa.Column('provider_order_id', sa.Integer, unique=True), sa.Column('provider_shipment_id', sa.Integer, unique=True),
        sa.Column('awb', sa.String(64), unique=True), sa.Column('courier_id', sa.Integer),
        sa.Column('courier', sa.String(120)), sa.Column('label_url', sa.Text),
        sa.Column('pickup_token', sa.String(255)), sa.Column('pickup_date', sa.String(64)),
        sa.Column('tracking_status', sa.String(120)), sa.Column('tracking_at', sa.DateTime(timezone=True)),
        sa.Column('next_run_at', sa.DateTime(timezone=True)), sa.Column('lease_until', sa.DateTime(timezone=True)),
        sa.Column('error', sa.Text),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index('uq_shiprocket_pickup_active_trial', 'shiprocket_pickup_intents', ['purpose'], unique=True,
        postgresql_where=sa.text("purpose = 'founder_trial' AND state NOT IN ('cancelled','completed')"))
    op.create_index('ix_shiprocket_pickup_due', 'shiprocket_pickup_intents', ['next_run_at'],
        postgresql_where=sa.text("state NOT IN ('cancelled','completed')"))
    op.create_table('shiprocket_pickup_steps',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('intent_id', UUID(as_uuid=True), sa.ForeignKey('shiprocket_pickup_intents.id'), nullable=False),
        sa.Column('step', sa.String(100), nullable=False), sa.Column('state', sa.String(32), nullable=False),
        sa.Column('result', JSONB),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('intent_id', 'step', name='uq_shiprocket_pickup_step'))
    op.create_table('shiprocket_pickup_otp_reservations',
        sa.Column('account', sa.String(64), primary_key=True),
        sa.Column('intent_id', UUID(as_uuid=True), sa.ForeignKey('shiprocket_pickup_intents.id')),
        sa.Column('challenge_id', UUID(as_uuid=True)), sa.Column('address_digest', sa.String(64)),
        sa.Column('state', sa.String(32), nullable=False), sa.Column('expires_at', sa.DateTime(timezone=True)),
        sa.Column('last_sent_at', sa.DateTime(timezone=True)),
        sa.Column('guesses', sa.Integer, nullable=False, server_default='0'),
        sa.Column('sends', sa.Integer, nullable=False, server_default='0'))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT count(*) FROM shiprocket_pickup_intents')).scalar():
        raise RuntimeError('Preserve courier booking and verification history')
    op.drop_table('shiprocket_pickup_otp_reservations')
    op.drop_table('shiprocket_pickup_steps')
    op.drop_table('shiprocket_pickup_intents')
