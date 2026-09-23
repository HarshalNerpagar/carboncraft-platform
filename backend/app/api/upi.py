"""Branded direct UPI collection. Public actions never certify or credit money."""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
import secrets
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_agent, require_admin, require_agent_or_admin
from app.core.database import get_db
from app.models import Agent, Brand, Order, Payment, PaymentMethod, PaymentType, TransactionStatus
from app.models.order import OrderStatus, PaymentStatus
from app.models.upi_request import UpiProfile, UpiRequest

admin_router = APIRouter(prefix="/admin/upi", tags=["Direct UPI"])
public_router = APIRouter(prefix="/api/v1/upi", tags=["Payment checkout"])
NO_CACHE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow"}


class ProfileInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    upi_id: str = Field(pattern=r"^[a-zA-Z0-9._-]{2,64}@[a-zA-Z0-9.-]{2,32}$", max_length=100)
    recipient_name: str = Field(min_length=2, max_length=100)
    account_type: Literal["personal", "merchant"]
    whatsapp_number: str = Field(pattern=r"^[1-9][0-9]{7,14}$")
    enabled: bool = False


class CreateInput(BaseModel):
    order_id: UUID
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


class VerifyInput(BaseModel):
    bank_reference: str = Field(pattern=r"^[0-9]{12}$", description="12-digit UPI reference checked in the receiving account")
    received_amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


def now():
    return datetime.now(timezone.utc)


def paid(order):
    return (order.advance_paid or Decimal(0)) + (order.balance_paid or Decimal(0))


def due(order):
    return max(Decimal(0), order.amount - paid(order))


def payable_order(order):
    return getattr(order, "currency", "INR") == "INR" and order.status not in (OrderStatus.CANCELLED, OrderStatus.REFUNDED) and order.payment_status != PaymentStatus.REFUNDED


def state(req, order, profile):
    if order.payment_status == PaymentStatus.REFUNDED or order.status == OrderStatus.REFUNDED:
        return "refunded"
    if req.status in ("confirmed", "cancelled"):
        return req.status
    if not payable_order(order):
        return "unavailable"
    # A change in confirmed balance invalidates the fixed amount on older links.
    if paid(order) != req.paid_at_creation or due(order) < req.amount:
        return "superseded"
    if req.status == "reported":
        return "reported"
    if req.expires_at <= now():
        return "expired"
    if not profile or not profile.enabled:
        return "unavailable"
    if profile.upi_id != req.upi_id or profile.recipient_name != req.recipient_name:
        return "superseded"
    return "open"


async def order_by_id(db, oid, lock=False):
    query = select(Order).where(Order.id == oid)
    if lock:
        query = query.with_for_update()
    order = (await db.execute(query)).scalar_one_or_none()
    if not order:
        raise HTTPException(404, "Order not found")
    return order


async def request_by_token(db, token, lock=False):
    if len(token) != 43:
        raise HTTPException(404, "Payment link not found")
    query = select(UpiRequest).where(UpiRequest.token == token)
    if lock:
        query = query.with_for_update()
    req = (await db.execute(query)).scalar_one_or_none()
    if not req:
        raise HTTPException(404, "Payment link not found")
    return req


def request_dict(req, order, profile):
    return {"id": str(req.id), "token": req.token, "amount": str(req.amount),
            "status": state(req, order, profile), "created_at": req.created_at,
            "expires_at": req.expires_at, "reported_at": req.reported_at,
            "verified_at": req.verified_at, "bank_reference": req.bank_reference,
            "recipient_name": req.recipient_name, "upi_id": req.upi_id}


@admin_router.get("/profiles/{brand_id}")
async def profile_get(brand_id: UUID, db: AsyncSession = Depends(get_db), agent: Agent = Depends(get_current_agent)):
    profile = await db.get(UpiProfile, brand_id)
    if not profile:
        return {"enabled": False, "configured": False}
    return {**{key: getattr(profile, key) for key in ProfileInput.model_fields}, "configured": True}


@admin_router.put("/profiles/{brand_id}")
async def profile_put(brand_id: UUID, data: ProfileInput, db: AsyncSession = Depends(get_db), agent: Agent = Depends(require_admin)):
    # Lock the brand too, serializing first-time profile creation.
    brand = (await db.execute(select(Brand).where(Brand.id == brand_id).with_for_update())).scalar_one_or_none()
    if not brand:
        raise HTTPException(404, "Brand not found")
    profile = await db.get(UpiProfile, brand_id)
    if not profile:
        profile = UpiProfile(brand_id=brand_id)
        db.add(profile)
    for key, value in data.model_dump().items():
        setattr(profile, key, value)
    profile.updated_by = agent.id
    await db.commit()
    return {"saved": True}


@admin_router.get("/requests")
async def requests_get(order_id: UUID, db: AsyncSession = Depends(get_db), agent: Agent = Depends(get_current_agent)):
    order = await order_by_id(db, order_id)
    profile = await db.get(UpiProfile, order.brand_id) if order.brand_id else None
    rows = (await db.execute(select(UpiRequest).where(UpiRequest.order_id == order_id).order_by(UpiRequest.created_at.desc()).limit(30))).scalars().all()
    return {"brand_id": str(order.brand_id) if order.brand_id else None, "balance": str(due(order)),
            "enabled": bool(profile and profile.enabled), "items": [request_dict(r, order, profile) for r in rows]}


async def reject_unverified_manual_advance(db, order_id):
    pending = (await db.execute(select(Payment.id).where(
        Payment.order_id == order_id, Payment.status == TransactionStatus.PENDING,
        Payment.method == PaymentMethod.UPI, Payment.razorpay_order_id.is_(None),
        Payment.razorpay_payment_id.is_(None), Payment.payment_link_id.is_(None)
    ).limit(1))).scalar_one_or_none()
    if pending:
        raise HTTPException(409, "An existing manual payment needs verification first. Review it before requesting or recording another payment")


@admin_router.post("/requests")
async def request_create(data: CreateInput, db: AsyncSession = Depends(get_db), agent: Agent = Depends(require_agent_or_admin)):
    order = await order_by_id(db, data.order_id, lock=True)
    if not payable_order(order) or data.amount > due(order):
        raise HTTPException(409, "Amount exceeds the current balance, or this order cannot accept payments")
    await reject_unverified_manual_advance(db, order.id)
    profile = await db.get(UpiProfile, order.brand_id) if order.brand_id else None
    if not profile or not profile.enabled:
        raise HTTPException(409, "An admin must configure and enable UPI payments for this brand first")
    active = (await db.execute(select(UpiRequest).where(UpiRequest.order_id == order.id, UpiRequest.status.in_(["open", "reported"])).with_for_update())).scalars().all()
    for req in active:
        effective = state(req, order, profile)
        if effective == "reported":
            raise HTTPException(409, "A customer has reported a payment. Review that request before creating another")
        if effective == "open" and req.amount == data.amount:
            return request_dict(req, order, profile)
        req.status = "cancelled"
    req = UpiRequest(token=secrets.token_urlsafe(32), order_id=order.id, amount=data.amount,
                     paid_at_creation=paid(order), upi_id=profile.upi_id, recipient_name=profile.recipient_name,
                     whatsapp_number=profile.whatsapp_number, created_by=agent.id,
                     expires_at=now()+timedelta(days=7), status="open")
    db.add(req)
    await db.commit()
    await db.refresh(req)
    return request_dict(req, order, profile)


@admin_router.post("/requests/{request_id}/cancel")
async def request_cancel(request_id: UUID, db: AsyncSession = Depends(get_db), agent: Agent = Depends(require_agent_or_admin)):
    req = await db.get(UpiRequest, request_id)
    if not req:
        raise HTTPException(404, "Request not found")
    await order_by_id(db, req.order_id, lock=True)
    await db.refresh(req, with_for_update=True)
    if req.status == "confirmed":
        raise HTTPException(409, "A confirmed payment cannot be cancelled here")
    req.status = "cancelled"
    await db.commit()
    return {"cancelled": True}


@admin_router.post("/requests/{request_id}/verify")
async def request_verify(request_id: UUID, data: VerifyInput, db: AsyncSession = Depends(get_db), agent: Agent = Depends(require_admin)):
    req = await db.get(UpiRequest, request_id)
    if not req:
        raise HTTPException(404, "Request not found")
    # Lock order before request throughout admin writes. Concurrent verification credits once.
    order = await order_by_id(db, req.order_id, lock=True)
    await db.refresh(req, with_for_update=True)
    if req.status == "confirmed":
        if req.bank_reference != data.bank_reference or req.amount != data.received_amount:
            raise HTTPException(409, "This request was already confirmed with different details")
        return {"confirmed": True}
    if req.status == "cancelled" or not payable_order(order):
        raise HTTPException(409, "This request cannot be confirmed")
    await reject_unverified_manual_advance(db, order.id)
    if data.received_amount != req.amount or req.amount > due(order):
        raise HTTPException(409, "Received amount must match the request and fit the current balance. Reconcile any difference first")
    duplicate = (await db.execute(select(Payment.id).where(or_(Payment.bank_reference == data.bank_reference, Payment.upi_id == data.bank_reference)).limit(1))).scalar_one_or_none()
    if duplicate:
        raise HTTPException(409, "This UPI reference is already recorded")
    payment = Payment(order_id=order.id, brand_id=order.brand_id, amount=req.amount,
                      currency="INR", payment_type=PaymentType.BALANCE if paid(order) else PaymentType.ADVANCE,
                      method=PaymentMethod.UPI, status=TransactionStatus.SUCCESS,
                      upi_id=req.upi_id, bank_reference=data.bank_reference,
                      verified_at=now(), verified_amount=req.amount,
                      notes=f"Direct UPI manually verified by {agent.id}; request {req.id}")
    db.add(payment)
    await db.flush()
    if paid(order):
        order.balance_paid = (order.balance_paid or Decimal(0)) + req.amount
    else:
        order.advance_paid = req.amount
    order.payment_status = PaymentStatus.FULLY_PAID if due(order) == 0 else PaymentStatus.ADVANCE_PAID
    order.verified_by_agent_id = agent.id
    # Do not clear unrelated pending proof/advance verification flags.
    if order.status == OrderStatus.PENDING:
        order.status = OrderStatus.CONFIRMED if order.card_details_submitted_at else OrderStatus.ADVANCE_RECEIVED
        if order.status == OrderStatus.CONFIRMED:
            order.confirmed_at = now()
    req.status, req.verified_at, req.verified_by = "confirmed", now(), agent.id
    req.bank_reference, req.payment_id = data.bank_reference, payment.id
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "This UPI reference is already recorded")
    return {"confirmed": True}


def upi_uri(req, order):
    return "upi://pay?" + urlencode({"pa": req.upi_id, "pn": req.recipient_name, "am": format(req.amount, ".2f"),
                                    "cu": "INR", "tn": f"{order.order_number} {str(req.id)[:8]}"})


async def public_data(db, token):
    req = await request_by_token(db, token)
    order = await order_by_id(db, req.order_id)
    profile = await db.get(UpiProfile, order.brand_id) if order.brand_id else None
    return req, order, profile


@public_router.get("/{token}")
async def checkout_get(token: str, response: Response, db: AsyncSession = Depends(get_db)):
    response.headers.update(NO_CACHE)
    req, order, profile = await public_data(db, token)
    brand = await db.get(Brand, order.brand_id)
    status = state(req, order, profile)
    message = f"Hi {brand.name}, I have paid ₹{req.amount:.2f} for order {order.order_number} (reference {str(req.id)[:8]}). I am attaching my payment screenshot for verification."
    return {"order_number": order.order_number, "brand_name": brand.name, "brand_slug": brand.slug, "amount": str(req.amount),
            "order_total": str(order.amount), "paid": str(paid(order)), "balance": str(due(order)),
            "recipient_name": req.recipient_name, "upi_id": req.upi_id,
            "status": status, "expires_at": req.expires_at, "verified_at": req.verified_at,
            "upi_uri": upi_uri(req, order) if status == "open" else None,
            "whatsapp_url": "https://wa.me/"+req.whatsapp_number+"?"+urlencode({"text": message}),
            "support_url": "https://wa.me/"+req.whatsapp_number+"?"+urlencode({"text": f"Hi {brand.name}, I need help with payment for order {order.order_number}."})}


@public_router.post("/{token}/reported")
async def checkout_report(token: str, response: Response, db: AsyncSession = Depends(get_db)):
    response.headers.update(NO_CACHE)
    req = await request_by_token(db, token)
    order = await order_by_id(db, req.order_id, lock=True)
    await db.refresh(req, with_for_update=True)
    profile = await db.get(UpiProfile, order.brand_id) if order.brand_id else None
    effective = state(req, order, profile)
    if effective not in ("open", "reported", "expired", "confirmed"):
        raise HTTPException(409, "This link has changed. Contact the team before paying again")
    if effective != "confirmed":
        req.status = "reported"
        req.reported_at = req.reported_at or now()
        await db.commit()
    return {"status": "confirmed" if effective == "confirmed" else "reported"}


@lru_cache(maxsize=256)
def qr_png(uri):
    import qrcode
    image = qrcode.make(uri, box_size=6, border=4)
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


@public_router.get("/{token}/qr")
async def checkout_qr(token: str, db: AsyncSession = Depends(get_db)):
    req, order, profile = await public_data(db, token)
    if state(req, order, profile) != "open":
        raise HTTPException(409, "This payment link is no longer payable")
    return Response(await asyncio.to_thread(qr_png, upi_uri(req, order)), media_type="image/png", headers=NO_CACHE)
