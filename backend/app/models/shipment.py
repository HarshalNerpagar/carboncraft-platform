"""
CarbonCraft AI System - Shipment Model

A Shipment is the first-class logistics aggregate: it groups 1..N orders that
share the same brand, payment method and ship-to address into ONE Shiprocket
shipment (one AWB, one label). It owns the Shiprocket order/AWB/label/tracking
lifecycle; each member Order references its shipment via Order.shipment_id, and
the per-order shiprocket_*/tracking_number/courier columns are kept as mirrors
so existing order views keep working unchanged.

A single-order ship is just a group of size 1 — there is no special case.
"""

import enum
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.agent import Agent
    from app.models.brand import Brand
    from app.models.order import Order


class ShipmentStatus(str, enum.Enum):
    """Lifecycle of a Shiprocket shipment (independent of per-order OrderStatus)."""

    DRAFT = "draft"                        # row created; nothing sent to Shiprocket yet
    SR_ORDER_CREATED = "sr_order_created"  # /orders/create/adhoc done, no AWB yet
    AWB_ASSIGNED = "awb_assigned"
    LABEL_GENERATED = "label_generated"
    PICKUP_SCHEDULED = "pickup_scheduled"
    IN_TRANSIT = "in_transit"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    RTO = "rto"                            # return-to-origin (SR 9/10/14/40/41/46)
    CANCELLED = "cancelled"
    FAILED = "failed"                      # recoverable; last_error is set, step retryable


# Statuses past which polling for tracking updates is pointless.
TERMINAL_SHIPMENT_STATUSES = {
    ShipmentStatus.DELIVERED,
    ShipmentStatus.CANCELLED,
}


class Shipment(Base):
    """A consolidated courier shipment grouping one or more orders."""

    __tablename__ = "shipments"

    provider: Mapped[str] = mapped_column(String(20), default="shiprocket", server_default="shiprocket", nullable=False)

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Human-readable number: SHP-YYMM-NNNN (mirrors order numbering)
    shipment_number: Mapped[str] = mapped_column(
        String(24),
        unique=True,
        index=True,
        nullable=False,
        comment="Human-readable shipment number: SHP-YYMM-NNNN",
    )

    # Brand — NOT NULL so a shipment is structurally single-brand (never mixes brands)
    brand_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Brand this shipment belongs to (single-brand guard)",
    )

    status: Mapped[ShipmentStatus] = mapped_column(
        Enum(ShipmentStatus, values_callable=lambda x: [e.value for e in x]),
        default=ShipmentStatus.DRAFT,
        nullable=False,
        index=True,
    )

    payment_method: Mapped[str] = mapped_column(
        String(10),
        default="Prepaid",
        nullable=False,
        comment='Shiprocket payment method: "Prepaid" or "COD" (one per shipment)',
    )

    # ---- Ship-to snapshot (captured at create from the member orders) ----
    ship_to_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ship_to_phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    ship_to_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ship_to_city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ship_to_state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ship_to_pincode: Mapped[Optional[str]] = mapped_column(String(10), nullable=True, index=True)
    ship_to_landmark: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # Grouping key (sha256 of normalized address + pincode + last10(phone))
    address_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)

    # ---- Parcel ----
    total_weight_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 3), nullable=True)
    length_cm: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 2), nullable=True)
    breadth_cm: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 2), nullable=True)
    height_cm: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 2), nullable=True)
    sub_total: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    item_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # ---- Shiprocket identifiers ----
    shiprocket_order_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    shiprocket_shipment_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    awb_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    courier_company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    courier_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pickup_location_nickname: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pickup_token_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # ---- Document URLs (Shiprocket S3 PDFs) ----
    label_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    manifest_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    invoice_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # ---- Tracking ----
    sr_status_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sr_status_label: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    tracking_events: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    edd: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    last_tracked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    pickup_scheduled_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # ---- Safety / audit ----
    idempotency_key: Mapped[Optional[str]] = mapped_column(
        String(64),
        unique=True,
        nullable=True,
        comment="Prevents a double Shiprocket create on retry",
    )
    last_error: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Captured failure of the last step (for the Retry UI)",
    )
    created_by_agent_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )

    # ---- Timestamps ----
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # ---- Relationships ----
    brand: Mapped["Brand"] = relationship("Brand")
    created_by_agent: Mapped[Optional["Agent"]] = relationship(
        "Agent",
        foreign_keys=[created_by_agent_id],
    )
    orders: Mapped[List["Order"]] = relationship(
        "Order",
        back_populates="shipment",
    )

    @property
    def is_terminal(self) -> bool:
        """True once delivered/cancelled — no further tracking polls needed."""
        return self.status in TERMINAL_SHIPMENT_STATUSES

    def __repr__(self) -> str:
        return f"<Shipment({self.shipment_number}, status={self.status.value}, awb={self.awb_code})>"
