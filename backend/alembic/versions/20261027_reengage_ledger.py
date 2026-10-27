"""Budgeted re-engagement ledger for quiet leads (template sends)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision='reengage_ledger_001'
down_revision='post_payment_followup_001'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('customer_pilot_reengagements',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('customer_pilot_sessions.id'), nullable=False),
        sa.Column('conversation_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('conversations.id'), nullable=False),
        sa.Column('customer_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tier', sa.SmallInteger(), nullable=False),
        sa.Column('template', sa.String(60), nullable=False),
        sa.Column('category', sa.String(16), nullable=False),
        sa.Column('est_cost_paise', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('wamid', sa.String(128), nullable=True, unique=True),
        sa.Column('message_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('messages.id'), nullable=True),
        sa.Column('error', sa.String(200), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_customer_pilot_reengagements_session_id', 'customer_pilot_reengagements', ['session_id'])
    op.create_index('ix_pilot_reengage_customer', 'customer_pilot_reengagements', ['customer_id', 'created_at'])
    op.create_index('ix_pilot_reengage_month', 'customer_pilot_reengagements', ['created_at', 'status'])

def downgrade():
    op.drop_table('customer_pilot_reengagements')
