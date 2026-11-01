"""Owed items: an owner, a clock, a notification and a close record on pilot tasks.

Additive only: six nullable columns, no default, no index, no rewrite. Safe to apply by hand:
  ALTER TABLE customer_pilot_tasks ADD COLUMN owner VARCHAR(24), ADD COLUMN due_at TIMESTAMPTZ,
    ADD COLUMN notified_at TIMESTAMPTZ, ADD COLUMN escalated_at TIMESTAMPTZ,
    ADD COLUMN closed_at TIMESTAMPTZ, ADD COLUMN closed_by VARCHAR(24);
Existing rows stay NULL on purpose: only items raised after this change are alerted.

Revision ID: owed_items_001
Revises: pilot_lessons_001
"""
from alembic import op
import sqlalchemy as sa

revision = 'owed_items_001'
down_revision = 'pilot_lessons_001'
branch_labels = None
depends_on = None

COLUMNS = (('owner', sa.String(24)), ('due_at', sa.DateTime(timezone=True)),
    ('notified_at', sa.DateTime(timezone=True)), ('escalated_at', sa.DateTime(timezone=True)),
    ('closed_at', sa.DateTime(timezone=True)), ('closed_by', sa.String(24)))


def upgrade():
    for name, kind in COLUMNS:
        op.add_column('customer_pilot_tasks', sa.Column(name, kind, nullable=True))


def downgrade():
    for name, _ in reversed(COLUMNS):
        op.drop_column('customer_pilot_tasks', name)
