"""Add card_member_since to orders

Member-since 2-digit year engraved on the card face (non-sensitive, plaintext).

Revision ID: card_member_since_001
Revises: card_engraving_001
"""
import sqlalchemy as sa
from alembic import op

revision = "card_member_since_001"
down_revision = "card_engraving_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("card_member_since", sa.String(length=8), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "card_member_since")
