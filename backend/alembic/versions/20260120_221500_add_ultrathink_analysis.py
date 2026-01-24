"""add ultrathink analysis field

Revision ID: ultrathink_001
Revises:
Create Date: 2026-01-20 22:15:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'ultrathink_001'
down_revision = 'add_prod_conv_analysis_20260120'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add ultrathink_analysis JSONB field to conversation_analyses table
    op.add_column('conversation_analyses',
        sa.Column('ultrathink_analysis', postgresql.JSONB(), nullable=True)
    )

    # Add ultrathink_enabled flag to learning_cycles table
    op.add_column('learning_cycles',
        sa.Column('ultrathink_enabled', sa.Boolean(), server_default='true', nullable=False)
    )


def downgrade() -> None:
    op.drop_column('conversation_analyses', 'ultrathink_analysis')
    op.drop_column('learning_cycles', 'ultrathink_enabled')
