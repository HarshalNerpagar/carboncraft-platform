"""Add is_payment_proof flag to order_attachments

Marks an attachment as a customer's payment screenshot (UPI/QR advance) so the
dashboard can surface it for supervisor verification, distinct from card photos.

Revision ID: payment_proof_001
Revises: card_member_since_001
"""
import sqlalchemy as sa
from alembic import op

revision = "payment_proof_001"
down_revision = "card_member_since_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Keep the server_default=false permanently so any code path that inserts an
    # attachment without setting the flag (and the rebuild window) stays safe.
    op.add_column(
        "order_attachments",
        sa.Column(
            "is_payment_proof",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("order_attachments", "is_payment_proof")
