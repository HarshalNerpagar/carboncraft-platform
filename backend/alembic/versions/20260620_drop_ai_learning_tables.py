"""Drop AI learning / teacher-student tables (manual-only inbox)

The WhatsApp tool was converted to a manual-agent inbox and all AI automation
(Teacher-Student learning, Thompson sampling, prompt variants, LLM-as-judge,
extended-thinking/reasoning traces, conversation analysis) was removed from the
codebase. This drops the now-orphaned tables that backed those deleted models.

Scope: only the tables whose ORM models were removed in this change. Older
model-less AI tables (ab_test_results, agent_mistakes, experiments,
detected_objections, learning_insights, live_conversation_analysis,
response_variants, daily_analysis_reports, winning_patterns_summary) are NOT
touched here — they predate this work and should be reviewed separately.

Irreversible: the corresponding models no longer exist, so downgrade is a no-op.
Restore from a database backup if this data is ever needed.

Revision ID: drop_ai_learning_001
Revises: payment_security_001
Create Date: 2026-06-20
"""

from alembic import op


# revision identifiers
revision = "drop_ai_learning_001"
down_revision = "payment_security_001"
branch_labels = None
depends_on = None


# Tables backing the AI learning models removed from the codebase.
_TABLES = [
    "rubric_scores",
    "reasoning_traces",
    "hard_negatives",
    "conversation_scratchpads",
    "conversation_values",
    "analysis_retry_queue",
    "learning_alerts",
    "prompt_variants",
    "prompt_versions",
    "extracted_patterns",
    "conversation_analyses",
    "production_conversation_analysis",
    "daily_metrics",
    "training_sessions",
    "learning_cycles",
    "training_conversations",
]


def upgrade() -> None:
    # CASCADE removes dependent FK constraints from any other tables; IF EXISTS
    # keeps this safe to run even if a table was already dropped.
    for table in _TABLES:
        op.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE')


def downgrade() -> None:
    # Irreversible: the ORM models for these tables were deleted in the same
    # change set. Restore from a database backup to recover this data.
    pass
