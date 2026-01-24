"""Add conversation_values table for temporal credit assignment

Revision ID: add_conv_value_20260120
Revises: add_prod_conv_analysis_20260120
Create Date: 2026-01-20

Adds conversation_values table to implement temporal credit assignment using
exponential decay for conversion attribution.

Implements multi-touch attribution: credit(t) = conversion_value * e^(-λt)
Where:
- λ (lambda) = decay constant (default 0.1, half-life ~7 days)
- t = time difference between message and conversion (in days)
- conversion_value = monetary value of the conversion (order amount)

This allows tracking:
1. Revenue attribution to specific messages in conversations
2. Multi-touch attribution across conversation lifecycle
3. AI vs Agent contribution to conversions
4. Effectiveness of different conversation stages
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision = 'add_conv_value_20260120'
down_revision = 'add_prod_conv_analysis_20260120'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create ValueEventType enum
    op.execute("""
        CREATE TYPE valueeventtype AS ENUM (
            'order_created',
            'payment_received',
            'order_delivered',
            'customer_retained'
        )
    """)

    # Create conversation_values table
    op.create_table(
        'conversation_values',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),

        # Foreign Keys
        sa.Column('conversation_id', UUID(as_uuid=True), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('message_id', UUID(as_uuid=True), sa.ForeignKey('messages.id', ondelete='CASCADE'), nullable=True),
        sa.Column('order_id', UUID(as_uuid=True), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False),

        # Value Attribution
        sa.Column('event_type', postgresql.ENUM('order_created', 'payment_received', 'order_delivered', 'customer_retained',
                                       name='valueeventtype', create_type=False), nullable=False),
        sa.Column('conversion_value', sa.Numeric(10, 2), nullable=False, comment='Total conversion value (order amount, payment, etc.)'),
        sa.Column('attributed_credit', sa.Numeric(10, 4), nullable=False, comment='Credit assigned to this message using exponential decay'),

        # Decay Calculation Parameters
        sa.Column('time_delta_days', sa.Numeric(10, 4), nullable=False, comment='Time difference between message and conversion (in days)'),
        sa.Column('decay_lambda', sa.Numeric(5, 4), nullable=False, server_default='0.1', comment='Decay constant (λ) used in calculation'),
        sa.Column('decay_factor', sa.Numeric(10, 8), nullable=False, comment='e^(-λt) - the decay multiplier applied'),

        # Multi-touch Attribution
        sa.Column('total_touches', sa.Integer(), nullable=False, comment='Total number of messages in conversation before conversion'),
        sa.Column('touch_index', sa.Integer(), nullable=True, comment='Index of this message (1 = first, N = last before conversion)'),

        # Metadata
        sa.Column('message_sender_type', sa.String(20), nullable=True, comment='Sender type: customer, ai, agent'),
        sa.Column('conversion_timestamp', sa.DateTime(timezone=True), nullable=False, comment='When the conversion event occurred'),

        # Timestamps
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()'), nullable=False),
    )

    # Create indexes for common query patterns
    op.create_index(
        'idx_conversation_values_conversation_id',
        'conversation_values',
        ['conversation_id']
    )
    op.create_index(
        'idx_conversation_values_message_id',
        'conversation_values',
        ['message_id']
    )
    op.create_index(
        'idx_conversation_values_order_id',
        'conversation_values',
        ['order_id']
    )
    op.create_index(
        'idx_conversation_values_event_type',
        'conversation_values',
        ['event_type']
    )
    op.create_index(
        'idx_conversation_values_created_at',
        'conversation_values',
        ['created_at']
    )
    # Composite index for aggregation queries
    op.create_index(
        'idx_conversation_values_conv_event',
        'conversation_values',
        ['conversation_id', 'event_type']
    )


def downgrade() -> None:
    # Drop indexes first
    op.drop_index('idx_conversation_values_conv_event', table_name='conversation_values')
    op.drop_index('idx_conversation_values_created_at', table_name='conversation_values')
    op.drop_index('idx_conversation_values_event_type', table_name='conversation_values')
    op.drop_index('idx_conversation_values_order_id', table_name='conversation_values')
    op.drop_index('idx_conversation_values_message_id', table_name='conversation_values')
    op.drop_index('idx_conversation_values_conversation_id', table_name='conversation_values')

    # Drop table
    op.drop_table('conversation_values')

    # Drop enum type
    op.execute('DROP TYPE valueeventtype')
