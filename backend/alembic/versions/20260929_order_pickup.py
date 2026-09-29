"""Persist purchased pickup choice and its address-verification work item."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = 'order_pickup_001'
down_revision = 'customer_pilot_usage_001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('orders', sa.Column('pickup_requested', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table('order_pickup_tasks',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('order_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('address_digest', sa.String(64)),
        sa.Column('resolution_note', sa.Text()),
        sa.Column('notice_state', sa.String(32)),
        sa.Column('notice_provider_id', sa.String(255)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))


def downgrade():
    op.drop_table('order_pickup_tasks')
    op.drop_column('orders', 'pickup_requested')
