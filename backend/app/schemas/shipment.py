"""
CarbonCraft AI System - Shipment Schemas

Pydantic request/response models for the dashboard-driven Shiprocket logistics
flow: preview/consolidation, courier serviceability, shipment creation + documents,
tracking and the Ready-to-Ship queue.

NOTE: this module must NOT import from app.schemas.order (order.py imports
ShipmentSummary from here — keep the dependency one-directional).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.shipment import ShipmentStatus


# ============ Requests ============

class ShipmentPreviewRequest(BaseModel):
    """Preview how a set of selected orders would consolidate into one shipment."""
    order_ids: List[UUID] = Field(..., min_length=1)


class ShipmentServiceabilityRequest(BaseModel):
    """Check courier options for a group of orders (optionally overriding parcel)."""
    order_ids: List[UUID] = Field(..., min_length=1)
    weight_kg: Optional[Decimal] = Field(None, gt=Decimal("0"))
    length_cm: Optional[Decimal] = Field(None, gt=Decimal("0"))
    breadth_cm: Optional[Decimal] = Field(None, gt=Decimal("0"))
    height_cm: Optional[Decimal] = Field(None, gt=Decimal("0"))


class ShipmentCreateRequest(BaseModel):
    """Create (and AWB + label) a consolidated shipment for a group of orders."""
    order_ids: List[UUID] = Field(..., min_length=1)
    courier_id: Optional[int] = Field(None, description="Chosen courier_company_id; omit to auto-assign")
    weight_kg: Decimal = Field(..., gt=Decimal("0"))
    length_cm: Optional[Decimal] = Field(None, gt=Decimal("0"))
    breadth_cm: Optional[Decimal] = Field(None, gt=Decimal("0"))
    height_cm: Optional[Decimal] = Field(None, gt=Decimal("0"))
    idempotency_key: Optional[str] = Field(None, max_length=64)


class ShipmentDocumentsRequest(BaseModel):
    """Generate manifest/invoice (label is generated at create time)."""
    label: bool = False
    manifest: bool = False
    invoice: bool = False


# ============ Preview / serviceability responses ============

class ShipmentItemPreview(BaseModel):
    name: str
    sku: Optional[str] = None
    units: int
    selling_price: Decimal


class PreviewOrder(BaseModel):
    """One selected order's status within a consolidation preview."""
    order_id: UUID
    order_number: Optional[str] = None
    customer_name: Optional[str] = None
    amount: Decimal
    item_count: int
    eligible: bool
    reasons: List[str] = Field(default_factory=list)


class ShipToPreview(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    landmark: Optional[str] = None


class ShipmentPreview(BaseModel):
    """Result of consolidating a set of selected orders into one shipment."""
    can_ship: bool
    blocking_reason: Optional[str] = None
    brand_id: Optional[UUID] = None
    brand_slug: Optional[str] = None
    brand_name: Optional[str] = None
    payment_method: Optional[str] = None
    pickup_location: Optional[str] = None
    ship_to: ShipToPreview = Field(default_factory=ShipToPreview)
    orders: List[PreviewOrder] = Field(default_factory=list)       # the shippable group
    excluded: List[PreviewOrder] = Field(default_factory=list)     # selected but not in the group
    items: List[ShipmentItemPreview] = Field(default_factory=list)
    item_count: int = 0
    sub_total: Decimal = Decimal("0")
    suggested_weight_kg: Decimal = Decimal("0")
    weight_estimated: bool = True
    suggested_length_cm: Decimal = Decimal("18")
    suggested_breadth_cm: Decimal = Decimal("12")
    suggested_height_cm: Decimal = Decimal("2")
    warnings: List[str] = Field(default_factory=list)


class CourierOption(BaseModel):
    courier_company_id: int
    courier_name: str
    rate: Optional[Decimal] = None
    estimated_delivery_days: Optional[str] = None
    etd: Optional[str] = None
    cod: Optional[int] = None
    is_surface: Optional[bool] = None
    rating: Optional[float] = None
    recommended: bool = False


class ServiceabilityResponse(BaseModel):
    couriers: List[CourierOption] = Field(default_factory=list)
    recommended_courier_company_id: Optional[int] = None


# ============ Shipment responses ============

class ShipmentOrderRef(BaseModel):
    """Lightweight reference to a member order within a shipment."""
    id: UUID
    order_number: Optional[str] = None
    customer_name: Optional[str] = None
    amount: Decimal
    card_design: Optional[str] = None
    status: str


class ShipmentSummary(BaseModel):
    """Compact shipment view embedded in an OrderResponse (drives ShipmentPanel)."""
    provider: str = "shiprocket"
    id: UUID
    shipment_number: str
    status: ShipmentStatus
    payment_method: str
    awb_code: Optional[str] = None
    courier_name: Optional[str] = None
    label_url: Optional[str] = None
    manifest_url: Optional[str] = None
    invoice_url: Optional[str] = None
    sr_status_label: Optional[str] = None
    edd: Optional[date] = None
    pickup_token_number: Optional[str] = None
    pickup_scheduled_date: Optional[datetime] = None
    last_error: Optional[str] = None
    order_count: int = 1

    model_config = {"from_attributes": True}


class ShipmentResponse(BaseModel):
    """Full shipment detail (logistics page + GET /shipments/{id})."""
    provider: str = "shiprocket"
    id: UUID
    shipment_number: str
    status: ShipmentStatus
    payment_method: str

    brand_id: UUID
    brand_slug: Optional[str] = None
    brand_name: Optional[str] = None
    brand_color: Optional[str] = None

    ship_to: ShipToPreview = Field(default_factory=ShipToPreview)

    total_weight_kg: Optional[Decimal] = None
    length_cm: Optional[Decimal] = None
    breadth_cm: Optional[Decimal] = None
    height_cm: Optional[Decimal] = None
    sub_total: Optional[Decimal] = None
    item_count: int = 0

    shiprocket_order_id: Optional[int] = None
    shiprocket_shipment_id: Optional[int] = None
    awb_code: Optional[str] = None
    courier_company_id: Optional[int] = None
    courier_name: Optional[str] = None
    pickup_location_nickname: Optional[str] = None
    pickup_token_number: Optional[str] = None

    label_url: Optional[str] = None
    manifest_url: Optional[str] = None
    invoice_url: Optional[str] = None

    sr_status_id: Optional[int] = None
    sr_status_label: Optional[str] = None
    tracking_events: Optional[list] = None
    edd: Optional[date] = None
    last_tracked_at: Optional[datetime] = None
    pickup_scheduled_date: Optional[datetime] = None

    last_error: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    orders: List[ShipmentOrderRef] = Field(default_factory=list)


class ShipmentListResponse(BaseModel):
    shipments: List[ShipmentResponse]
    total: int


# ============ Stats (cockpit KPIs) ============

class ShipmentExceptionCounts(BaseModel):
    failed: int = 0
    rto: int = 0
    pickup_overdue: int = 0
    in_transit_stale: int = 0


class ShipmentDeliveryPerf(BaseModel):
    delivered_30d: int = 0
    avg_delivery_days: Optional[float] = None  # avg days created -> delivered (30d)
    on_time_pct: Optional[float] = None        # % delivered on/before courier EDD (30d)
    rto_rate_pct: Optional[float] = None        # rto / (delivered + rto) (30d)


class ShipmentStatsResponse(BaseModel):
    counts_by_status: Dict[str, int] = Field(default_factory=dict)
    exceptions: ShipmentExceptionCounts
    in_flight_value: Decimal = Decimal("0")    # sum of sub_total for in-flight shipments
    delivery_perf: ShipmentDeliveryPerf


# ============ Ready-to-ship queue ============

class ReadyToShipGroup(BaseModel):
    """A suggested consolidation bundle for the Ready-to-Ship queue."""
    group_key: str
    brand_id: UUID
    brand_slug: Optional[str] = None
    brand_name: Optional[str] = None
    payment_method: str
    ship_to: ShipToPreview = Field(default_factory=ShipToPreview)
    order_ids: List[UUID] = Field(default_factory=list)
    order_numbers: List[str] = Field(default_factory=list)
    customer_name: Optional[str] = None
    order_count: int
    total_amount: Decimal = Decimal("0")


class ReadyToShipResponse(BaseModel):
    groups: List[ReadyToShipGroup] = Field(default_factory=list)
    total_groups: int = 0
    total_orders: int = 0


class WalletResponse(BaseModel):
    balance_amount: Decimal
    currency: str = "INR"
    low_balance: bool = False
