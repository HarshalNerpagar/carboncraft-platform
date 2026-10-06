"""Keep one unfinished trial form while preserving earlier scheduled collections."""
from alembic import op
import sqlalchemy as sa

revision = 'shiprocket_trial_intake_001'
down_revision = 'shiprocket_forward_pickup_001'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_index('uq_shiprocket_pickup_active_trial', table_name='shiprocket_pickup_intents')
    op.create_index('uq_shiprocket_pickup_active_trial', 'shiprocket_pickup_intents', ['purpose'], unique=True,
        postgresql_where=sa.text("purpose = 'founder_trial' AND state NOT IN ('cancelled','completed','pickup_scheduled','collected','in_transit')"))


def downgrade():
    count = op.get_bind().execute(sa.text("SELECT count(*) FROM shiprocket_pickup_intents WHERE purpose='founder_trial' AND state NOT IN ('cancelled','completed')")).scalar()
    if count > 1:
        raise RuntimeError('Preserve existing collection history and unfinished trial forms')
    op.drop_index('uq_shiprocket_pickup_active_trial', table_name='shiprocket_pickup_intents')
    op.create_index('uq_shiprocket_pickup_active_trial', 'shiprocket_pickup_intents', ['purpose'], unique=True,
        postgresql_where=sa.text("purpose = 'founder_trial' AND state NOT IN ('cancelled','completed')"))
