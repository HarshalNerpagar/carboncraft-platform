"""add shiprocket shipping fields

Revision ID: add_shiprocket_fields
Revises: add_message_reactions
Create Date: 2026-03-03

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'add_shiprocket_fields'
down_revision: Union[str, None] = 'add_message_reactions'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('orders', sa.Column(
        'shiprocket_order_id', sa.Integer(), nullable=True,
        comment='Shiprocket order ID',
    ))
    op.add_column('orders', sa.Column(
        'shiprocket_shipment_id', sa.Integer(), nullable=True,
        comment='Shiprocket shipment ID',
    ))
    op.add_column('orders', sa.Column(
        'shipping_mode', sa.String(length=20), nullable=True,
        comment='Shipping mode: pickup or delivery',
    ))
    op.add_column('orders', sa.Column(
        'shipping_landmark', sa.String(length=200), nullable=True,
        comment='Shipping landmark for address',
    ))
    op.create_index(
        'ix_orders_shiprocket_order_id', 'orders',
        ['shiprocket_order_id'], unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_orders_shiprocket_order_id', table_name='orders')
    op.drop_column('orders', 'shipping_landmark')
    op.drop_column('orders', 'shipping_mode')
    op.drop_column('orders', 'shiprocket_shipment_id')
    op.drop_column('orders', 'shiprocket_order_id')
