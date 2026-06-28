"""add print_jobs table (office label printing)

Creates the `print_jobs` aggregate: each row is one request to print a shipment's
shipping label on the office printer, claimed and fulfilled by the outbound-only
office "print bridge". Additive only -> online-safe.

Revision ID: print_jobs_001
Revises: add_shipments_001
Create Date: 2026-06-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "print_jobs_001"
down_revision: Union[str, None] = "add_shipments_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PRINT_JOB_STATUS_VALUES = (
    "queued",
    "claimed",
    "printing",
    "printed",
    "failed",
    "cancelled",
)


def upgrade() -> None:
    bind = op.get_bind()
    print_job_status = postgresql.ENUM(*PRINT_JOB_STATUS_VALUES, name="printjobstatus")
    print_job_status.create(bind, checkfirst=True)

    op.create_table(
        "print_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("shipment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*PRINT_JOB_STATUS_VALUES, name="printjobstatus", create_type=False),
            nullable=False,
            server_default="queued",
        ),
        sa.Column("printer_name", sa.String(length=120), nullable=True),
        sa.Column("copies", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("printed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("requested_by_agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("bridge_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["shipment_id"], ["shipments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_agent_id"], ["agents.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_print_jobs_shipment_id", "print_jobs", ["shipment_id"])
    op.create_index("ix_print_jobs_status", "print_jobs", ["status"])
    op.create_index("ix_print_jobs_claimed_at", "print_jobs", ["claimed_at"])
    op.create_index("ix_print_jobs_requested_by_agent_id", "print_jobs", ["requested_by_agent_id"])
    # Composite to make the claim query (oldest queued first) cheap.
    op.create_index("ix_print_jobs_status_created", "print_jobs", ["status", "created_at"])


def downgrade() -> None:
    for ix in (
        "ix_print_jobs_status_created",
        "ix_print_jobs_requested_by_agent_id",
        "ix_print_jobs_claimed_at",
        "ix_print_jobs_status",
        "ix_print_jobs_shipment_id",
    ):
        op.drop_index(ix, table_name="print_jobs")
    op.drop_table("print_jobs")
    postgresql.ENUM(name="printjobstatus").drop(op.get_bind(), checkfirst=True)
