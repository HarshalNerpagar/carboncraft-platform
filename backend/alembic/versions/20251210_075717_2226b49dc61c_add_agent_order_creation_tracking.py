"""add_agent_order_creation_tracking

Revision ID: 2226b49dc61c
Revises: ad56c9a41a75
Create Date: 2025-12-10 07:57:17.614748

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '2226b49dc61c'
down_revision: Union[str, None] = 'ad56c9a41a75'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create the enum types using raw SQL
    op.execute("CREATE TYPE ordercreatedbytype AS ENUM ('website', 'agent', 'system')")
    op.execute("""
        CREATE TYPE orderauditaction AS ENUM (
            'created', 'status_changed', 'payment_received', 'payment_refunded',
            'details_updated', 'shipping_updated', 'tracking_added',
            'agent_assigned', 'agent_unassigned', 'flagged_for_review',
            'flag_cleared', 'verified_by_admin', 'cancelled', 'refunded'
        )
    """)

    # Create order_audit_logs table using raw SQL to avoid enum auto-creation issues
    op.execute("""
        CREATE TABLE order_audit_logs (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            order_id UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
            agent_id UUID REFERENCES agents(id) ON DELETE SET NULL,
            action orderauditaction NOT NULL,
            description VARCHAR(500),
            old_value JSONB,
            new_value JSONB,
            ip_address VARCHAR(45),
            user_agent TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)

    # Create indexes for order_audit_logs
    op.create_index('ix_order_audit_logs_action', 'order_audit_logs', ['action'])
    op.create_index('ix_order_audit_logs_agent_id', 'order_audit_logs', ['agent_id'])
    op.create_index('ix_order_audit_logs_created_at', 'order_audit_logs', ['created_at'])
    op.create_index('ix_order_audit_logs_order_id', 'order_audit_logs', ['order_id'])

    # Add new columns to orders table
    op.add_column('orders', sa.Column('created_by_agent_id', sa.UUID(), nullable=True))
    op.add_column('orders', sa.Column('verified_by_agent_id', sa.UUID(), nullable=True))
    op.add_column('orders', sa.Column('creation_ip_address', sa.String(length=45), nullable=True))
    op.add_column('orders', sa.Column('flagged_for_review', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('orders', sa.Column('flag_reason', sa.String(length=500), nullable=True))

    # Add created_by_type column using raw SQL
    op.execute("ALTER TABLE orders ADD COLUMN created_by_type ordercreatedbytype")

    # Set default value for existing orders based on source
    op.execute("""
        UPDATE orders
        SET created_by_type = CASE
            WHEN source = 'website' THEN 'website'::ordercreatedbytype
            WHEN source = 'dashboard' THEN 'agent'::ordercreatedbytype
            ELSE 'system'::ordercreatedbytype
        END
    """)

    # Make created_by_type NOT NULL
    op.execute("ALTER TABLE orders ALTER COLUMN created_by_type SET NOT NULL")

    # Create indexes and foreign keys
    op.create_index('ix_orders_created_by_agent_id', 'orders', ['created_by_agent_id'])
    op.create_foreign_key('fk_orders_created_by_agent_id', 'orders', 'agents', ['created_by_agent_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_orders_verified_by_agent_id', 'orders', 'agents', ['verified_by_agent_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    # Drop foreign keys
    op.drop_constraint('fk_orders_verified_by_agent_id', 'orders', type_='foreignkey')
    op.drop_constraint('fk_orders_created_by_agent_id', 'orders', type_='foreignkey')

    # Drop index
    op.drop_index('ix_orders_created_by_agent_id', table_name='orders')

    # Drop columns from orders
    op.drop_column('orders', 'flag_reason')
    op.drop_column('orders', 'flagged_for_review')
    op.drop_column('orders', 'created_by_type')
    op.drop_column('orders', 'creation_ip_address')
    op.drop_column('orders', 'verified_by_agent_id')
    op.drop_column('orders', 'created_by_agent_id')

    # Drop order_audit_logs table and indexes
    op.drop_index('ix_order_audit_logs_order_id', table_name='order_audit_logs')
    op.drop_index('ix_order_audit_logs_created_at', table_name='order_audit_logs')
    op.drop_index('ix_order_audit_logs_agent_id', table_name='order_audit_logs')
    op.drop_index('ix_order_audit_logs_action', table_name='order_audit_logs')
    op.drop_table('order_audit_logs')

    # Drop enum types
    op.execute('DROP TYPE IF EXISTS orderauditaction')
    op.execute('DROP TYPE IF EXISTS ordercreatedbytype')
