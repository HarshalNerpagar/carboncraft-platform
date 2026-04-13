"""Add payment security constraints — prevent payment fraud

- Add unique partial index on payments.razorpay_payment_id (prevents duplicate recording)
- Add verified_amount column to payments table (audit trail)
- Add CHECK constraints on payment amounts

Revision ID: payment_security_001
Revises: (auto-detected)
Create Date: 2026-04-13
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers
revision = "payment_security_001"
down_revision = "add_shiprocket_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Add verified_amount column to payments table
    # This stores the amount confirmed by Razorpay API, separate from the
    # expected amount. If they differ, it's immediately visible for audit.
    op.add_column(
        "payments",
        sa.Column(
            "verified_amount",
            sa.Numeric(10, 2),
            nullable=True,
            comment="Amount verified from Razorpay API (for audit trail)",
        ),
    )

    # 2. Create unique partial index on razorpay_payment_id
    # This prevents the same Razorpay payment from being recorded twice.
    # NULL values are excluded (bank transfers, COD don't have razorpay_payment_id).
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS ix_payments_razorpay_pid_unique
        ON payments (razorpay_payment_id)
        WHERE razorpay_payment_id IS NOT NULL
        AND payment_type != 'refund'
    """)

    # 3. Add CHECK constraint: payment amount must be positive (except refunds)
    # Refunds have negative amounts, so we exclude them.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'ck_payment_amount_positive'
            ) THEN
                ALTER TABLE payments
                ADD CONSTRAINT ck_payment_amount_positive
                CHECK (amount > 0 OR payment_type = 'refund');
            END IF;
        END $$;
    """)

    # 4. Add CHECK constraint: advance_paid cannot exceed order amount
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'ck_advance_not_exceeds_total'
            ) THEN
                ALTER TABLE orders
                ADD CONSTRAINT ck_advance_not_exceeds_total
                CHECK (advance_paid <= amount * 1.05);
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE orders DROP CONSTRAINT IF EXISTS ck_advance_not_exceeds_total")
    op.execute("ALTER TABLE payments DROP CONSTRAINT IF EXISTS ck_payment_amount_positive")
    op.execute("DROP INDEX IF EXISTS ix_payments_razorpay_pid_unique")
    op.drop_column("payments", "verified_amount")
