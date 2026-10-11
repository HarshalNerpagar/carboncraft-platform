"""Index the durable supervisor-verification follow-up work in payment metadata."""
from alembic import op
import sqlalchemy as sa
revision='post_payment_followup_001'
down_revision='payment_proof_capture_001'
branch_labels=None
depends_on=None

def upgrade():
    op.create_index('ix_payments_post_payment_due','payments',['verified_at','id'],
        postgresql_where=sa.text("(gateway_response->'post_payment_followup'->>'status') IN ('queued','blocked','sending')"))

def downgrade():
    op.drop_index('ix_payments_post_payment_due',table_name='payments')
