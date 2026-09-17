"""Store explicit international phone identities; repair from inbound evidence.

Writers must be stopped for the code/data cutover. All data repairs and the
constraint run in one transaction. This migration never sends messages or merges
customers. See docs/phone-identity-migration.md for the audit and rollback process.
"""
from alembic import op
import sqlalchemy as sa
from app.utils.phone_migration import EVIDENCE_QUERY, plan_customer_phones

revision = "canonical_customer_phones_001"
down_revision = "order_acquisition_001"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    conn.execute(sa.text("SET LOCAL lock_timeout = '15s'"))
    conn.execute(sa.text("LOCK TABLE customers IN ACCESS EXCLUSIVE MODE"))
    rows = conn.execute(sa.text(EVIDENCE_QUERY)).mappings().all()
    changes = plan_customer_phones(rows)  # fail before modifying any identity
    op.alter_column("customers", "phone", existing_type=sa.String(15), type_=sa.String(16))
    if changes:
        conn.execute(sa.text("UPDATE customers SET phone=:new WHERE id=CAST(:id AS uuid) AND phone=:old"), changes)
    op.create_check_constraint(
        "ck_customers_phone_international", "customers",
        r"phone IS NULL OR phone ~ '^\+[1-9][0-9]{6,14}$'",
    )

    # This was our own lossy label for Meta 131026, not a provider diagnosis.
    # Correct the explanation without changing any actual delivery timestamp.
    conn.execute(sa.text("""UPDATE messages
        SET failure_reason = 'Not delivered — WhatsApp could not deliver (131026)'
        WHERE failure_reason = 'Not delivered — number may not be on WhatsApp'"""))


def downgrade():
    raise RuntimeError("Phone identities must not revert to ambiguous storage. Restore the audited phone backup and previous application together; see docs/phone-identity-migration.md.")
