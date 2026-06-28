"""
CarbonCraft AI System - Print Job Model

A PrintJob is one request to print a shipment's shipping label on the office
printer. An agent enqueues it from the dashboard (status QUEUED); a small "print
bridge" running on the office PC polls the backend over HTTPS (outbound-only),
atomically CLAIMS the oldest queued job, downloads the label PDF from the backend
(the single trust boundary — the bridge never touches Shiprocket), prints it
silently, then acks PRINTED/FAILED.

This makes printing work from anywhere: the agent's click only writes a row; the
bridge — on the same network as the printer — does the actual printing. The PC
can be off (jobs simply wait QUEUED) and drains the queue when it comes online.
"""

import enum
from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PrintJobStatus(str, enum.Enum):
    """Lifecycle of a single label print request."""

    QUEUED = "queued"        # enqueued by an agent, awaiting the office bridge
    CLAIMED = "claimed"      # a bridge atomically took it (downloading/spooling)
    PRINTING = "printing"    # bridge invoked the printer
    PRINTED = "printed"      # terminal success
    FAILED = "failed"        # terminal failure (agent can re-print)
    CANCELLED = "cancelled"  # cancelled before printing


# A request is "in flight" in these states — a new print of the same shipment
# returns the existing job rather than duplicating it (defeats double-clicks).
ACTIVE_PRINT_STATUSES = {
    PrintJobStatus.QUEUED,
    PrintJobStatus.CLAIMED,
    PrintJobStatus.PRINTING,
}

TERMINAL_PRINT_STATUSES = {
    PrintJobStatus.PRINTED,
    PrintJobStatus.FAILED,
    PrintJobStatus.CANCELLED,
}


class PrintJob(Base):
    """A request to print one shipment's shipping label on the office printer."""

    __tablename__ = "print_jobs"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    shipment_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("shipments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Shipment whose label is being printed",
    )

    status: Mapped[PrintJobStatus] = mapped_column(
        Enum(PrintJobStatus, values_callable=lambda x: [e.value for e in x]),
        default=PrintJobStatus.QUEUED,
        server_default="queued",
        nullable=False,
        index=True,
    )

    printer_name: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True, comment="Printer the bridge last reported (audit)"
    )
    copies: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    attempts: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False,
        comment="Claim count — used to fail-out perpetually-stuck jobs",
    )

    claimed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True,
        comment="When a bridge claimed it (used for stuck-job reclaim)",
    )
    printed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    requested_by_agent_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    bridge_id: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, comment="Bridge instance (hostname) that handled it"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_PRINT_STATUSES

    def __repr__(self) -> str:
        return f"<PrintJob({self.id}, shipment={self.shipment_id}, status={self.status.value})>"
