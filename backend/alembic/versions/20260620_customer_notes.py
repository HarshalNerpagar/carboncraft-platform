"""Add notes (internal agent free-text) to customers

Additive + nullable + reversible. Dashboard-only agent notes about a customer.
Chains off the currently-applied head (ig_history_complete_001); apply with
`alembic upgrade customer_notes_001` to stay surgical (the repo has other,
un-applied orphan heads).
"""

import sqlalchemy as sa
from alembic import op

revision = "customer_notes_001"
down_revision = "ig_history_complete_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("notes", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("customers", "notes")
