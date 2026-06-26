"""Add awaiting_payment_verification flag to orders

Marks an agent-recorded QR/UPI order whose advance a supervisor must verify (from
the customer's payment screenshot). Explicit flag avoids colliding with the existing
"WhatsApp advance payment" pending rows, which share the same Payment shape.

Revision ID: qr_verification_001
Revises: payment_proof_001
"""
import sqlalchemy as sa
from alembic import op

revision = "qr_verification_001"
down_revision = "payment_proof_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column(
            "awaiting_payment_verification",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("orders", "awaiting_payment_verification")
