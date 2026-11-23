"""
CarbonCraft AI System - Shipment Service

Dashboard-driven Shiprocket logistics. Consolidates N orders that share the same
brand + payment method + ship-to address into ONE Shiprocket shipment (one AWB,
one label), reusing the address already captured on each order.

Distinct from the legacy `shipping_service.py` (the customer-facing website form).

Pipeline per shipment (resumable — each step persists, failures are retryable):
  create adhoc order -> assign AWB -> generate label  (then optional pickup/docs)
Tracking is reconciled by the webhook + scheduled poll via `apply_tracking_update`.
"""

import hashlib
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

import structlog
from sqlalchemy import Date, and_, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.integrations.shiprocket_client import ShiprocketAPIError, shiprocket_client
from app.models.brand import Brand
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.shipment import Shipment, ShipmentStatus

logger = structlog.get_logger(__name__)

# Default parcel box (cm) for a metal-card pack; overridable per shipment.
# Small SQUARE mailer. These dims keep the volumetric weight (L*B*H/5000 = 0.09kg)
# well below the ~0.3kg actual weight, so billing uses the real weight (0.5kg slab)
# and never an inflated volumetric figure.
DEFAULT_LENGTH_CM = Decimal("15")
DEFAULT_BREADTH_CM = Decimal("15")
DEFAULT_HEIGHT_CM = Decimal("2")
# Real packed parcel is ~0.3kg (owner-confirmed). A consolidation is one parcel +
# a small increment per ADDITIONAL card — NOT N x base — so up to ~5 cards stay in
# the cheapest 0.5kg slab (Rs56 vs Rs105 at 1.0kg) without under-declaring (under-
# declaring vs Shiprocket's reweigh incurs a penalty). Weight is editable per shipment.
DEFAULT_WEIGHT_KG = Decimal("0.3")
EXTRA_CARD_WEIGHT_KG = Decimal("0.05")
HSN_METAL_CARD = 441122
FALLBACK_EMAIL = "support@carboncraft.in"

# Orders in these statuses can never be added to a new shipment.
INELIGIBLE_STATUSES = {
    OrderStatus.PENDING,
    OrderStatus.SHIPPED,
    OrderStatus.DELIVERED,
    OrderStatus.CANCELLED,
    OrderStatus.REFUNDED,
}

# Module-level cache of Shiprocket pickup locations (nickname -> location dict).
# Pickup locations change rarely; refreshed on a cache miss.
_pickup_cache: Dict[str, Dict[str, Any]] = {}


# ============ Exceptions ============

class ShipmentError(Exception):
    """Base class for shipment-service errors (mapped to 400 by the API)."""


class ConsolidationError(ShipmentError):
    """The selected orders cannot form a single valid shipment."""


class IncompleteAddressError(ShipmentError):
    """An order is missing required shipping address fields."""


class ShiprocketConfigError(ShipmentError):
    """A brand has no Shiprocket pickup location configured."""


class WalletInsufficientError(ShipmentError):
    """The Shiprocket wallet balance is too low to assign an AWB."""


# ============ Pure helpers ============

def _norm(s: Optional[str]) -> str:
    """Casefold, strip punctuation, collapse whitespace."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").casefold())).strip()


def _last10(phone: Optional[str]) -> str:
    return re.sub(r"\D", "", phone or "")[-10:]


def _ship_phone(order: Order) -> str:
    phone = order.shipping_phone or (order.customer.phone if order.customer else None)
    return phone or ""


def _ship_name(order: Order) -> str:
    return order.shipping_name or (order.customer.name if order.customer else None) or "Customer"


def address_hash(order: Order) -> str:
    """Stable grouping hash: normalized address + pincode + last-10 phone."""
    base = _norm(f"{order.shipping_address} {order.shipping_city} {order.shipping_state}")
    raw = base + (order.shipping_pincode or "") + _last10(_ship_phone(order))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _payment_method(order: Order) -> str:
    return "COD" if order.payment_status == PaymentStatus.COD else "Prepaid"


def group_key(order: Order) -> Tuple:
    return (order.brand_id, _payment_method(order), address_hash(order))


def _order_units(order: Order) -> int:
    if order.items:
        return sum(int(it.quantity or 1) for it in order.items)
    return 1


def _sr_items_for(order: Order) -> List[Dict[str, Any]]:
    """Build Shiprocket order_items for one order (synthesize one if none exist)."""
    if order.items:
        return [
            {
                "name": it.product_name,
                "sku": it.product_sku or "NA",
                "units": int(it.quantity or 1),
                "selling_price": float(it.unit_price or 0),
                "hsn": HSN_METAL_CARD,
            }
            for it in order.items
        ]
    name = order.card_design or (order.card_type.value if order.card_type else "Metal Card")
    return [
        {
            "name": name,
            "sku": "NA",
            "units": 1,
            "selling_price": float(order.amount or 0),
            "hsn": HSN_METAL_CARD,
        }
    ]


class ShipmentService:
    """Consolidate dashboard orders into Shiprocket shipments and manage them."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # ----------------------------------------------------------- loading

    async def _load_orders(self, order_ids: List[UUID]) -> List[Order]:
        result = await self.db.execute(
            select(Order)
            .options(
                selectinload(Order.customer),
                selectinload(Order.items),
                selectinload(Order.brand),
                selectinload(Order.shipment),
            )
            .where(Order.id.in_(order_ids)).order_by(Order.id).with_for_update()
        )
        by_id = {o.id: o for o in result.scalars().all()}
        # Preserve the caller's order (anchor = first selected eligible order).
        return [by_id[oid] for oid in order_ids if oid in by_id]

    def _eligibility(self, order: Order) -> List[str]:
        """
        Return HARD blocking reasons (empty = shippable). Only structural problems
        block: already shipped/in a shipment, no brand, missing/invalid address.
        Payment state (balance due) does NOT block — most orders ship on the booking
        advance and collect the balance later; that surfaces as a warning instead.
        """
        reasons: List[str] = []
        if order.shipment_id is not None:
            reasons.append("Already part of a shipment")
        if order.status in INELIGIBLE_STATUSES:
            reasons.append(f"Order is {order.status.value}")
        if order.brand_id is None:
            reasons.append("Order has no brand")
        pincode = (order.shipping_pincode or "").strip()
        if not (order.shipping_address and order.shipping_city and order.shipping_state and pincode):
            reasons.append("Incomplete shipping address")
        elif not re.fullmatch(r"[1-9]\d{5}", pincode):
            reasons.append("Invalid/placeholder pincode")
        if not _ship_phone(order):
            reasons.append("No contact phone")
        return reasons

    def _warnings(self, order: Order) -> List[str]:
        """Non-blocking advisories shown to the agent (they still decide to ship)."""
        w: List[str] = []
        if not order.is_fully_paid and not order.is_cod:
            w.append(f"{order.order_number or 'Order'}: balance due ₹{order.balance_due:,.0f}")
        if getattr(order, "awaiting_payment_verification", False):
            w.append(f"{order.order_number or 'Order'}: payment not yet verified")
        return w

    # --------------------------------------------------- consolidation

    async def _consolidate(self, order_ids: List[UUID]) -> Dict[str, Any]:
        """
        Group selected orders into one shippable shipment.

        Returns the eligible same-group orders (anchored on the first eligible
        selection), the excluded ones with reasons, and the resolved brand/pickup.
        """
        orders = await self._load_orders(order_ids)
        if not orders:
            return {"ok": False, "blocking_reason": "No orders found", "group": [], "excluded": []}

        excluded: List[Tuple[Order, List[str]]] = []
        eligible: List[Order] = []
        for o in orders:
            reasons = self._eligibility(o)
            if reasons:
                excluded.append((o, reasons))
            else:
                eligible.append(o)

        if not eligible:
            return {
                "ok": False,
                "blocking_reason": "None of the selected orders are eligible to ship",
                "group": [],
                "excluded": excluded,
            }

        anchor = eligible[0]
        anchor_key = group_key(anchor)
        group: List[Order] = []
        for o in eligible:
            if group_key(o) == anchor_key:
                group.append(o)
            else:
                excluded.append((o, ["Different shipping address, brand, or payment than the first order"]))

        brand = anchor.brand
        pickup_nickname = brand.shiprocket_pickup_location if brand else None
        blocking_reason = None
        if not brand:
            blocking_reason = "Order has no brand"
        elif not pickup_nickname:
            blocking_reason = f"No Shiprocket pickup location configured for {brand.name}"

        # Non-blocking advisories across the group (e.g. balance still due).
        warnings: List[str] = []
        for o in group:
            for w in self._warnings(o):
                if w not in warnings:
                    warnings.append(w)

        return {
            "ok": blocking_reason is None,
            "blocking_reason": blocking_reason,
            "group": group,
            "excluded": excluded,
            "brand": brand,
            "payment_method": _payment_method(anchor),
            "pickup_nickname": pickup_nickname,
            "anchor": anchor,
            "warnings": warnings,
        }

    def _aggregate(self, group: List[Order], brand: Optional[Brand]) -> Dict[str, Any]:
        """Merge items + aggregate weight/subtotal for a group."""
        items: List[Dict[str, Any]] = []
        item_count = 0
        base_weight = (brand.default_weight_kg if brand and brand.default_weight_kg else DEFAULT_WEIGHT_KG)
        prepaid_total = Decimal("0")
        cod_total = Decimal("0")
        for o in group:
            items.extend(_sr_items_for(o))
            item_count += _order_units(o)
            prepaid_total += (o.amount or Decimal("0"))
            cod_total += o.balance_due
        # One packed parcel + a small increment per extra card (see constants).
        weight = base_weight + EXTRA_CARD_WEIGHT_KG * max(0, item_count - 1)
        return {
            "items": items,
            "item_count": item_count,
            "weight": weight,
            "prepaid_total": prepaid_total,
            "cod_total": cod_total,
        }

    async def preview_group(self, order_ids: List[UUID]) -> Dict[str, Any]:
        """Build a consolidation preview (no Shiprocket call)."""
        from app.schemas.shipment import (
            PreviewOrder,
            ShipmentItemPreview,
            ShipmentPreview,
            ShipToPreview,
        )

        c = await self._consolidate(order_ids)
        group: List[Order] = c["group"]
        excluded = c["excluded"]
        brand = c.get("brand")
        agg = self._aggregate(group, brand) if group else {
            "items": [], "item_count": 0, "weight": Decimal("0"),
            "prepaid_total": Decimal("0"), "cod_total": Decimal("0"),
        }
        anchor = c.get("anchor")
        payment_method = c.get("payment_method")
        sub_total = agg["cod_total"] if payment_method == "COD" else agg["prepaid_total"]

        def _po(o: Order, reasons: List[str]) -> PreviewOrder:
            return PreviewOrder(
                order_id=o.id,
                order_number=o.order_number,
                customer_name=_ship_name(o),
                amount=o.amount or Decimal("0"),
                item_count=_order_units(o),
                eligible=not reasons,
                reasons=reasons,
            )

        ship_to = ShipToPreview()
        if anchor:
            ship_to = ShipToPreview(
                name=_ship_name(anchor),
                phone=_ship_phone(anchor),
                address=anchor.shipping_address,
                city=anchor.shipping_city,
                state=anchor.shipping_state,
                pincode=anchor.shipping_pincode,
                landmark=anchor.shipping_landmark,
            )

        return ShipmentPreview(
            can_ship=bool(c["ok"] and group),
            blocking_reason=c.get("blocking_reason"),
            brand_id=brand.id if brand else None,
            brand_slug=brand.slug if brand else None,
            brand_name=brand.name if brand else None,
            payment_method=payment_method,
            pickup_location=c.get("pickup_nickname"),
            ship_to=ship_to,
            orders=[_po(o, []) for o in group],
            excluded=[_po(o, reasons) for (o, reasons) in excluded],
            items=[ShipmentItemPreview(name=i["name"], sku=i["sku"], units=i["units"], selling_price=Decimal(str(i["selling_price"]))) for i in agg["items"]],
            item_count=agg["item_count"],
            sub_total=sub_total,
            suggested_weight_kg=agg["weight"],
            weight_estimated=True,
            suggested_length_cm=DEFAULT_LENGTH_CM,
            suggested_breadth_cm=DEFAULT_BREADTH_CM,
            suggested_height_cm=DEFAULT_HEIGHT_CM,
            warnings=c.get("warnings", []),
        )

    # --------------------------------------------------- pickup resolve

    async def _resolve_pickup(self, nickname: str) -> Dict[str, Any]:
        """Resolve a pickup-location dict (with pin_code) by nickname, cached."""
        if nickname in _pickup_cache:
            return _pickup_cache[nickname]
        data = await shiprocket_client.list_pickup_locations()
        locs = (data.get("data") or {}).get("shipping_address") or []
        for loc in locs:
            nm = loc.get("pickup_location")
            if nm:
                _pickup_cache[nm] = loc
        pickup = _pickup_cache.get(nickname)
        if not pickup:
            raise ShiprocketConfigError(
                f"Pickup location '{nickname}' is not registered in Shiprocket"
            )
        return pickup

    # --------------------------------------------------- serviceability

    async def check_serviceability(
        self,
        order_ids: List[UUID],
        weight_kg: Optional[Decimal] = None,
        length_cm: Optional[Decimal] = None,
        breadth_cm: Optional[Decimal] = None,
        height_cm: Optional[Decimal] = None,
    ) -> Dict[str, Any]:
        from app.schemas.shipment import CourierOption, ServiceabilityResponse

        c = await self._consolidate(order_ids)
        if not (c["ok"] and c["group"]):
            raise ConsolidationError(c.get("blocking_reason") or "Selected orders cannot ship together")

        group = c["group"]
        brand = c["brand"]
        anchor = c["anchor"]
        agg = self._aggregate(group, brand)
        weight = float(weight_kg) if weight_kg else float(agg["weight"])
        cod = 1 if c["payment_method"] == "COD" else 0

        pickup = await self._resolve_pickup(c["pickup_nickname"])
        pickup_pin = str(pickup.get("pin_code") or "").strip()
        delivery_pin = (anchor.shipping_pincode or "").strip()
        if not pickup_pin or not delivery_pin:
            raise IncompleteAddressError("Missing pickup or delivery pincode")

        data = await shiprocket_client.check_serviceability(
            pickup_pincode=pickup_pin,
            delivery_pincode=delivery_pin,
            weight=weight,
            cod=cod,
            length=float(length_cm) if length_cm else None,
            breadth=float(breadth_cm) if breadth_cm else None,
            height=float(height_cm) if height_cm else None,
        )
        payload = data.get("data") or {}
        recommended_id = payload.get("recommended_courier_company_id") or payload.get("shiprocket_recommended_courier_id")
        couriers = []
        for cc in payload.get("available_courier_companies") or []:
            cid = cc.get("courier_company_id")
            couriers.append(
                CourierOption(
                    courier_company_id=cid,
                    courier_name=cc.get("courier_name") or "Courier",
                    rate=Decimal(str(cc.get("rate"))) if cc.get("rate") is not None else None,
                    estimated_delivery_days=str(cc.get("estimated_delivery_days")) if cc.get("estimated_delivery_days") is not None else None,
                    etd=str(cc.get("etd")) if cc.get("etd") else None,
                    cod=cc.get("cod"),
                    is_surface=cc.get("is_surface"),
                    rating=cc.get("rating"),
                    recommended=(cid == recommended_id),
                )
            )
        # Air-only per owner preference (faster delivery for premium cards). Fall
        # back to all couriers if no Air option is serviceable for the route (e.g.
        # remote pincodes that are Surface-only) so the agent is never left stuck.
        air = [c for c in couriers if not c.is_surface]
        couriers = air if air else couriers
        # Cheapest first (Shiprocket's "recommended" courier is often the priciest;
        # we keep the recommended flag for display but sort by rate to push the
        # cheapest serviceable courier to the top / default selection).
        couriers.sort(key=lambda x: x.rate if x.rate is not None else Decimal("999999"))
        return ServiceabilityResponse(couriers=couriers, recommended_courier_company_id=recommended_id)

    # --------------------------------------------------- create + fulfil

    async def _generate_shipment_number(self) -> str:
        now = datetime.utcnow()
        prefix = f"SHP-{now.strftime('%y%m')}-"
        res = await self.db.execute(
            select(func.max(Shipment.shipment_number)).where(Shipment.shipment_number.like(f"{prefix}%"))
        )
        mx = res.scalar_one_or_none()
        n = 1
        if mx:
            try:
                n = int(mx.split("-")[-1]) + 1
            except (ValueError, IndexError):
                n = 1
        return f"{prefix}{n:04d}"

    async def create_shipment(
        self,
        order_ids: List[UUID],
        weight_kg: Decimal,
        courier_id: Optional[int] = None,
        length_cm: Optional[Decimal] = None,
        breadth_cm: Optional[Decimal] = None,
        height_cm: Optional[Decimal] = None,
        idempotency_key: Optional[str] = None,
        agent_id: Optional[UUID] = None,
    ) -> Shipment:
        """Create a consolidated shipment and run create -> AWB -> label."""
        if weight_kg is None or weight_kg <= 0:
            raise ShipmentError("A positive parcel weight is required")

        # Idempotency: same key returns the existing shipment, never a 2nd SR order.
        if idempotency_key:
            existing = (
                await self.db.execute(
                    select(Shipment).where(Shipment.idempotency_key == idempotency_key)
                )
            ).scalar_one_or_none()
            if existing:
                return await self.get_shipment(existing.id)

        c = await self._consolidate(order_ids)
        if not (c["ok"] and c["group"]):
            raise ConsolidationError(c.get("blocking_reason") or "Selected orders cannot ship together")

        group: List[Order] = c["group"]
        brand: Brand = c["brand"]
        anchor: Order = c["anchor"]
        payment_method: str = c["payment_method"]
        agg = self._aggregate(group, brand)
        sub_total = agg["cod_total"] if payment_method == "COD" else agg["prepaid_total"]

        # Wallet preflight (AWB assignment debits the prepaid wallet).
        try:
            bal = await shiprocket_client.wallet_balance()
            balance = Decimal(str((bal.get("data") or {}).get("balance_amount") or "0"))
            if balance <= 0:
                raise WalletInsufficientError(
                    "Shiprocket wallet balance is ₹0 — top up before creating shipments"
                )
        except ShiprocketAPIError as e:
            logger.warning("Wallet preflight failed (continuing)", error=str(e))

        shipment = Shipment(
            shipment_number=await self._generate_shipment_number(),
            brand_id=brand.id,
            status=ShipmentStatus.DRAFT,
            payment_method=payment_method,
            ship_to_name=_ship_name(anchor),
            ship_to_phone=_ship_phone(anchor),
            ship_to_address=anchor.shipping_address,
            ship_to_city=anchor.shipping_city,
            ship_to_state=anchor.shipping_state,
            ship_to_pincode=anchor.shipping_pincode,
            ship_to_landmark=anchor.shipping_landmark,
            address_hash=address_hash(anchor),
            total_weight_kg=weight_kg,
            length_cm=length_cm or DEFAULT_LENGTH_CM,
            breadth_cm=breadth_cm or DEFAULT_BREADTH_CM,
            height_cm=height_cm or DEFAULT_HEIGHT_CM,
            sub_total=sub_total,
            item_count=agg["item_count"],
            courier_company_id=courier_id,  # requested courier (overwritten after AWB)
            pickup_location_nickname=c["pickup_nickname"],
            idempotency_key=idempotency_key,
            created_by_agent_id=agent_id,
        )
        self.db.add(shipment)
        await self.db.flush()  # assign shipment.id

        # Claim the orders (prevents a concurrent double-ship).
        for o in group:
            o.shipment_id = shipment.id
        await self.db.commit()
        await self.db.refresh(shipment)

        await self._fulfill(shipment)
        return await self.get_shipment(shipment.id)

    async def _fulfill(self, shipment: Shipment) -> None:
        """Resumable: create SR order -> assign AWB -> generate label."""
        # Load member orders for payload + mirroring.
        orders = (
            await self.db.execute(
                select(Order)
                .options(selectinload(Order.customer), selectinload(Order.items))
                .where(Order.shipment_id == shipment.id)
            )
        ).scalars().all()
        if not orders:
            raise ShipmentError("Shipment has no member orders")

        try:
            if not shipment.shiprocket_order_id:
                payload = self._build_sr_payload(shipment, list(orders))
                data = await shiprocket_client.create_order(payload)
                shipment.shiprocket_order_id = data.get("order_id")
                shipment.shiprocket_shipment_id = data.get("shipment_id")
                shipment.status = ShipmentStatus.SR_ORDER_CREATED
                shipment.last_error = None
                await self.db.commit()

            if not shipment.awb_code:
                awb_data = await shiprocket_client.assign_awb(
                    shipment.shiprocket_shipment_id, shipment.courier_company_id
                )
                d = (awb_data.get("response") or {}).get("data") or {}
                shipment.awb_code = d.get("awb_code")
                shipment.courier_company_id = d.get("courier_company_id") or shipment.courier_company_id
                shipment.courier_name = d.get("courier_name")
                if d.get("pickup_scheduled_date"):
                    shipment.pickup_scheduled_date = _parse_sr_datetime(d.get("pickup_scheduled_date"))
                shipment.status = ShipmentStatus.AWB_ASSIGNED
                shipment.last_error = None
                # Ops hub (flag shipment_sync): hub-live orders go to label_ready, not shipped; the rest as before.
                from app.services.ops.bridges import on_awb_assigned
                hub_ids = await on_awb_assigned(self.db, shipment, list(orders))
                self._mirror_shipped(shipment, [o for o in orders if o.id not in hub_ids])
                await self.db.commit()

            if not shipment.label_url:
                label_data = await shiprocket_client.generate_label([shipment.shiprocket_shipment_id])
                shipment.label_url = label_data.get("label_url")
                shipment.status = ShipmentStatus.LABEL_GENERATED
                shipment.last_error = None
                await self.db.commit()

            # Tell the customer (WhatsApp tracking link) — fire-and-forget, never blocks.
            await self._notify_tracking(shipment)

        except ShiprocketAPIError as e:
            shipment.status = ShipmentStatus.FAILED
            shipment.last_error = e.message
            await self.db.commit()
            logger.error(
                "Shipment fulfilment failed",
                shipment=shipment.shipment_number,
                error=e.message,
            )
            raise

    async def _notify_tracking(self, shipment: Shipment) -> None:
        """Enqueue the customer's WhatsApp tracking notification. Never raises into
        fulfilment; falls back to in-process if the queue is unavailable."""
        from app.core.config import settings

        if not settings.shipment_tracking_whatsapp_enabled or not shipment.awb_code:
            return
        try:
            from app.queue.client import enqueue
            await enqueue("send_shipment_tracking_task", str(shipment.id), _job_id=f"tracking:{shipment.id}")
        except Exception as e:
            logger.warning("Enqueue tracking notify failed; sending in-process",
                           shipment=shipment.shipment_number, error=str(e))
            try:
                from app.queue.tasks import send_shipment_tracking_task
                await send_shipment_tracking_task(None, str(shipment.id))
            except Exception as e2:
                logger.warning("In-process tracking notify failed",
                               shipment=shipment.shipment_number, error=str(e2))

    def _build_sr_payload(self, shipment: Shipment, orders: List[Order]) -> Dict[str, Any]:
        items: List[Dict[str, Any]] = []
        for o in orders:
            items.extend(_sr_items_for(o))
        first = orders[0]
        email = (first.customer.email if first.customer else None) or FALLBACK_EMAIL
        now = datetime.utcnow()
        return {
            # Shiprocket dedupes by order_id FOREVER (even across cancelled orders),
            # so this reference must be globally unique per shipment — not just the
            # human number (which can recur). Append this shipment's UUID fragment:
            # unique for every new shipment, yet stable across retries of the same one.
            "order_id": f"{shipment.shipment_number}-{shipment.id.hex[:8]}",
            "order_date": now.strftime("%Y-%m-%d %H:%M"),
            "pickup_location": shipment.pickup_location_nickname,
            "billing_customer_name": shipment.ship_to_name,
            "billing_last_name": "",
            "billing_address": shipment.ship_to_address,
            "billing_address_2": shipment.ship_to_landmark or "",
            "billing_city": shipment.ship_to_city,
            "billing_pincode": shipment.ship_to_pincode,
            "billing_state": shipment.ship_to_state,
            "billing_country": "India",
            "billing_email": email,
            "billing_phone": shipment.ship_to_phone,
            "shipping_is_billing": True,
            "order_items": items,
            "payment_method": shipment.payment_method,
            "shipping_charges": 0,
            "giftwrap_charges": 0,
            "transaction_charges": 0,
            "total_discount": 0,
            "sub_total": float(shipment.sub_total or 0),
            "length": float(shipment.length_cm or DEFAULT_LENGTH_CM),
            "breadth": float(shipment.breadth_cm or DEFAULT_BREADTH_CM),
            "height": float(shipment.height_cm or DEFAULT_HEIGHT_CM),
            "weight": float(shipment.total_weight_kg or DEFAULT_WEIGHT_KG),
            # Decline Shiprocket "Secure Shipment"/insurance — the per-order fee
            # isn't worth it at our ~1/100 loss rate (also disable account-level
            # auto-protection in the panel). Saves the protection charge per order.
            "is_insurance_opt": False,
        }

    def _mirror_shipped(self, shipment: Shipment, orders: List[Order]) -> None:
        """Mirror shipment identifiers onto each member order + mark SHIPPED."""
        now = datetime.utcnow()
        for o in orders:
            o.shiprocket_order_id = shipment.shiprocket_order_id
            o.shiprocket_shipment_id = shipment.shiprocket_shipment_id
            o.tracking_number = shipment.awb_code
            o.courier = shipment.courier_name
            o.status = OrderStatus.SHIPPED
            o.shipped_at = now
            o.updated_at = now

    async def retry_shipment(self, shipment_id: UUID) -> Shipment:
        """Resume a FAILED/partial shipment from its last successful step."""
        shipment = (
            await self.db.execute(select(Shipment).where(Shipment.id == shipment_id))
        ).scalar_one_or_none()
        if not shipment:
            raise ShipmentError("Shipment not found")
        if shipment.provider == "dtdc":
            raise ShipmentError("Use the DTDC booking controls for this shipment")
        if shipment.status in (ShipmentStatus.CANCELLED, ShipmentStatus.DELIVERED):
            raise ShipmentError(f"Cannot retry a {shipment.status.value} shipment")
        await self._fulfill(shipment)
        return await self.get_shipment(shipment_id)

    # --------------------------------------------------- pickup / docs

    async def schedule_pickup(self, shipment_id: UUID) -> Shipment:
        shipment = (
            await self.db.execute(select(Shipment).where(Shipment.id == shipment_id))
        ).scalar_one_or_none()
        if not shipment:
            raise ShipmentError("Shipment not found")
        if shipment.provider == "dtdc":
            raise ShipmentError("Use the DTDC booking controls for this shipment")
        if not shipment.shiprocket_shipment_id:
            raise ShipmentError("Shipment has no Shiprocket shipment id yet")
        data = await shiprocket_client.generate_pickup([shipment.shiprocket_shipment_id])
        resp = data.get("response") or {}
        if resp.get("pickup_token_number"):
            shipment.pickup_token_number = str(resp.get("pickup_token_number"))
        if resp.get("pickup_scheduled_date"):
            shipment.pickup_scheduled_date = _parse_sr_datetime(resp.get("pickup_scheduled_date"))
        if shipment.status == ShipmentStatus.LABEL_GENERATED:
            shipment.status = ShipmentStatus.PICKUP_SCHEDULED
        await self.db.commit()
        return await self.get_shipment(shipment_id)

    async def generate_documents(
        self, shipment_id: UUID, manifest: bool = False, invoice: bool = False, label: bool = False
    ) -> Shipment:
        shipment = (
            await self.db.execute(select(Shipment).where(Shipment.id == shipment_id))
        ).scalar_one_or_none()
        if not shipment:
            raise ShipmentError("Shipment not found")
        if shipment.provider == "dtdc":
            raise ShipmentError("Use the DTDC booking controls for this shipment")
        sid = shipment.shiprocket_shipment_id
        if label and sid:
            d = await shiprocket_client.generate_label([sid])
            shipment.label_url = d.get("label_url") or shipment.label_url
        if manifest and sid:
            d = await shiprocket_client.generate_manifest([sid])
            shipment.manifest_url = d.get("manifest_url") or shipment.manifest_url
        if invoice and shipment.shiprocket_order_id:
            d = await shiprocket_client.print_invoice([shipment.shiprocket_order_id])
            shipment.invoice_url = d.get("invoice_url") or shipment.invoice_url
        await self.db.commit()
        return await self.get_shipment(shipment_id)

    async def cancel_shipment(self, shipment_id: UUID) -> Shipment:
        """Cancel in Shiprocket, unlink member orders, revert their mirrors."""
        shipment = (
            await self.db.execute(
                select(Shipment).options(selectinload(Shipment.orders)).where(Shipment.id == shipment_id)
            )
        ).scalar_one_or_none()
        if not shipment:
            raise ShipmentError("Shipment not found")
        if shipment.provider == "dtdc":
            raise ShipmentError("Use the DTDC booking controls for this shipment")
        if shipment.status == ShipmentStatus.CANCELLED:
            return await self.get_shipment(shipment_id)

        if shipment.shiprocket_order_id:
            await shiprocket_client.cancel_order([shipment.shiprocket_order_id])

        now = datetime.utcnow()
        for o in shipment.orders:
            o.shipment_id = None
            o.tracking_number = None
            o.courier = None
            o.shiprocket_order_id = None
            o.shiprocket_shipment_id = None
            o.shipped_at = None
            if o.status == OrderStatus.SHIPPED:
                o.status = OrderStatus.CONFIRMED
            o.updated_at = now

        shipment.status = ShipmentStatus.CANCELLED
        await self.db.commit()
        return await self.get_shipment(shipment_id)

    # --------------------------------------------------- tracking sync

    async def apply_tracking_update(self, payload: Dict[str, Any]) -> Optional[Shipment]:
        """Apply a Shiprocket tracking event (webhook or poll) to a shipment."""
        awb = str(payload.get("awb") or "").strip()
        sr_order_id = payload.get("sr_order_id")
        status_id = payload.get("shipment_status_id") or payload.get("current_status_id")

        shipment = None
        if awb:
            shipment = (
                await self.db.execute(
                    select(Shipment).options(selectinload(Shipment.orders)).where(Shipment.awb_code == awb)
                )
            ).scalar_one_or_none()
        if shipment is None and sr_order_id:
            shipment = (
                await self.db.execute(
                    select(Shipment).options(selectinload(Shipment.orders)).where(
                        Shipment.shiprocket_order_id == int(sr_order_id)
                    )
                )
            ).scalar_one_or_none()
        if shipment is None:
            logger.warning("Tracking update for unknown shipment", awb=awb, sr_order_id=sr_order_id)
            return None

        try:
            status_id_int = int(status_id) if status_id is not None else None
        except (ValueError, TypeError):
            status_id_int = None

        new_status, order_status, flag = _map_sr_status(status_id_int)
        now = datetime.utcnow()
        if status_id_int is not None:
            shipment.sr_status_id = status_id_int
        shipment.sr_status_label = payload.get("shipment_status") or payload.get("current_status") or shipment.sr_status_label
        if payload.get("scans"):
            shipment.tracking_events = payload.get("scans")
        if payload.get("etd"):
            shipment.edd = _parse_sr_date(payload.get("etd"))
        shipment.last_tracked_at = now
        if new_status is not None:
            shipment.status = new_status

        # Prefer the courier's own scan time so a late poll or a backfill does not
        # record historical deliveries as "now" and destroy delivery analytics.
        event_at = _scan_event_time(payload.get("scans") or shipment.tracking_events, status_id_int) or now
        for o in shipment.orders:
            if order_status is not None:
                o.status = order_status
                if order_status == OrderStatus.DELIVERED:
                    o.delivered_at = event_at
                elif order_status == OrderStatus.SHIPPED and not o.shipped_at:
                    o.shipped_at = event_at
            if flag:
                o.flagged_for_review = True
            o.updated_at = now

        await self.db.commit()
        logger.info(
            "Tracking applied",
            shipment=shipment.shipment_number,
            sr_status_id=status_id_int,
            new_status=new_status.value if new_status else None,
        )
        return shipment

    # --------------------------------------------------- queries

    async def get_shipment(self, shipment_id: UUID) -> Optional[Shipment]:
        return (
            await self.db.execute(
                select(Shipment)
                .options(
                    selectinload(Shipment.brand),
                    selectinload(Shipment.orders).selectinload(Order.customer),
                )
                .where(Shipment.id == shipment_id)
            )
        ).scalar_one_or_none()

    async def list_shipments(
        self,
        brand_id: Optional[UUID] = None,
        status: Optional[ShipmentStatus] = None,
        limit: int = 100,
    ) -> List[Shipment]:
        query = select(Shipment).options(
            selectinload(Shipment.brand),
            selectinload(Shipment.orders).selectinload(Order.customer),
        )
        if brand_id:
            query = query.where(Shipment.brand_id == brand_id)
        if status:
            query = query.where(Shipment.status == status)
        query = query.order_by(Shipment.created_at.desc()).limit(limit)
        return list((await self.db.execute(query)).scalars().all())

    async def shipment_stats(self, brand_id: Optional[UUID] = None) -> Dict[str, Any]:
        """Aggregate KPIs for the Logistics cockpit (counts, exceptions, in-flight
        value, 30-day delivery performance). Lightweight aggregate queries only.

        Delivery time uses `updated_at` as the delivery moment for delivered
        shipments — a shipment is terminal at delivery (polling/webhook stop
        touching it), so updated_at is effectively the delivery timestamp.
        """
        now = datetime.now(timezone.utc)
        since_30d = now - timedelta(days=30)
        overdue_cutoff = now - timedelta(hours=24)
        stale_cutoff = now - timedelta(days=5)
        today = now.date()

        def scoped(q):
            return q.where(Shipment.brand_id == brand_id) if brand_id else q

        async def count(*conditions) -> int:
            q = scoped(select(func.count()).select_from(Shipment))
            for c in conditions:
                q = q.where(c)
            return int((await self.db.execute(q)).scalar() or 0)

        # Counts by status
        rows = (
            await self.db.execute(scoped(select(Shipment.status, func.count()).group_by(Shipment.status)))
        ).all()
        counts_by_status = {
            (s.value if hasattr(s, "value") else str(s)): int(c) for s, c in rows
        }

        in_flight_statuses = [
            ShipmentStatus.AWB_ASSIGNED,
            ShipmentStatus.LABEL_GENERATED,
            ShipmentStatus.PICKUP_SCHEDULED,
            ShipmentStatus.IN_TRANSIT,
            ShipmentStatus.OUT_FOR_DELIVERY,
        ]
        in_flight_value = (
            await self.db.execute(
                scoped(
                    select(func.coalesce(func.sum(Shipment.sub_total), 0)).where(
                        Shipment.status.in_(in_flight_statuses)
                    )
                )
            )
        ).scalar() or Decimal("0")

        # Exceptions (the "needs attention" signal)
        failed = await count(Shipment.status == ShipmentStatus.FAILED)
        rto = await count(Shipment.status == ShipmentStatus.RTO)
        pickup_overdue = await count(
            Shipment.status.in_([ShipmentStatus.AWB_ASSIGNED, ShipmentStatus.LABEL_GENERATED]),
            Shipment.pickup_token_number.is_(None),
            Shipment.created_at < overdue_cutoff,
        )
        in_transit_stale = await count(
            Shipment.status == ShipmentStatus.IN_TRANSIT,
            or_(
                and_(Shipment.edd.isnot(None), Shipment.edd < today),
                func.coalesce(Shipment.last_tracked_at, Shipment.created_at) < stale_cutoff,
            ),
        )

        # 30-day delivery performance
        delivered_30d = await count(
            Shipment.status == ShipmentStatus.DELIVERED, Shipment.updated_at >= since_30d
        )
        avg_delivery_days: Optional[float] = None
        on_time_pct: Optional[float] = None
        if delivered_30d:
            avg_secs = (
                await self.db.execute(
                    scoped(
                        select(func.avg(func.extract("epoch", Shipment.updated_at - Shipment.created_at))).where(
                            Shipment.status == ShipmentStatus.DELIVERED,
                            Shipment.updated_at >= since_30d,
                        )
                    )
                )
            ).scalar()
            if avg_secs is not None:
                avg_delivery_days = round(float(avg_secs) / 86400.0, 1)

            with_edd = await count(
                Shipment.status == ShipmentStatus.DELIVERED,
                Shipment.updated_at >= since_30d,
                Shipment.edd.isnot(None),
            )
            if with_edd:
                on_time = await count(
                    Shipment.status == ShipmentStatus.DELIVERED,
                    Shipment.updated_at >= since_30d,
                    Shipment.edd.isnot(None),
                    cast(Shipment.updated_at, Date) <= Shipment.edd,
                )
                on_time_pct = round(100.0 * on_time / with_edd)

        rto_30d = await count(Shipment.status == ShipmentStatus.RTO, Shipment.updated_at >= since_30d)
        denom = delivered_30d + rto_30d
        rto_rate_pct = round(100.0 * rto_30d / denom) if denom else None

        return {
            "counts_by_status": counts_by_status,
            "exceptions": {
                "failed": failed,
                "rto": rto,
                "pickup_overdue": pickup_overdue,
                "in_transit_stale": in_transit_stale,
            },
            "in_flight_value": in_flight_value,
            "delivery_perf": {
                "delivered_30d": delivered_30d,
                "avg_delivery_days": avg_delivery_days,
                "on_time_pct": on_time_pct,
                "rto_rate_pct": rto_rate_pct,
            },
        }

    async def non_terminal_shipments_to_poll(self, limit: int = 100) -> List[Shipment]:
        """Shipments with an AWB that are not yet delivered/cancelled (for polling)."""
        query = (
            select(Shipment)
            .where(
                Shipment.awb_code.isnot(None),
                Shipment.provider == "shiprocket",
                Shipment.status.notin_([ShipmentStatus.DELIVERED, ShipmentStatus.CANCELLED]),
            )
            .order_by(Shipment.last_tracked_at.asc().nulls_first())
            .limit(limit)
        )
        return list((await self.db.execute(query)).scalars().all())

    async def get_ready_to_ship_groups(
        self, brand_id: Optional[UUID] = None, dashboard_only: bool = True
    ) -> Dict[str, Any]:
        """Auto-group eligible un-shipped orders into suggested shippable bundles.

        dashboard_only (default): only orders created from the dashboard Orders page
        (source=dashboard) — the ones staff actively manage here. Pass False to also
        include website/WhatsApp/Instagram orders.
        """
        from app.models.order import OrderSource
        from app.schemas.shipment import ReadyToShipGroup, ReadyToShipResponse, ShipToPreview

        query = (
            select(Order)
            .options(selectinload(Order.customer), selectinload(Order.brand), selectinload(Order.items))
            .where(
                Order.shipment_id.is_(None),
                Order.status.notin_(list(INELIGIBLE_STATUSES)),
                Order.brand_id.isnot(None),
                Order.shipping_address.isnot(None),
                Order.shipping_pincode.isnot(None),
            )
        )
        if dashboard_only:
            query = query.where(Order.source == OrderSource.DASHBOARD)
        if brand_id:
            query = query.where(Order.brand_id == brand_id)
        orders = list((await self.db.execute(query)).scalars().all())

        groups: Dict[Tuple, List[Order]] = {}
        for o in orders:
            if self._eligibility(o):  # skip unpaid / awaiting verification / etc.
                continue
            groups.setdefault(group_key(o), []).append(o)

        out: List[ReadyToShipGroup] = []
        total_orders = 0
        for key, items in groups.items():
            anchor = items[0]
            brand = anchor.brand
            total_orders += len(items)
            out.append(
                ReadyToShipGroup(
                    group_key=key[2],
                    brand_id=brand.id,
                    brand_slug=brand.slug if brand else None,
                    brand_name=brand.name if brand else None,
                    payment_method=key[1],
                    ship_to=ShipToPreview(
                        name=_ship_name(anchor),
                        phone=_ship_phone(anchor),
                        address=anchor.shipping_address,
                        city=anchor.shipping_city,
                        state=anchor.shipping_state,
                        pincode=anchor.shipping_pincode,
                        landmark=anchor.shipping_landmark,
                    ),
                    order_ids=[o.id for o in items],
                    order_numbers=[o.order_number for o in items if o.order_number],
                    customer_name=_ship_name(anchor),
                    order_count=len(items),
                    total_amount=sum((o.amount or Decimal("0")) for o in items),
                )
            )
        out.sort(key=lambda g: g.order_count, reverse=True)
        return ReadyToShipResponse(groups=out, total_groups=len(out), total_orders=total_orders)

    async def wallet(self) -> Dict[str, Any]:
        from app.schemas.shipment import WalletResponse

        data = await shiprocket_client.wallet_balance()
        balance = Decimal(str((data.get("data") or {}).get("balance_amount") or "0"))
        return WalletResponse(balance_amount=balance, low_balance=balance < Decimal("500"))


# ============ SR status mapping ============

def _map_sr_status(
    status_id: Optional[int],
) -> Tuple[Optional[ShipmentStatus], Optional[OrderStatus], bool]:
    """
    Map a Shiprocket shipment_status_id to (ShipmentStatus, projected OrderStatus,
    flag_for_review). None means "leave unchanged".
    """
    if status_id is None:
        return (None, None, False)

    # Delivered
    if status_id in (7, 26, 43):
        return (ShipmentStatus.DELIVERED, OrderStatus.DELIVERED, False)
    if status_id == 23:  # Partial delivered
        return (ShipmentStatus.DELIVERED, OrderStatus.DELIVERED, True)
    # Out for delivery
    if status_id == 17:
        return (ShipmentStatus.OUT_FOR_DELIVERY, OrderStatus.SHIPPED, False)
    # In transit / picked up / reached / overseas
    if status_id in (6, 18, 38, 42, 48, 49, 50, 51, 54, 55, 56, 57):
        return (ShipmentStatus.IN_TRANSIT, OrderStatus.SHIPPED, False)
    if status_id == 21:  # Undelivered
        return (ShipmentStatus.IN_TRANSIT, OrderStatus.SHIPPED, True)
    # Pickup scheduled / manifest / box packing
    if status_id in (3, 4, 5, 15, 52, 59):
        return (ShipmentStatus.PICKUP_SCHEDULED, OrderStatus.SHIPPED, False)
    # Label generated
    if status_id == 2:
        return (ShipmentStatus.LABEL_GENERATED, OrderStatus.SHIPPED, False)
    # AWB assigned
    if status_id == 1:
        return (ShipmentStatus.AWB_ASSIGNED, OrderStatus.SHIPPED, False)
    # RTO
    if status_id in (9, 10, 14, 40, 41, 46):
        return (ShipmentStatus.RTO, None, True)
    # Cancelled
    if status_id in (8, 45):
        return (ShipmentStatus.CANCELLED, None, False)
    # Pickup error / exception
    if status_id in (13, 20):
        return (ShipmentStatus.FAILED, None, True)
    # Lost / damaged / destroyed / disposed / QC failed
    if status_id in (12, 24, 25, 44, 47):
        return (ShipmentStatus.FAILED, None, True)
    # Pending / cancel-requested / delayed / misrouted etc. — log only
    return (None, None, False)


def _parse_sr_datetime(value: Any) -> Optional[datetime]:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value), fmt)
        except ValueError:
            continue
    return None


def _scan_event_time(scans, status_id):
    """Return the courier's own timestamp for a status, not our processing time.

    Shiprocket scans carry `date`/`event_time` plus `sr-status`. Prefer the scan
    matching the status being applied; otherwise fall back to the latest
    parseable scan. Returning None lets the caller keep its previous behaviour.
    """
    if not isinstance(scans, list):
        return None
    matched = []
    parsed = []
    for scan in scans:
        if not isinstance(scan, dict):
            continue
        when = _parse_sr_datetime(scan.get("date") or scan.get("event_time"))
        if when is None:
            continue
        parsed.append(when)
        if status_id is not None:
            try:
                if int(scan.get("sr-status")) == int(status_id):
                    matched.append(when)
            except (TypeError, ValueError):
                continue
    if matched:
        return max(matched)
    return max(parsed) if parsed else None


def _parse_sr_date(value: Any):
    dt = _parse_sr_datetime(value)
    return dt.date() if dt else None
