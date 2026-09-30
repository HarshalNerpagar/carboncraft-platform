"""Private staff guidance, drafts and audited approval receipts."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = 'pilot_collaboration_001'
down_revision = 'order_pickup_001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('customer_pilot_staff_entries',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('customer_pilot_sessions.id'), nullable=False),
        sa.Column('actor_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('agents.id'), nullable=False),
        sa.Column('request_key', sa.String(64), nullable=False),
        sa.Column('kind', sa.String(24), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('status', sa.String(24), nullable=False),
        sa.Column('context_digest', sa.String(64)),
        sa.Column('result', postgresql.JSONB()),
        sa.Column('lease_token', sa.String(64)),
        sa.Column('leased_until', sa.DateTime(timezone=True)),
        sa.Column('sent_message_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('messages.id')),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('session_id', 'request_key', name='uq_pilot_staff_request'))
    op.create_index('ix_customer_pilot_staff_entries_session_id', 'customer_pilot_staff_entries', ['session_id'])
    op.create_index('ix_customer_pilot_staff_entries_status', 'customer_pilot_staff_entries', ['status'])
    op.add_column('customer_pilot_inference_attempts', sa.Column('staff_job_id', postgresql.UUID(as_uuid=True),
        sa.ForeignKey('customer_pilot_staff_entries.id', name='fk_pilot_attempt_staff')))


def downgrade():
    op.drop_column('customer_pilot_inference_attempts', 'staff_job_id')
    op.drop_table('customer_pilot_staff_entries')
