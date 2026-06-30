"""
CarbonCraft AI System - Instagram Comment Model (Comment Sentinel)

Every Instagram comment we ingest — via the real-time `comments` webhook or the
polling sweeper — is stored here together with its moderation verdict and the
action we took. This row is BOTH:

  * the operational record  — dedup by ig_comment_id, repeat-offender lookup by
    the author's Instagram-scoped id (IGSID), per-media review queues; and
  * the audit trail         — we deliberately KEEP the original text even after a
    comment is deleted on Instagram (Meta wipes it), so a human can review false
    positives and the classifier can be tuned against real decisions.

Routing reuses the Channel registry: a comment belongs to exactly one Channel
(one connected Instagram account). channel.phone_number_id is the IG account id
and channel.access_token its token — see app/models/channel.py.
"""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.channel import Channel


class CommentStatus(str, enum.Enum):
    """Where a comment sits in the moderation lifecycle."""

    PENDING = "pending"  # ingested, not yet classified
    KEPT = "kept"        # reviewed/allowed to remain public
    HIDDEN = "hidden"    # hidden on Instagram (reversible)
    DELETED = "deleted"  # permanently deleted on Instagram
    REVIEW = "review"    # awaiting human review (gray zone)


class CommentRiskCategory(str, enum.Enum):
    """
    Risk classification, tuned to the takedown-protection use case rather than
    generic moderation. The action each category maps to is enforced by the
    moderation policy, not the model:

        BRAND_TAG / LEGAL_THREAT / DEFAMATION / SPAM -> delete
        ABUSE                                        -> hide (or delete)
        LEAD / FAN / SAFE                            -> keep
        UNSURE                                       -> human review
    """

    BRAND_TAG = "brand_tag"        # @-tags a card brand / bank / regulator / press
    LEGAL_THREAT = "legal_threat"  # "will sue", "illegal", "report you to ..."
    DEFAMATION = "defamation"      # "scam", "fake company", "fake id"
    SPAM = "spam"                  # links, followers-for-sale, loan/promo
    ABUSE = "abuse"                # slurs / sexual harassment
    LEAD = "lead"                  # buying intent / genuine product question
    FAN = "fan"                    # praise / banter / meme
    SAFE = "safe"                  # benign / neutral
    UNSURE = "unsure"              # classifier not confident -> review queue


class Comment(Base):
    """An Instagram comment on a brand reel/post, with its moderation verdict."""

    __tablename__ = "comments"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Owning channel (one connected Instagram account) — routing source of truth
    channel_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("channels.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # ---- Instagram identifiers ----
    ig_media_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        comment="Instagram media id (the reel/post the comment is on)",
    )
    ig_comment_id: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
        comment="Instagram comment id — dedup key across webhook + sweeper",
    )
    parent_ig_comment_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="Parent IG comment id when this is a reply (else null)",
    )
    is_reply: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    # ---- Author (IGSID is reliable; username is best-effort per Meta) ----
    author_ig_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="Commenter Instagram-scoped id (IGSID) — repeat-offender key",
    )
    author_username: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )

    # ---- Content ----
    text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Original comment text — RETAINED even after deletion for audit",
    )
    media_permalink: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Permalink of the parent media (dashboard convenience)",
    )

    # ---- Moderation verdict ----
    status: Mapped[CommentStatus] = mapped_column(
        Enum(CommentStatus, values_callable=lambda x: [e.value for e in x]),
        default=CommentStatus.PENDING,
        nullable=False,
        index=True,
    )
    risk_category: Mapped[Optional[CommentRiskCategory]] = mapped_column(
        Enum(CommentRiskCategory, values_callable=lambda x: [e.value for e in x]),
        nullable=True,
    )
    action_taken: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        comment="What we did: deleted | hidden | kept | none",
    )
    classified_by: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        comment="Decision source: rule | llm | human",
    )
    confidence: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        comment="Classifier confidence 0.0-1.0 (null for deterministic rules)",
    )
    contains_brand_tag: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="True if the text @-tags a brand/bank/regulator handle",
    )
    brand_or_entity: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="The tagged/named brand or entity, if any",
    )
    llm_reason: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Short explanation from the classifier (audit/tuning)",
    )

    # ---- Timestamps ----
    comment_created_time: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the comment was posted on Instagram",
    )
    moderated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When a moderation action was applied",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # ---- Relationships ----
    channel: Mapped["Channel"] = relationship(
        "Channel",
        back_populates="comments",
    )

    __table_args__ = (
        Index("ix_comments_channel_media", "channel_id", "ig_media_id"),
        Index("ix_comments_status_created", "status", "created_at"),
    )

    def to_dict(self) -> dict:
        """Serialize for API responses (dashboard review queue + audit log)."""
        return {
            "id": str(self.id),
            "channel_id": str(self.channel_id),
            "ig_media_id": self.ig_media_id,
            "ig_comment_id": self.ig_comment_id,
            "parent_ig_comment_id": self.parent_ig_comment_id,
            "is_reply": self.is_reply,
            "author_ig_id": self.author_ig_id,
            "author_username": self.author_username,
            "text": self.text,
            "media_permalink": self.media_permalink,
            "status": self.status.value,
            "risk_category": self.risk_category.value if self.risk_category else None,
            "action_taken": self.action_taken,
            "classified_by": self.classified_by,
            "confidence": self.confidence,
            "contains_brand_tag": self.contains_brand_tag,
            "brand_or_entity": self.brand_or_entity,
            "llm_reason": self.llm_reason,
            "comment_created_time": (
                self.comment_created_time.isoformat() if self.comment_created_time else None
            ),
            "moderated_at": self.moderated_at.isoformat() if self.moderated_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return (
            f"<Comment(ig_comment_id={self.ig_comment_id}, "
            f"status={self.status.value}, "
            f"risk={self.risk_category.value if self.risk_category else None})>"
        )
