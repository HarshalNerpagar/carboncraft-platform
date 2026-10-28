"""
CarbonCraft AI System - Comment Sentinel: moderation service

The shared heart used by BOTH the real-time `comments` webhook and the periodic
sweeper. Given a comment, it:

  1. dedups on ig_comment_id (idempotent — at-least-once webhook + overlapping
     sweeps are safe);
  2. stores it in the `comments` table (audit trail; text retained even after
     deletion on Instagram);
  3. runs the two-stage classifier:
       Stage 0  comment_rules.classify_by_rules  — deterministic, instant, deletes
                the unambiguous threats (brand @-tags / spam / slurs);
       Stage 1  CommentClassifier (Claude Haiku on Vertex) — only for what the
                rules can't decide (legal threats vs lookalike questions, etc.),
                gated by COMMENT_LLM_ENABLED;
  4. acts: deletes / hides via the Instagram API and records the verdict.

LLM verdicts only LABEL by default (COMMENT_LLM_AUTO_ACTIONS off): lead/fan are
kept; every delete-class, abuse or unsure verdict goes to the human REVIEW queue.
Auto-deleting a sincere "is this illegal?" would silence a lead, and deleting
criticism looks worse than answering it. With auto-actions on, the old policy
applies: delete-class >=0.85 deletes, abuse >=0.80 hides. The deterministic rules
(brand @-tags, spam, slurs) still act on their own. A per-run LLM budget bounds
the cost of a backlog, and a comment the LLM has labelled is not labelled again.
"""

import asyncio
import os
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

# LLM categories that warrant deletion (when confident enough).
_LLM_DELETE_CATEGORIES = {"BRAND_TAG", "LEGAL_THREAT", "DEFAMATION", "SPAM"}
_LLM_DELETE_MIN_CONFIDENCE = 0.85
_LLM_ABUSE_MIN_CONFIDENCE = 0.80


def _flag(name: str) -> bool:
    return os.getenv(name, "false").strip().lower() in ("1", "true", "yes", "on")


def _llm_enabled() -> bool:
    return _flag("COMMENT_LLM_ENABLED")


def _llm_auto_actions() -> bool:
    return _flag("COMMENT_LLM_AUTO_ACTIONS")


# Circuit breaker: when the LLM keeps failing (e.g. expired Google credentials),
# stop calling it for a while instead of retrying on every sweep.
_LLM_FAILS = {"streak": 0, "off_until": 0.0}
_LLM_TRIP_AFTER, _LLM_OFF_SECONDS = 3, 6 * 3600


def _llm_available() -> bool:
    import time
    return time.time() >= _LLM_FAILS["off_until"]


def _llm_result(ok: bool) -> None:
    import time
    if ok:
        _LLM_FAILS["streak"] = 0
        return
    _LLM_FAILS["streak"] += 1
    if _LLM_FAILS["streak"] >= _LLM_TRIP_AFTER and _llm_available():
        _LLM_FAILS["off_until"] = time.time() + _LLM_OFF_SECONDS
        logger.error("comment LLM failing repeatedly; paused for 6 hours", streak=_LLM_FAILS["streak"])


def _llm_budget() -> int:
    try:
        return max(0, int(os.getenv("COMMENT_LLM_MAX_PER_RUN", "150")))
    except ValueError:
        return 150


def _parse_ig_timestamp(value: Optional[str]) -> Optional[datetime]:
    """Parse an Instagram timestamp like '2026-06-12T05:09:48+0000' (best-effort)."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("+0000", "+00:00"))
    except Exception:
        return None


class CommentModerationService:
    """Ingest + moderate a single Instagram comment (rules + optional LLM)."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self._clf = None  # lazily built CommentClassifier
        self._denylist_cache = None  # lazily loaded editable brand denylist
        self._llm_left = _llm_budget()  # LLM calls this instance may still make

    async def _get_existing(self, ig_comment_id: str) -> Optional[Comment]:
        result = await self.db.execute(
            select(Comment).where(Comment.ig_comment_id == ig_comment_id)
        )
        return result.scalar_one_or_none()

    def _classifier(self):
        if self._clf is None:
            from app.services.comment_classification_service import CommentClassifier

            self._clf = CommentClassifier()
        return self._clf

    async def _denylist(self):
        """Editable brand-handle denylist from settings (added to the built-ins)."""
        if self._denylist_cache is None:
            try:
                from app.services.settings_service import settings_service

                s = await settings_service.get_settings(self.db)
                self._denylist_cache = list(getattr(s, "comment_brand_denylist", None) or [])
            except Exception:
                self._denylist_cache = []
        return self._denylist_cache

    async def _execute_action(self, comment: Comment, channel, action: str, ig_comment_id: str) -> None:
        """Apply delete/hide/keep on Instagram + record it. Failures -> REVIEW (retried)."""
        if action == "keep":
            comment.status = CommentStatus.KEPT
            comment.action_taken = "kept"
            return
        client = instagram_client_for(channel)
        try:
            if action == "delete":
                await client.delete_comment(ig_comment_id)
                comment.status = CommentStatus.DELETED
                comment.action_taken = "deleted"
                comment.moderated_at = datetime.now(timezone.utc)
                logger.info(
                    "comment auto-deleted",
                    ig_comment_id=ig_comment_id,
                    category=comment.risk_category.value if comment.risk_category else None,
                    by=comment.classified_by,
                    brand=comment.brand_or_entity,
                )
            elif action == "hide":
                await client.hide_comment(ig_comment_id, hide=True)
                comment.status = CommentStatus.HIDDEN
                comment.action_taken = "hidden"
                comment.moderated_at = datetime.now(timezone.utc)
                logger.info(
                    "comment auto-hidden",
                    ig_comment_id=ig_comment_id,
                    category=comment.risk_category.value if comment.risk_category else None,
                    by=comment.classified_by,
                )
        except InstagramAPIError as e:
            comment.status = CommentStatus.REVIEW
            comment.action_taken = f"{action}_failed"
            comment.llm_reason = f"{comment.llm_reason or ''} | {action}_failed: {e}".strip(" |")
            logger.warning(
                "comment moderation action failed",
                ig_comment_id=ig_comment_id,
                action=action,
                error=str(e),
            )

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
        if (existing is not None and existing.classified_by == "llm"
                and existing.action_taken != "llm_failed" and (text or "") == (existing.text or "")):
            return existing  # labelled already and waiting for a human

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

        # --- Stage 0: deterministic fast-lane ------------------------------------
        handles = list(extra_brand_handles) + await self._denylist()
        verdict = classify_by_rules(comment.text, extra_brand_handles=handles)
        if verdict is not None:
            comment.classified_by = "rule"
            comment.confidence = 1.0
            comment.risk_category = CommentRiskCategory(verdict.category)
            comment.contains_brand_tag = verdict.contains_brand_tag
            comment.brand_or_entity = verdict.brand_or_entity
            comment.llm_reason = verdict.reason
            await self._execute_action(comment, channel, verdict.action, ig_comment_id)
            await self.db.commit()
            await self.db.refresh(comment)
            return comment

        # --- Stage 1: LLM smart-lane (only if enabled and within budget) ---------
        if not _llm_enabled() or self._llm_left <= 0 or not _llm_available():
            # This process has no Vertex creds (e.g. the internet-facing web tier).
            # Leave the nuanced comment as PENDING (non-terminal) so the
            # LLM-enabled sweeper adjudicates it on its next pass.
            comment.classified_by = "rule"
            comment.risk_category = None
            comment.status = CommentStatus.PENDING
            comment.action_taken = "awaiting_llm"
            await self.db.commit()
            await self.db.refresh(comment)
            return comment

        # Run the (sync) Vertex call off the event loop.
        self._llm_left -= 1
        decision = await asyncio.to_thread(
            self._classifier().classify, comment.text, "", comment.is_reply
        )
        _llm_result(decision is not None)
        if decision is None:
            # LLM unavailable/unparseable — fail safe to human review; retried later.
            comment.classified_by = "llm"
            comment.status = CommentStatus.REVIEW
            comment.action_taken = "llm_failed"
            await self.db.commit()
            await self.db.refresh(comment)
            return comment

        category = (decision.get("category") or "").upper()
        confidence = float(decision.get("confidence") or 0.0)
        comment.classified_by = "llm"
        comment.confidence = confidence
        comment.llm_reason = decision.get("reason")
        comment.contains_brand_tag = bool(decision.get("contains_brand_tag"))
        comment.brand_or_entity = decision.get("brand_or_entity")
        try:
            comment.risk_category = CommentRiskCategory(category.lower())
        except ValueError:
            comment.risk_category = None

        auto = _llm_auto_actions()
        if auto and category in _LLM_DELETE_CATEGORIES and confidence >= _LLM_DELETE_MIN_CONFIDENCE:
            await self._execute_action(comment, channel, "delete", ig_comment_id)
        elif auto and category == "ABUSE" and confidence >= _LLM_ABUSE_MIN_CONFIDENCE:
            await self._execute_action(comment, channel, "hide", ig_comment_id)
        elif category in ("LEAD", "FAN"):
            comment.status = CommentStatus.KEPT
            comment.action_taken = "kept"
        else:
            # UNSURE, a delete-class or abuse label (label-only mode), or a verdict
            # below the confidence bar: a human decides.
            comment.status = CommentStatus.REVIEW
            comment.action_taken = "review"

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
