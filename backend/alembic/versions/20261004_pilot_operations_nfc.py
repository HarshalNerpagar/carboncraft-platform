"""Persist TapNpay orders using the card type already exposed by the application."""
from alembic import op

revision = 'pilot_operations_nfc_001'
down_revision = 'pilot_handback_001'
branch_labels = None
depends_on = None


def upgrade():
    # Commit this migration before inserting an order with the new enum value.
    op.execute("ALTER TYPE cardtype ADD VALUE IF NOT EXISTS 'nfc'")


def downgrade():
    # Additive and compatible with the previous application (which knows NFC).
    # Removing a used enum value would require rewriting customer orders.
    pass
