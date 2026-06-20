"""Add cached profile picture URL to customers

Additive + reversible. Stores a stable URL (served from /uploads) for a customer's
Instagram profile photo; null means the dashboard renders an initials avatar.
"""

import sqlalchemy as sa
from alembic import op

revision = "customer_profile_picture_001"
down_revision = "greeting_fields_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "customers",
        sa.Column("profile_picture_url", sa.String(length=500), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("customers", "profile_picture_url")
