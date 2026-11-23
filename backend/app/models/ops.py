"""Mira Ops Hub tables (ARCHITECTURE.md §3). Additive; created by alembic revision ops_hub_001.

No native PostgreSQL enums on purpose: every status/kind column is a short string, so adding a value never needs a
type migration and the release enum-drift check (app/core/schema_compatibility.py) is unaffected.
The DB is the single source of truth; Telegram messages are views registered in ops_tg_messages.
"""
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, SmallInteger, String, Text,
                        UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ts(nullable: bool = True, now: bool = False) -> Any:
    # Python default as well as the server default: async sessions must never lazy-load an expired timestamp.
    extra = {"server_default": func.now(), "default": _utcnow} if now else {}
    return mapped_column(DateTime(timezone=True), nullable=nullable, **extra)


class OpsConfig(Base):
    """Rows: hub, roles, brain (see services/ops/config.py for keys and defaults)."""
    __tablename__ = "ops_config"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    updated_at: Mapped[datetime] = _ts(False, True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class OpsStaff(Base):
    """One person on the team. `key` equals the owed-task owner string (customer_pilot_tasks.owner)."""
    __tablename__ = "ops_staff"
    __table_args__ = (Index("ix_ops_staff_telegram_user_id", "telegram_user_id"),)

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    key: Mapped[str] = mapped_column(String(24), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    # founder, payments, production, dispatch, sales, viewer
    roles: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default=text("'{}'::text[]"), default=list)
    telegram_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, unique=True)
    telegram_username: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    agent_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)
    lang: Mapped[str] = mapped_column(String(4), nullable=False, server_default="en", default="en")  # mr | hi | en
    hours: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"), default=True)
    joined_at: Mapped[Optional[datetime]] = _ts()
    created_at: Mapped[datetime] = _ts(False, True)


class OpsOrderState(Base):
    """Fine-grained ops stage of one order. orders.status stays the coarse status (stages.py mapping)."""
    __tablename__ = "ops_order_state"
    __table_args__ = (Index("ix_ops_order_state_stage_live", "stage", postgresql_where=text("live")),)

    order_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True)
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    stage_since: Mapped[datetime] = _ts(False, True)
    hold_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    held_from_stage: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # resume target of on_hold
    assignee_staff_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("ops_staff.id", ondelete="SET NULL"), nullable=True)
    due_at: Mapped[Optional[datetime]] = _ts()
    promised_date: Mapped[Optional[datetime]] = _ts()
    live: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"), default=True)
    last_activity_at: Mapped[datetime] = _ts(False, True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1", default=1)
    # needs_design_approval, full_service, card_received, cod_approved, cod_amount, intl, awb, awb_courier ...
    flags: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    created_at: Mapped[datetime] = _ts(False, True)


class OpsOrderEvent(Base):
    """Append-only order timeline. Never UPDATE or DELETE (undo is a new event)."""
    __tablename__ = "ops_order_events"
    __table_args__ = (Index("ix_ops_order_events_order_created", "order_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    # transition, note, photo, file, payment, shipment, message_link, assignment, hold, undo, denied, status_change
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    transition: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    from_stage: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    to_stage: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # ops_order_state.version after this event
    actor_staff_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("ops_staff.id", ondelete="SET NULL"), nullable=True)
    actor_kind: Mapped[str] = mapped_column(String(16), nullable=False)  # staff, mira, system, customer, webhook, agent
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # telegram, board, dashboard, whatsapp, system
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _ts(False, True)


class OpsAction(Base):
    """A proposal ("Mira proposes, people confirm"). id is 8 chars of base32."""
    __tablename__ = "ops_actions"
    __table_args__ = (Index("ix_ops_actions_status_expires", "status", "expires_at"),)

    id: Mapped[str] = mapped_column(String(8), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    order_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=True)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    proposed_by: Mapped[str] = mapped_column(String(24), nullable=False)  # mira, system, or a staff key
    allowed_roles: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default=text("'{}'::text[]"), default=list)
    # pending, confirmed, rejected, expired, executed, failed
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending", default="pending")
    decided_by_staff_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("ops_staff.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[Optional[datetime]] = _ts()
    expires_at: Mapped[Optional[datetime]] = _ts()
    result: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = _ts(False, True)


class OpsTgMessage(Base):
    """Registry of bot messages, for edit-in-place and reconciliation."""
    __tablename__ = "ops_tg_messages"
    __table_args__ = (
        UniqueConstraint("chat_id", "message_id", name="uq_ops_tg_messages_chat_message"),
        Index("ix_ops_tg_messages_order_live", "order_id", postgresql_where=text("NOT superseded")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    thread_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # order_card, action, digest, alert, welcome, reply
    order_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=True)
    action_id: Mapped[Optional[str]] = mapped_column(String(8), ForeignKey("ops_actions.id", ondelete="SET NULL"), nullable=True)
    stage: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    render_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = _ts(False, True)
    edited_at: Mapped[Optional[datetime]] = _ts()
    superseded: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"), default=False)


class OpsTgUpdate(Base):
    """Every Telegram update once (idempotency + audit). Insert with ON CONFLICT DO NOTHING. Prune after 30 days."""
    __tablename__ = "ops_tg_updates"

    update_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    kind: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    from_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    chat_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    received_at: Mapped[datetime] = _ts(False, True)
    processed_at: Mapped[Optional[datetime]] = _ts()
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)


class OpsOutbox(Base):
    """Transactional outbox: rows are written in the same transaction as the state change, drained by the gateway."""
    __tablename__ = "ops_outbox"
    __table_args__ = (Index("ix_ops_outbox_status_next", "status", "next_attempt_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, server_default="telegram", default="telegram")
    method: Mapped[str] = mapped_column(String(48), nullable=False)  # Bot API method, e.g. sendMessage
    chat_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    thread_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    # What to record after a successful send (e.g. ops_tg_messages registry fields). Free-form for the gateway.
    meta: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    order_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=True)
    dedupe_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, unique=True)
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="5", default=5)  # lower first
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="queued", default="queued")  # queued sent failed dead
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0", default=0)
    next_attempt_at: Mapped[datetime] = _ts(False, True)
    result: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _ts(False, True)


class OpsMemory(Base):
    """Notes, customer facts, playbook rules and staff facts. Add-only: retire, never delete."""
    __tablename__ = "ops_memory"
    __table_args__ = (Index("ix_ops_memory_scope", "scope_type", "scope_id"),)

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False)  # order, customer, staff, global
    scope_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # note, fact, rule, preference
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="active", default="active")  # proposed active retired
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # telegram, board, mira, founder
    source_ref: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    author_staff_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("ops_staff.id", ondelete="SET NULL"), nullable=True)
    approved_by_staff_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("ops_staff.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = _ts(False, True)
    retired_at: Mapped[Optional[datetime]] = _ts()


class OpsFile(Base):
    """Files attached to orders through the hub (proof photos, label PDFs, designs, screenshots)."""
    __tablename__ = "ops_files"
    __table_args__ = (UniqueConstraint("sha256", "order_id", name="uq_ops_files_sha_order"),
                      Index("ix_ops_files_order", "order_id"))

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # proof_photo, label_pdf, design, payment_screenshot, card_photo, other
    storage_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tg_file_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    tg_file_unique_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    mime: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uploaded_by_staff_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("ops_staff.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = _ts(False, True)


OPS_TABLES = ("ops_config", "ops_staff", "ops_order_state", "ops_order_events", "ops_actions", "ops_tg_messages",
              "ops_tg_updates", "ops_outbox", "ops_memory", "ops_files")
