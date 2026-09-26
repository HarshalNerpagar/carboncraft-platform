"""Add opt-in outward DTDC intents and allocated docket inventory."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB
revision = 'dtdc_outbound_001'
down_revision = 'uae_order_market_001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('shipments', sa.Column('provider', sa.String(20), nullable=False, server_default='shiprocket'))
    op.create_table('dtdc_awbs',
        sa.Column('awb', sa.String(30), primary_key=True),
        sa.Column('customer_code', sa.String(30), nullable=False),
        sa.Column('state', sa.String(20), nullable=False),
        sa.Column('service_code', sa.String(60), nullable=False))
    op.create_table('dtdc_intents',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('order_id', UUID(as_uuid=True), sa.ForeignKey('orders.id'), unique=True, nullable=False),
        sa.Column('shipment_id', UUID(as_uuid=True), sa.ForeignKey('shipments.id'), unique=True),
        sa.Column('created_by', UUID(as_uuid=True), sa.ForeignKey('agents.id'), nullable=False),
        sa.Column('token_hash', sa.String(64), unique=True),
        sa.Column('expires_at', sa.DateTime(timezone=True)),
        sa.Column('state', sa.String(30), nullable=False),
        sa.Column('config', JSONB, nullable=False),
        sa.Column('payload', JSONB),
        sa.Column('awb', sa.String(30), sa.ForeignKey('dtdc_awbs.awb'), unique=True),
        sa.Column('response', JSONB),
        sa.Column('error', sa.Text),
        sa.Column('label_pdf', sa.LargeBinary),
        sa.Column('label_ready', sa.Boolean, nullable=False),
        sa.Column('next_run_at', sa.DateTime(timezone=True)),
        sa.Column('submitted_at', sa.DateTime(timezone=True)),
        sa.Column('attempts', sa.Integer, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_dtdc_intents_next_run_at', 'dtdc_intents', ['next_run_at'])
    # Explicit user-confirmed batch; no generated future allocations.
    table = sa.table('dtdc_awbs', sa.column('awb'), sa.column('customer_code'), sa.column('state'), sa.column('service_code'))
    op.bulk_insert(table, [dict(awb=f'7X{n}', customer_code='PO4362',
        state='used' if n == 123270319 else 'available', service_code='B2C PRIORITY')
        for n in range(123270319, 123270349)])


def downgrade():
    # Never erase a submitted allocation through a rollback.
    connection = op.get_bind()
    if connection.execute(sa.text('SELECT count(*) FROM dtdc_intents')).scalar():
        raise RuntimeError('DTDC intents exist; disable new bookings instead of dropping shipping history')
    op.drop_table('dtdc_intents')
    op.drop_table('dtdc_awbs')
    op.drop_column('shipments', 'provider')
