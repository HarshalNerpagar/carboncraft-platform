"""
CarbonCraft AI System - Comment Sentinel: moderation service

The shared heart used by BOTH the real-time `comments` webhook and the periodic
sweeper. Given a comment, it:

  1. dedups on ig_comment_id (idempotent — at-least-once webhook + overlapping
     sweeps are safe);
  2. stores it in the `comments` table (audit trail; text retained even after
     deletion on Instagram);
  3. runs the deterministic fast-lane rules (comment_rules.classify_by_rules);
  4. acts: deletes / hides via the Instagram API and records the verdict.

Comments the rules cannot decide (None) are KEPT for now; the LLM stage (Phase 3)
will be slotted into that branch to adjudicate the nuanced cases (legal threats,
defamation) that the deterministic layer deliberately leaves alone.
"""

from datetime import datetime, timezone
from typing import Iterable, Optional

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.instagram_client import InstagramAPIError, instagram_client_for
from app.models.comment import Comment, CommentRiskCategory, CommentStatus
from app.services.comment_rules import classify_by_rules

logger = structlog.get_logger(__name__)

# Statuses we treat as "done" — a comment in one of these is not re-processed by
# overlapping sweeps / duplicate webhooks. PENDING/REVIEW are retried.
_TERMINAL_STATUSES = {CommentStatus.DELETED, CommentStatus.HIDDEN, CommentStatus.KEPT}


def _parse_ig_timestamp(value: Optional[str]) -> Optional[datetime]:
    """Parse an Instagram timestamp like '2026-06-12T05:09:48+0000' (best-effort)."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("+0000", "+00:00"))
    except Exception:
        return None


class CommentModerationService:
    """Ingest + moderate a single Instagram comment (rules fast-lane)."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def _get_existing(self, ig_comment_id: str) -> Optional[Comment]:
        result = await self.db.execute(
            select(Comment).where(Comment.ig_comment_id == ig_comment_id)
        )
        return result.scalar_one_or_none()

    async def ingest_and_moderate(
        self,
        channel,
        *,
        ig_comment_id: str,
        ig_media_id: str,
        text: str,
        author_ig_id: Optional[str] = None,
        author_username: Optional[str] = None,
        parent_ig_comment_id: Optional[str] = None,
        is_reply: bool = False,
        media_permalink: Optional[str] = None,
        comment_created_time: Optional[datetime] = None,
        extra_brand_handles: Iterable[str] = (),
    ) -> Optional[Comment]:
        """
        Store + moderate one comment. Idempotent on ig_comment_id; returns the
        Comment row (or None if ig_comment_id was missing).
        """
        if not ig_comment_id:
            return None

        existing = await self._get_existing(ig_comment_id)
        if existing is not None and existing.status in _TERMINAL_STATUSES:
            return existing  # already handled — skip cheaply

        comment = existing or Comment(
            channel_id=channel.id,
            ig_comment_id=ig_comment_id,
            ig_media_id=ig_media_id,
            parent_ig_comment_id=parent_ig_comment_id,
            is_reply=is_reply,
            author_ig_id=author_ig_id,
            author_username=author_username,
            text=text or "",
            media_permalink=media_permalink,
            comment_created_time=comment_created_time,
            status=CommentStatus.PENDING,
        )
        if existing is None:
            self.db.add(comment)
        else:
            comment.text = text or comment.text  # refresh latest content on retry

        verdict = classify_by_rules(comment.text, extra_brand_handles=extra_brand_handles)

        if verdict is None:
            # Deterministic layer can't decide. The LLM stage (Phase 3) will go
            # here. For now keep it (only rule-matched threats are auto-removed).
            comment.classified_by = "rule"
            comment.risk_category = None
            comment.status = CommentStatus.KEPT
            comment.action_taken = "kept"
            await self.db.commit()
            await self.db.refresh(comment)
            return comment

        comment.classified_by = "rule"
        comment.confidence = 1.0
        comment.risk_category = CommentRiskCategory(verdict.category)
        comment.contains_brand_tag = verdict.contains_brand_tag
        comment.brand_or_entity = verdict.brand_or_entity
        comment.llm_reason = verdict.reason

        client = instagram_client_for(channel)
        try:
            if verdict.action == "delete":
                await client.delete_comment(ig_comment_id)
                comment.status = CommentStatus.DELETED
                comment.action_taken = "deleted"
                comment.moderated_at = datetime.now(timezone.utc)
                logger.info(
                    "comment auto-deleted",
                    ig_comment_id=ig_comment_id,
                    category=verdict.category,
                    reason=verdict.reason,
                    brand=verdict.brand_or_entity,
                )
            elif verdict.action == "hide":
                await client.hide_comment(ig_comment_id, hide=True)
                comment.status = CommentStatus.HIDDEN
                comment.action_taken = "hidden"
                comment.moderated_at = datetime.now(timezone.utc)
                logger.info(
                    "comment auto-hidden",
                    ig_comment_id=ig_comment_id,
                    category=verdict.category,
                )
        except InstagramAPIError as e:
            # Don't lose the verdict — flag for human review and let the next
            # sweep retry (status not terminal).
            comment.status = CommentStatus.REVIEW
            comment.action_taken = f"{verdict.action}_failed"
            comment.llm_reason = f"{verdict.reason} | {verdict.action}_failed: {e}"
            logger.warning(
                "comment moderation action failed",
                ig_comment_id=ig_comment_id,
                action=verdict.action,
                error=str(e),
            )

        await self.db.commit()
        await self.db.refresh(comment)
        return comment

    async def ingest_from_api_comment(
        self,
        channel,
        comment_obj: dict,
        *,
        media_id: str,
        media_permalink: Optional[str] = None,
        is_reply: bool = False,
        parent_ig_comment_id: Optional[str] = None,
        extra_brand_handles: Iterable[str] = (),
    ) -> Optional[Comment]:
        """Adapt a Graph API comment object ({id,text,from,timestamp,...})."""
        frm = comment_obj.get("from") or {}
        return await self.ingest_and_moderate(
            channel,
            ig_comment_id=comment_obj.get("id"),
            ig_media_id=media_id,
            text=comment_obj.get("text") or "",
            author_ig_id=frm.get("id"),
            author_username=frm.get("username"),
            parent_ig_comment_id=parent_ig_comment_id,
            is_reply=is_reply,
            media_permalink=media_permalink,
            comment_created_time=_parse_ig_timestamp(comment_obj.get("timestamp")),
            extra_brand_handles=extra_brand_handles,
        )
