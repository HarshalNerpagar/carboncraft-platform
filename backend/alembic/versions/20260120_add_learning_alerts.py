"""Add learning_alerts table for learning system alerting

Revision ID: add_learning_alerts
Revises: 20260120_161615
Create Date: 2026-01-20

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import UUID, JSONB


# revision identifiers, used by Alembic.
revision = 'add_learning_alerts'
down_revision = 'add_prod_conv_analysis_20260120'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create learning_alerts table"""

    # Enum types already created manually - skipping
    # CREATE TYPE alerttype AS ENUM (...)
    # CREATE TYPE alertseverity AS ENUM (...)
    # CREATE TYPE alertstatus AS ENUM (...)

    # Create learning_alerts table
    op.create_table(
        'learning_alerts',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('alert_type', postgresql.ENUM('conversion_drop', 'new_pattern', 'variant_convergence', 'cycle_failure', 'pattern_drift', 'anomaly', name='alerttype', create_type=False), nullable=False),
        sa.Column('severity', postgresql.ENUM('critical', 'warning', 'info', name='alertseverity', create_type=False), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('message', sa.Text, nullable=False),
        sa.Column('context', JSONB, nullable=True),

        # Related entities
        sa.Column('learning_cycle_id', UUID(as_uuid=True), nullable=True),
        sa.Column('prompt_version_id', UUID(as_uuid=True), nullable=True),
        sa.Column('pattern_id', UUID(as_uuid=True), nullable=True),

        # Alert delivery
        sa.Column('status', postgresql.ENUM('pending', 'sent', 'failed', 'acknowledged', 'resolved', name='alertstatus', create_type=False), nullable=False, server_default='pending'),
        sa.Column('channels_sent', JSONB, nullable=True),
        sa.Column('send_attempts', sa.Integer, default=0, server_default='0'),
        sa.Column('last_send_attempt', sa.DateTime(timezone=True), nullable=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),

        # Delivery details
        sa.Column('email_sent', sa.Boolean, default=False, server_default='false'),
        sa.Column('email_error', sa.Text, nullable=True),
        sa.Column('slack_sent', sa.Boolean, default=False, server_default='false'),
        sa.Column('slack_error', sa.Text, nullable=True),

        # Alert management
        sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('acknowledged_by', sa.String(100), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolution_notes', sa.Text, nullable=True),

        # Rate limiting
        sa.Column('rate_limit_key', sa.String(100), nullable=True),

        # Timestamps
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()),

        # Foreign keys
        sa.ForeignKeyConstraint(['learning_cycle_id'], ['learning_cycles.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['prompt_version_id'], ['prompt_versions.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['pattern_id'], ['extracted_patterns.id'], ondelete='SET NULL'),
    )

    # Create indexes for efficient querying
    op.create_index('ix_learning_alerts_alert_type', 'learning_alerts', ['alert_type'])
    op.create_index('ix_learning_alerts_severity', 'learning_alerts', ['severity'])
    op.create_index('ix_learning_alerts_status', 'learning_alerts', ['status'])
    op.create_index('ix_learning_alerts_created_at', 'learning_alerts', ['created_at'])
    op.create_index('ix_learning_alerts_learning_cycle_id', 'learning_alerts', ['learning_cycle_id'])
    op.create_index('ix_learning_alerts_rate_limit_key', 'learning_alerts', ['rate_limit_key'])

    # Composite index for rate limiting queries
    op.create_index(
        'ix_learning_alerts_rate_limit',
        'learning_alerts',
        ['alert_type', 'created_at', 'rate_limit_key']
    )


def downgrade() -> None:
    """Drop learning_alerts table"""

    # Drop indexes
    op.drop_index('ix_learning_alerts_rate_limit', 'learning_alerts')
    op.drop_index('ix_learning_alerts_rate_limit_key', 'learning_alerts')
    op.drop_index('ix_learning_alerts_learning_cycle_id', 'learning_alerts')
    op.drop_index('ix_learning_alerts_created_at', 'learning_alerts')
    op.drop_index('ix_learning_alerts_status', 'learning_alerts')
    op.drop_index('ix_learning_alerts_severity', 'learning_alerts')
    op.drop_index('ix_learning_alerts_alert_type', 'learning_alerts')

    # Drop table
    op.drop_table('learning_alerts')

    # Drop enums
    op.execute('DROP TYPE alertstatus')
    op.execute('DROP TYPE alertseverity')
    op.execute('DROP TYPE alerttype')
