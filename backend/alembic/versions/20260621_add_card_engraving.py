"""Add card-engraving fields to orders

Stores the details a customer submits via the self-serve card-details page.
Sensitive fields hold Fernet ciphertext (app/core/crypto.py); note + timestamp
are plaintext. All nullable/additive.

Revision ID: card_engraving_001
Revises: customer_notes_001
"""
import sqlalchemy as sa
from alembic import op

revision = "card_engraving_001"
down_revision = "customer_notes_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("card_number_enc", sa.String(length=512), nullable=True))
    op.add_column("orders", sa.Column("card_expiry_enc", sa.String(length=256), nullable=True))
    op.add_column("orders", sa.Column("card_cvv_enc", sa.String(length=256), nullable=True))
    op.add_column("orders", sa.Column("card_front_code_enc", sa.String(length=256), nullable=True))
    op.add_column("orders", sa.Column("card_engraving_note", sa.Text(), nullable=True))
    op.add_column(
        "orders",
        sa.Column("card_details_submitted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("orders", "card_details_submitted_at")
    op.drop_column("orders", "card_engraving_note")
    op.drop_column("orders", "card_front_code_enc")
    op.drop_column("orders", "card_cvv_enc")
    op.drop_column("orders", "card_expiry_enc")
    op.drop_column("orders", "card_number_enc")
