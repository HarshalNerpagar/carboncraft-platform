"""Add pgvector extension and learning infrastructure

Revision ID: 04d4024bd777
Revises: f19adeaad1aa
Create Date: 2026-01-19 18:14:05

Changes:
- Install pgvector extension
- Add vector(384) column to conversations for summary embeddings
- Add vector(384) column to messages for content embeddings
- Create IVFFlat indexes for fast cosine similarity search
- Add Thompson Sampling fields to prompt_versions
- Create rubric_scores table for LLM-as-a-Judge
- Create experiments table for A/B testing
- Create learning_insights table if not exists
- Create approval_requests table for human oversight gates
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision = '04d4024bd777'
down_revision = '20251218_learning'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ==========================================
    # 1. Install pgvector extension
    # ==========================================
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')

    # ==========================================
    # 2. Add vector columns to existing tables
    # ==========================================

    # Add summary_embedding to conversations
    # sentence-transformers/all-MiniLM-L6-v2 produces 384-dimensional embeddings
    op.execute("""
        ALTER TABLE conversations
        ADD COLUMN IF NOT EXISTS summary_embedding vector(384)
    """)

    # Add content_embedding to messages (for individual message embeddings)
    op.execute("""
        ALTER TABLE messages
        ADD COLUMN IF NOT EXISTS content_embedding vector(384)
    """)

    # ==========================================
    # 3. Create IVFFlat indexes for fast similarity search
    # ==========================================
    # These indexes enable fast cosine distance queries
    # IVFFlat with lists=100 provides good balance for datasets with ~4,000-10,000 vectors

    # Create index on conversations.summary_embedding
    # Using cosine distance operator (<=>)
    op.execute("""
        CREATE INDEX IF NOT EXISTS conversations_summary_embedding_ivfflat_idx
        ON conversations
        USING ivfflat (summary_embedding vector_cosine_ops)
        WITH (lists = 100)
    """)

    # Create index on messages.content_embedding
    op.execute("""
        CREATE INDEX IF NOT EXISTS messages_content_embedding_ivfflat_idx
        ON messages
        USING ivfflat (content_embedding vector_cosine_ops)
        WITH (lists = 100)
    """)

    # ==========================================
    # 4. Add Thompson Sampling fields to prompt_versions
    # ==========================================
    # Check if prompt_versions table exists
    connection = op.get_bind()
    inspector = sa.inspect(connection)

    if 'prompt_versions' in inspector.get_table_names():
        # Add Thompson Sampling fields if table exists
        op.execute("""
            ALTER TABLE prompt_versions
            ADD COLUMN IF NOT EXISTS successes INTEGER DEFAULT 0,
            ADD COLUMN IF NOT EXISTS failures INTEGER DEFAULT 0,
            ADD COLUMN IF NOT EXISTS traffic_weight NUMERIC(3,2) DEFAULT 0.10
        """)

    # ==========================================
    # 5. Create rubric_scores table (LLM-as-a-Judge)
    # ==========================================
    op.create_table(
        'rubric_scores',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=text('gen_random_uuid()')),
        sa.Column('message_id', UUID(as_uuid=True), sa.ForeignKey('messages.id', ondelete='CASCADE'), nullable=False),
        sa.Column('conversation_id', UUID(as_uuid=True), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False),

        # Individual dimension scores (0.00-1.00)
        sa.Column('objection_handling_score', sa.Numeric(3, 2), nullable=True),
        sa.Column('information_gain_score', sa.Numeric(3, 2), nullable=True),
        sa.Column('urgency_creation_score', sa.Numeric(3, 2), nullable=True),
        sa.Column('linguistic_match_score', sa.Numeric(3, 2), nullable=True),

        # Composite score (weighted average)
        sa.Column('composite_score', sa.Numeric(3, 2), nullable=True),

        # Credit assignment (updated after conversion/loss)
        sa.Column('credit_score', sa.Numeric(3, 2), nullable=True),

        # Metadata
        sa.Column('rubric_version', sa.String(20), nullable=True),
        sa.Column('scored_at', sa.DateTime(timezone=True), server_default=text('NOW()')),
    )
    op.create_index('idx_rubric_scores_message', 'rubric_scores', ['message_id'])
    op.create_index('idx_rubric_scores_conversation', 'rubric_scores', ['conversation_id'])
    op.create_index('idx_rubric_scores_composite', 'rubric_scores', ['composite_score'])

    # ==========================================
    # 6. Create experiments table (A/B testing)
    # ==========================================
    op.create_table(
        'experiments',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=text('gen_random_uuid()')),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('control_prompt_id', UUID(as_uuid=True), nullable=True),
        sa.Column('variant_prompt_id', UUID(as_uuid=True), nullable=True),
        sa.Column('hypothesis', sa.Text(), nullable=True),
        sa.Column('expected_impact', sa.Text(), nullable=True),
        sa.Column('success_criteria', sa.Text(), nullable=True),
        sa.Column('status', sa.String(50), nullable=False, server_default='running'),  # running, completed_success, completed_no_improvement
        sa.Column('results', JSONB, nullable=True),
        sa.Column('start_date', sa.DateTime(timezone=True), nullable=True),
        sa.Column('end_date', sa.DateTime(timezone=True), nullable=True),
        sa.Column('min_conversations', sa.Integer(), default=200),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=text('NOW()')),
    )
    op.create_index('idx_experiments_status', 'experiments', ['status'])

    # ==========================================
    # 7. Create learning_insights table (if not exists)
    # ==========================================
    # Check if learning_insights exists (may be created by 20251218_learning migration)
    if 'learning_insights' not in inspector.get_table_names():
        op.create_table(
            'learning_insights',
            sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=text('gen_random_uuid()')),
            sa.Column('insight_type', sa.String(50), nullable=False),  # winning_pattern, losing_pattern, objection_analysis, drift_detection
            sa.Column('category', sa.String(100), nullable=True),
            sa.Column('title', sa.String(255), nullable=False),
            sa.Column('description', sa.Text(), nullable=False),
            sa.Column('evidence', JSONB, nullable=True),  # Conversation IDs, quotes, metrics
            sa.Column('impact_score', sa.Numeric(3, 2), nullable=True),  # Confidence 0.00-1.00
            sa.Column('status', sa.String(50), default='pending_review'),  # pending_review, approved, rejected
            sa.Column('applied_to_training', sa.Boolean(), default=False),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=text('NOW()')),
        )
        op.create_index('idx_learning_insights_type', 'learning_insights', ['insight_type'])
        op.create_index('idx_learning_insights_impact', 'learning_insights', ['impact_score'])
        op.create_index('idx_learning_insights_status', 'learning_insights', ['status'])

    # ==========================================
    # 8. Create approval_requests table (human oversight gates)
    # ==========================================
    op.create_table(
        'approval_requests',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=text('gen_random_uuid()')),
        sa.Column('gate_type', sa.String(50), nullable=False),  # hypothesis_approval, promotion, code_edit
        sa.Column('context', JSONB, nullable=False),  # Data for approval decision
        sa.Column('status', sa.String(50), default='pending'),  # pending, approved, rejected
        sa.Column('approved_by', sa.String(100), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('deployed', sa.Boolean(), default=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=text('NOW()')),
    )
    op.create_index('idx_approval_requests_status', 'approval_requests', ['status'])
    op.create_index('idx_approval_requests_gate_type', 'approval_requests', ['gate_type'])


def downgrade() -> None:
    # Drop tables
    op.drop_table('approval_requests')

    # Only drop learning_insights if it was created by this migration
    # (not by 20251218_learning migration)
    connection = op.get_bind()
    result = connection.execute(text("""
        SELECT COUNT(*) FROM alembic_version WHERE version_num = '20251218_learning'
    """))
    if result.scalar() == 0:
        # 20251218_learning migration not applied, safe to drop
        op.drop_table('learning_insights')

    op.drop_table('experiments')
    op.drop_table('rubric_scores')

    # Remove Thompson Sampling fields from prompt_versions
    inspector = sa.inspect(connection)
    if 'prompt_versions' in inspector.get_table_names():
        op.execute("""
            ALTER TABLE prompt_versions
            DROP COLUMN IF EXISTS successes,
            DROP COLUMN IF EXISTS failures,
            DROP COLUMN IF EXISTS traffic_weight
        """)

    # Drop indexes
    op.execute('DROP INDEX IF EXISTS conversations_summary_embedding_ivfflat_idx')
    op.execute('DROP INDEX IF EXISTS messages_content_embedding_ivfflat_idx')

    # Drop vector columns
    op.execute('ALTER TABLE conversations DROP COLUMN IF EXISTS summary_embedding')
    op.execute('ALTER TABLE messages DROP COLUMN IF EXISTS content_embedding')

    # Drop pgvector extension
    op.execute('DROP EXTENSION IF EXISTS vector')
