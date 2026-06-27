"""
Backfill: link EXISTING Shiprocket shipments (created manually in the Shiprocket
panel before this dashboard integration) to their dashboard Orders, so they show
their shipment + live tracking here.

Shiprocket masks customer phone in the API (account PII setting), so we match on
the fields it DOES expose:
  1) EXACT: a dashboard order whose tracking_number already == the SR AWB
  2) NAME + EXACT PINCODE: dashboard orders at the same pincode, ranked by name
     similarity. A match needs a strong name score; ties/weak names -> REVIEW.
Reverse-pickup / workshop entries (the old website "pickup" flow) are skipped.

Only high-confidence matches are linked; the rest are reported for manual review.
Idempotent: skips SR orders already linked (AWB / SR id) or created by us (SHP-*),
and dashboard orders already on a shipment.

DRY-RUN by default; pass --apply to write.
  docker exec -it carboncraft_backend python scripts/backfill_shiprocket_shipments.py
  docker exec -it carboncraft_backend python scripts/backfill_shiprocket_shipments.py --apply
"""
import argparse
import asyncio
import re
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.database import async_session_maker
from app.integrations.shiprocket_client import shiprocket_client
from app.models.order import Order, OrderStatus
from app.models.shipment import Shipment, ShipmentStatus
from app.services.shipment_service import (
    ShipmentService,
    _map_sr_status,
    _parse_sr_datetime,
    address_hash,
)

STRONG = 0.85          # name score for a confident match among several at a pincode
SINGLE_OK = 0.70       # name score when there is exactly ONE order at that pincode
WORKSHOP_HINTS = ("workshop", "carboncraft work")


def status_from_label(label, has_awb=True, delivered_date=None):
    """
    Derive (ShipmentStatus, projected OrderStatus, flag) from Shiprocket's text
    status label. The order-LIST endpoint's numeric status_code uses a DIFFERENT
    scheme than shipment_status_id, so the label is the reliable signal for import.
    (Live updates still come via the webhook/poll, which use shipment_status_id.)
    """
    L = (label or "").upper()
    if "RTO" in L:
        return (ShipmentStatus.RTO, None, True)
    if "DELIVERED" in L:
        return (ShipmentStatus.DELIVERED, OrderStatus.DELIVERED, False)
    if "CANCEL" in L:
        return (ShipmentStatus.CANCELLED, None, False)
    if "OUT FOR DELIVERY" in L:
        return (ShipmentStatus.OUT_FOR_DELIVERY, OrderStatus.SHIPPED, False)
    if any(k in L for k in ("LOST", "DAMAGED", "DESTROYED", "QC FAIL")):
        return (ShipmentStatus.FAILED, None, True)
    if any(k in L for k in ("IN TRANSIT", "IN-TRANSIT", "PICKED UP", "SHIPPED",
                            "DESTINATION", "EN-ROUTE", "EN ROUTE", "REACHED",
                            "HANDOVER", "FLIGHT", "CONNECT")):
        return (ShipmentStatus.IN_TRANSIT, OrderStatus.SHIPPED, False)
    if any(k in L for k in ("PICKUP", "MANIFEST", "AWB", "LABEL", "BOX PACK")):
        return (ShipmentStatus.PICKUP_SCHEDULED, OrderStatus.SHIPPED, False)
    if delivered_date:
        return (ShipmentStatus.DELIVERED, OrderStatus.DELIVERED, False)
    if has_awb:
        return (ShipmentStatus.AWB_ASSIGNED, OrderStatus.SHIPPED, False)
    return (ShipmentStatus.SR_ORDER_CREATED, None, False)


def name_ratio(a, b):
    return SequenceMatcher(None, (a or "").lower().strip(), (b or "").lower().strip()).ratio()


def valid_pin(p):
    return bool(re.fullmatch(r"[1-9]\d{5}", (p or "").strip()))


def sr_awb(o):
    if o.get("last_mile_awb"):
        return str(o["last_mile_awb"]).strip()
    for s in (o.get("shipments") or []):
        a = s.get("awb") or s.get("awb_code")
        if a:
            return str(a).strip()
    return None


def cand_name(c):
    return c.shipping_name or (c.customer.name if c.customer else "") or ""


async def fetch_all_sr_orders():
    out, page = [], 1
    while True:
        data = await shiprocket_client._request("GET", "/orders", params={"page": page, "per_page": 50})
        rows = data.get("data") or []
        out.extend(rows)
        pag = (data.get("meta") or {}).get("pagination") or {}
        if page >= (pag.get("total_pages") or 1) or not rows:
            break
        page += 1
    return out


async def refix_imported_statuses():
    """Re-derive status (from the reliable text label) for already-imported
    shipments — those created by the backfill have no created_by_agent_id."""
    async with async_session_maker() as db:
        shps = (
            await db.execute(
                select(Shipment).options(selectinload(Shipment.orders)).where(
                    Shipment.created_by_agent_id.is_(None)
                )
            )
        ).scalars().all()
        n = 0
        for s in shps:
            new_s, order_status, flag = status_from_label(s.sr_status_label, bool(s.awb_code), None)
            s.status = new_s
            for o in s.orders:
                if order_status == OrderStatus.DELIVERED:
                    o.status = OrderStatus.DELIVERED
                elif order_status == OrderStatus.SHIPPED and o.status != OrderStatus.DELIVERED:
                    o.status = OrderStatus.SHIPPED
                if flag:
                    o.flagged_for_review = True
            n += 1
        await db.commit()
        print(f"Refixed status on {n} imported shipments.")


async def main(apply: bool):
    async with async_session_maker() as db:
        orders = (
            await db.execute(
                select(Order).options(selectinload(Order.customer), selectinload(Order.brand))
            )
        ).scalars().all()

        by_pincode, by_awb = {}, {}
        for o in orders:
            if o.shipment_id is None and valid_pin(o.shipping_pincode):
                by_pincode.setdefault(o.shipping_pincode.strip(), []).append(o)
            if o.tracking_number:
                by_awb[str(o.tracking_number).strip()] = o

        existing = (await db.execute(select(Shipment.awb_code, Shipment.shiprocket_order_id))).all()
        linked_awbs = {a for (a, _) in existing if a}
        linked_sr_ids = {i for (_, i) in existing if i}

        sr_orders = await fetch_all_sr_orders()
        stats = dict(total=len(sr_orders), no_awb=0, ours=0, already_linked=0, reverse_pickup=0,
                     no_match=0, review=0, matched=0, applied=0)
        matches, review = [], []
        svc = ShipmentService(db)
        claimed = set()

        for o in sr_orders:
            awb = sr_awb(o)
            coid = o.get("channel_order_id") or ""
            nm = o.get("customer_name") or ""
            pin = str(o.get("customer_pincode") or "").strip()
            if not awb:
                stats["no_awb"] += 1; continue
            if coid.startswith("SHP-"):
                stats["ours"] += 1; continue
            if awb in linked_awbs or o.get("id") in linked_sr_ids:
                stats["already_linked"] += 1; continue
            if any(h in nm.lower() for h in WORKSHOP_HINTS) or str(o.get("order_tag", "")).lower() == "pickup":
                stats["reverse_pickup"] += 1; continue

            cand, how = None, ""
            if awb in by_awb and by_awb[awb].shipment_id is None and by_awb[awb].id not in claimed:
                cand, how = by_awb[awb], "awb"
            else:
                cands = [c for c in by_pincode.get(pin, []) if c.shipment_id is None and c.id not in claimed] if valid_pin(pin) else []
                if not cands:
                    stats["no_match"] += 1
                    review.append(("NO MATCH (no order at this pincode)", o, None)); continue
                ranked = sorted(cands, key=lambda c: name_ratio(nm, cand_name(c)), reverse=True)
                top = name_ratio(nm, cand_name(ranked[0]))
                second = name_ratio(nm, cand_name(ranked[1])) if len(ranked) > 1 else 0.0
                if top >= STRONG and (len(ranked) == 1 or top - second > 0.10):
                    cand, how = ranked[0], f"pincode+name {top:.0%}"
                elif len(ranked) == 1 and top >= SINGLE_OK:
                    cand, how = ranked[0], f"pincode+name {top:.0%} (sole at pin)"
                else:
                    stats["review"] += 1
                    review.append((f"REVIEW (best name {top:.0%}, {len(cands)} at pin)", o,
                                   [f"{c.order_number}:{cand_name(c)}" for c in ranked[:4]])); continue

            claimed.add(cand.id)
            stats["matched"] += 1
            matches.append((o, cand, awb, how))

        # ---- Report ----
        print("=" * 80)
        print(f"Shiprocket orders: {stats['total']}")
        print(f"  skipped: no_awb={stats['no_awb']} ours(SHP-)={stats['ours']} "
              f"already_linked={stats['already_linked']} reverse_pickup={stats['reverse_pickup']}")
        print(f"  >>> HIGH-CONFIDENCE MATCHES: {stats['matched']}")
        print(f"  needs review: no_match={stats['no_match']} weak/ambiguous={stats['review']}")
        print("=" * 80)
        print("\nMATCHES (linked with --apply):  AWB | SR name / pincode -> dashboard order")
        for (o, cand, awb, how) in matches:
            print(f"  {awb:>16} | {(o.get('customer_name') or '')[:20]:20} {pin_str(o):6} -> "
                  f"{cand.order_number} ({cand_name(cand)[:18]}) [{cand.brand.slug if cand.brand else '-'}] {how}")
        if review:
            print("\nNEEDS MANUAL REVIEW (not linked):")
            for (reason, o, extra) in review:
                ex = f"  candidates={extra}" if extra else ""
                print(f"  [{reason}] {sr_awb(o)} | {(o.get('customer_name') or '')[:20]:20} {pin_str(o)}{ex}")

        if not apply:
            print("\nDRY-RUN — nothing written. Re-run with --apply to link the matches above.")
            return

        for (o, cand, awb, how) in matches:
            if cand.shipment_id is not None:
                continue
            shp_list = o.get("shipments") or []
            shp0 = shp_list[0] if shp_list else {}
            sc = o.get("status_code")
            sc_int = int(sc) if str(sc).isdigit() else None
            new_status, order_status, _flag = status_from_label(o.get("status"), True, o.get("delivered_date"))

            shp = Shipment(
                shipment_number=await svc._generate_shipment_number(),
                brand_id=cand.brand_id,
                status=new_status,
                payment_method="COD" if str(o.get("payment_method", "")).lower() == "cod" else "Prepaid",
                ship_to_name=o.get("customer_name"),
                ship_to_phone=(cand.customer.phone if cand.customer else None),  # real phone from our DB
                ship_to_address=o.get("customer_address"),
                ship_to_city=o.get("customer_city"),
                ship_to_state=o.get("customer_state"),
                ship_to_pincode=str(o.get("customer_pincode") or "") or None,
                address_hash=address_hash(cand),
                shiprocket_order_id=o.get("id"),
                shiprocket_shipment_id=shp0.get("id"),
                awb_code=awb,
                courier_company_id=shp0.get("courier_id"),
                courier_name=shp0.get("courier") or o.get("last_mile_courier_name"),
                pickup_location_nickname=o.get("pickup_location"),
                sr_status_id=sc_int,
                sr_status_label=o.get("status"),
                item_count=int(o.get("product_quantity") or 1),
            )
            db.add(shp)
            await db.flush()

            cand.shipment_id = shp.id
            cand.shiprocket_order_id = o.get("id")
            cand.shiprocket_shipment_id = shp0.get("id")
            cand.tracking_number = awb
            cand.courier = shp.courier_name
            if order_status:
                cand.status = order_status
            if o.get("delivered_date"):
                cand.delivered_at = _parse_sr_datetime(o.get("delivered_date"))
            if o.get("picked_up_date") and not cand.shipped_at:
                cand.shipped_at = _parse_sr_datetime(o.get("picked_up_date"))
            stats["applied"] += 1

        await db.commit()
        print(f"\nAPPLIED: linked {stats['applied']} shipments to dashboard orders.")


def pin_str(o):
    return str(o.get("customer_pincode") or "")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write the links (default is dry-run)")
    ap.add_argument("--refix", action="store_true", help="re-derive status of already-imported shipments from their label")
    args = ap.parse_args()
    if args.refix:
        asyncio.run(refix_imported_statuses())
    else:
        asyncio.run(main(args.apply))
