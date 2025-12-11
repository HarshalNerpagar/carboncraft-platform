"""Add tags table for conversation categorization

Revision ID: add_tags_table_001
Revises: unique_wa_msg_id_001
Create Date: 2025-12-11

Creates the tags table to store conversation tags dynamically instead of
hardcoding them. Includes seed data for the existing 13 tags.
"""
from uuid import uuid4
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_tags_table_001'
down_revision = 'unique_wa_msg_id_001'
branch_labels = None
depends_on = None

# Seed data for existing tags
SEED_TAGS = [
    {"name": "converted", "label": "Converted", "emoji": "✅", "color": "green"},
    {"name": "lost", "label": "Lost", "emoji": "❌", "color": "red"},
    {"name": "hot_lead", "label": "Hot Lead", "emoji": "🔥", "color": "orange"},
    {"name": "cold_lead", "label": "Cold Lead", "emoji": "❄️", "color": "blue"},
    {"name": "follow_up", "label": "Follow Up", "emoji": "📞", "color": "purple"},
    {"name": "objection_price", "label": "Price Objection", "emoji": "💰", "color": "yellow"},
    {"name": "objection_trust", "label": "Trust Objection", "emoji": "🤔", "color": "gray"},
    {"name": "objection_nfc", "label": "NFC Objection", "emoji": "📱", "color": "cyan"},
    {"name": "needs_escalation", "label": "Needs Escalation", "emoji": "🚨", "color": "red"},
    {"name": "bulk_order", "label": "Bulk Order", "emoji": "📦", "color": "indigo"},
    {"name": "custom_design", "label": "Custom Design", "emoji": "🎨", "color": "pink"},
    {"name": "returning_customer", "label": "Returning", "emoji": "🔄", "color": "teal"},
    {"name": "vip", "label": "VIP", "emoji": "⭐", "color": "gold"},
]


def upgrade() -> None:
    # Create tags table
    op.create_table(
        'tags',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(50), nullable=False),
        sa.Column('label', sa.String(100), nullable=False),
        sa.Column('emoji', sa.String(10), nullable=True),
        sa.Column('color', sa.String(20), nullable=False, server_default='gray'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('created_by_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['created_by_id'], ['agents.id'], ondelete='SET NULL'),
        sa.UniqueConstraint('name', name='uq_tags_name'),
    )

    # Create index on name for faster lookups
    op.create_index('ix_tags_name', 'tags', ['name'])
    op.create_index('ix_tags_is_active', 'tags', ['is_active'])

    # Seed the existing tags
    tags_table = sa.table(
        'tags',
        sa.column('id', postgresql.UUID(as_uuid=True)),
        sa.column('name', sa.String),
        sa.column('label', sa.String),
        sa.column('emoji', sa.String),
        sa.column('color', sa.String),
        sa.column('is_active', sa.Boolean),
    )

    # Insert seed data
    op.bulk_insert(
        tags_table,
        [
            {
                'id': str(uuid4()),
                'name': tag['name'],
                'label': tag['label'],
                'emoji': tag['emoji'],
                'color': tag['color'],
                'is_active': True,
            }
            for tag in SEED_TAGS
        ]
    )


def downgrade() -> None:
    op.drop_index('ix_tags_is_active', table_name='tags')
    op.drop_index('ix_tags_name', table_name='tags')
    op.drop_table('tags')
