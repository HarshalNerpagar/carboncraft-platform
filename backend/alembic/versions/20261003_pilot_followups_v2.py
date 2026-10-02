"""Versioned follow-up episodes and recipient-level reservations."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = 'pilot_followups_v2_001'
down_revision = 'journey_checkout_001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('customer_pilot_sessions', sa.Column('outreach_state', JSONB()))
    columns = [sa.Column('policy_version', sa.String(24)), sa.Column('purpose', sa.String(40)),
        sa.Column('episode_id', UUID(as_uuid=True)), sa.Column('step', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('recipient_key', sa.String(64)), sa.Column('source_revision', sa.Integer()),
        sa.Column('terminal_reason', sa.String(80)), sa.Column('authorization', JSONB())]
    columns += [sa.Column(name, sa.DateTime(timezone=True)) for name in (
        'expires_at', 'reserved_at', 'attempted_at', 'accepted_at', 'delivered_at', 'read_at')]
    for column in columns:
        op.add_column('customer_pilot_followups', column)
    op.create_unique_constraint('uq_pilot_followup_episode_step', 'customer_pilot_followups', ['episode_id', 'step'])
    op.create_index('ix_pilot_followup_due', 'customer_pilot_followups', ['status', 'due_at'])
    op.create_index('ix_pilot_followup_budget', 'customer_pilot_followups', ['recipient_key', 'reserved_at'])
    op.create_index('uq_pilot_followup_active_v2', 'customer_pilot_followups', ['session_id'], unique=True,
        postgresql_where=sa.text("policy_version = 'v2' AND status IN ('scheduled', 'queued')"))


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM customer_pilot_followups WHERE policy_version='v2'")).scalar():
        raise RuntimeError('Follow-up audit history exists; disable the feature instead of deleting it.')
    for name in ('uq_pilot_followup_active_v2', 'ix_pilot_followup_budget', 'ix_pilot_followup_due'):
        op.drop_index(name, table_name='customer_pilot_followups')
    op.drop_constraint('uq_pilot_followup_episode_step', 'customer_pilot_followups', type_='unique')
    for name in ('policy_version', 'purpose', 'episode_id', 'step', 'recipient_key', 'source_revision',
        'terminal_reason', 'authorization', 'expires_at', 'reserved_at', 'attempted_at', 'accepted_at', 'delivered_at', 'read_at'):
        op.drop_column('customer_pilot_followups', name)
    op.drop_column('customer_pilot_sessions', 'outreach_state')
