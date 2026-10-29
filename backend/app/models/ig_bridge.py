"""IG Lead Bridge: reel registry, decision/send log, WhatsApp handoffs, switch state."""
from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class IgReel(Base):
    """One reel/post the bridge knows: its keyword, card and approved fact line."""
    __tablename__ = "ig_reels"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    media_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    keyword: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    aliases: Mapped[list] = mapped_column(ARRAY(String(40)), nullable=False, default=list)
    card_name: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    fact_line: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    mira_brief: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    permalink: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Campaign metadata from ContentStudio (cs-campaign register).
    reel_slug: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_trial: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    created_by: Mapped[str] = mapped_column(String(40), nullable=False, default="human")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class IgBridgeAction(Base):
    """
    Every decision the bridge makes, and every send it attempts: one row, one
    unique key (comment:<id>, dm:<mid>, ...), so a duplicate send is impossible.
    """
    __tablename__ = "ig_bridge_actions"
    __table_args__ = (
        Index("ix_ig_bridge_actions_due", "status", "scheduled_at"),
        Index("ix_ig_bridge_actions_author", "author_id", "created_at"),
        Index("ix_ig_bridge_actions_conversation", "conversation_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    idem_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    channel_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)          # comment | dm
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # private_reply | dm | junk | hide_comment | human | none
    intent: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(String(240), nullable=False)
    author_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)   # IG-scoped user id
    comment_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    message_mid: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    media_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    conversation_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    text_key: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)     # buttons / quick replies
    handoff_code: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    mode: Mapped[str] = mapped_column(String(12), nullable=False)            # shadow | assist | auto
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    # shadow | awaiting_approval | planned | sent | done | skipped | failed | cancelled
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    provider_message_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    error_detail: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class IgHandoff(Base):
    """A carboncraft link minted for one person: Instagram context → WhatsApp chat."""
    __tablename__ = "ig_handoffs"

    code: Mapped[str] = mapped_column(String(12), primary_key=True)
    channel_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    author_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ig_conversation_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    media_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    card_name: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    intent: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    question: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    clicks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_clicked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    wa_customer_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    wa_conversation_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    wa_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class IgBridgeState(Base):
    """Single row (id=1): the founder's switches. Read on every decision and send."""
    __tablename__ = "ig_bridge_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mode: Mapped[str] = mapped_column(String(12), nullable=False, default="shadow")   # off | shadow | assist | auto
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pause_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    paused_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    backoff_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    comment_flow: Mapped[str] = mapped_column(String(12), nullable=False, default="two_step")  # two_step | one_step
    comments_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_texts: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # key -> sha256 of approved variants
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)        # caps overrides
    updated_by: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
