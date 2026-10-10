"""Receipt capture and original-message provenance; no payment credits."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = 'payment_proof_capture_001'
down_revision = 'whatsapp_webhook_inbox_001'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('order_attachments', sa.Column('source_message_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column('order_attachments', sa.Column('payment_proof_reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('order_attachments', sa.Column('receipt_metadata', postgresql.JSONB(), nullable=True))
    op.create_foreign_key('fk_order_attachment_source_message', 'order_attachments', 'messages', ['source_message_id'], ['id'], ondelete='SET NULL')
    op.create_unique_constraint('uq_order_attachment_source_message', 'order_attachments', ['order_id', 'source_message_id'])
    op.create_table('order_payment_proof_captures',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('customer_pilot_sessions.id'), nullable=False),
        sa.Column('conversation_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('message_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('messages.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('order_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('orders.id', ondelete='SET NULL'), nullable=True),
        sa.Column('status', sa.String(24), nullable=False), sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('next_attempt_at', sa.DateTime(timezone=True)), sa.Column('lease_token', sa.String(64)),
        sa.Column('leased_until', sa.DateTime(timezone=True)), sa.Column('image_sha256', sa.String(64)),
        sa.Column('reading', postgresql.JSONB()), sa.Column('error', sa.String(80)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_order_payment_proof_captures_status', 'order_payment_proof_captures', ['status'])
    op.create_index('ix_order_payment_proof_captures_session_id', 'order_payment_proof_captures', ['session_id'])
    op.add_column('customer_pilot_inference_attempts', sa.Column('proof_capture_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key('fk_inference_proof_capture', 'customer_pilot_inference_attempts', 'order_payment_proof_captures', ['proof_capture_id'], ['id'], ondelete='SET NULL')

def downgrade():
    op.drop_constraint('fk_inference_proof_capture', 'customer_pilot_inference_attempts', type_='foreignkey')
    op.drop_column('customer_pilot_inference_attempts', 'proof_capture_id')
    op.drop_table('order_payment_proof_captures')
    op.drop_constraint('uq_order_attachment_source_message', 'order_attachments', type_='unique')
    op.drop_constraint('fk_order_attachment_source_message', 'order_attachments', type_='foreignkey')
    for name in ('receipt_metadata','payment_proof_reviewed_at','source_message_id'):op.drop_column('order_attachments',name)
