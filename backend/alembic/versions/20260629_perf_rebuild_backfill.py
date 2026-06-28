"""team-performance rebuild: best-effort historical backfill

Message authorship was never recorded, so historical per-agent chat KPIs can
only be approximated:
  * messages.agent_id  <- the conversation's single assigned agent, for agent
                          messages in conversations that have an owner. Lossy by
                          nature (automation in those threads gets attributed
                          too, and reply-only convos stay NULL) -> chat-quality
                          history is "approximate"; revenue history is exact
                          (order-based) and needs no backfill.
  * conversations.first_agent_response_at <- earliest agent message per convo.

Idempotent: only fills rows that are still NULL.

Revision ID: perf_rebuild_002
Revises: perf_rebuild_001
Create Date: 2026-06-29
"""
from typing import Sequence, Union

from alembic import op

revision: str = "perf_rebuild_002"
down_revision: Union[str, None] = "perf_rebuild_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Attribute historical agent messages to the conversation's assigned agent.
    op.execute(
        """
        UPDATE messages m
        SET agent_id = c.assigned_to_id
        FROM conversations c
        WHERE m.conversation_id = c.id
          AND m.sender_type = 'agent'
          AND m.agent_id IS NULL
          AND c.assigned_to_id IS NOT NULL
        """
    )

    # Seed first_agent_response_at from the earliest agent message per conversation.
    op.execute(
        """
        UPDATE conversations c
        SET first_agent_response_at = sub.first_at
        FROM (
            SELECT conversation_id, MIN(created_at) AS first_at
            FROM messages
            WHERE sender_type = 'agent'
            GROUP BY conversation_id
        ) sub
        WHERE c.id = sub.conversation_id
          AND c.first_agent_response_at IS NULL
        """
    )

    # Seed the team-default targets (agent_id NULL) for this sales-support team,
    # if none exists. ~5-min first-response, 3 conversions/day. resolution/CSAT
    # targets are 0 (those KPIs are deferred in v1).
    op.execute(
        """
        INSERT INTO agent_targets (
            id, agent_id,
            daily_conversations_target, daily_messages_target, daily_resolutions_target,
            target_first_response_seconds, target_avg_response_seconds,
            target_resolution_rate, target_satisfaction,
            daily_conversions_target, effective_from
        )
        SELECT gen_random_uuid(), NULL,
               15, 120, 0,
               300, 600,
               0, 0,
               2, CURRENT_DATE
        WHERE NOT EXISTS (SELECT 1 FROM agent_targets WHERE agent_id IS NULL)
        """
    )


def downgrade() -> None:
    # Backfill is best-effort historical data; nothing to reverse safely.
    pass
