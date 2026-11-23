"""Ops Board API (/api/v1/ops) against a disposable PostgreSQL database (scripts/test.sh): Telegram + link + admin
auth, the board gate, reads, permissions on every write, engine source=board, undo, card details (+ audit event),
photo limits, files, triage. Fake data only; no Telegram, no network."""
import io
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import Base, async_session_maker, engine
from app.models import Agent, AgentRole, Customer
from app.models.ops import OpsAction, OpsFile, OpsOrderEvent, OpsOrderState, OpsStaff
from app.models.order import CardType, Order, OrderStatus, PaymentStatus, ServiceType
from app.services.ops import board, config as ops_config, engine as ops
from app.services.ops.engine import Actor
from tests.test_ops_board_pure import BOT_TOKEN, make_init_data

_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]
D = Decimal


@pytest_asyncio.fixture
async def db():
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    ops_config.invalidate()
    ops.clear_effects()
    async with async_session_maker() as session:
        await ops_config.set(session, "hub", {"flags": {"board": True}})
        await ops_config.set(session, "board", {})
        yield session
    ops.clear_effects()
    ops_config.invalidate()


@pytest_asyncio.fixture
async def client():
    from app.api.ops import router
    app = FastAPI()
    app.include_router(router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def rnd(n):
    return "".join(random.choice("0123456789") for _ in range(n))


async def mk_order(db, *, status=OrderStatus.CONFIRMED, amount=D(3599), advance=D(2000), pay=PaymentStatus.ADVANCE_PAID,
                   details=True, created=None, card_number=None):
    cust = Customer(id=uuid4(), phone="+9190" + rnd(8), name="Test Buyer")
    db.add(cust)
    await db.flush()
    o = Order(id=uuid4(), customer_id=cust.id, order_number=f"CC-{rnd(4)}-{rnd(4)}", status=status, amount=amount,
              advance_paid=advance, balance_paid=D(0), payment_status=pay, card_type=CardType.MATTE_BLACK,
              service_type=ServiceType.DIY, card_design="Black metal, gold engraving",
              card_details_submitted_at=datetime.now(timezone.utc) - timedelta(days=1) if details else None)
    if created:
        o.created_at = created
    if card_number:
        from app.core.crypto import encrypt_field
        o.card_number_enc = encrypt_field(card_number)
        o.card_cvv_enc = encrypt_field("000")
        o.name_on_card = "TEST BUYER"
    db.add(o)
    await db.commit()
    return o


async def live(db, order, stage, by=None):
    res = await ops.adopt(db, order.id, Actor.system(), stage=stage)
    assert res.ok
    return res


async def mk_staff(db, *roles, tg=None, agent_id=None, active=True):
    s = OpsStaff(key="b" + uuid4().hex[:12], display_name="Tester", roles=list(roles), active=active,
                 telegram_user_id=tg, agent_id=agent_id)
    db.add(s)
    await db.commit()
    return s


async def mk_agent(db, role=AgentRole.AGENT):
    a = Agent(id=uuid4(), email=uuid4().hex + "@invalid.test", password_hash="unused", name="Agent Test", role=role,
              is_active=True)
    db.add(a)
    await db.commit()
    return a


def auth(staff, via="telegram"):
    return {"Authorization": "Bearer " + board.issue_token(staff, via)[0]}


async def events(order_id, kind=None):
    async with async_session_maker() as s:
        q = select(OpsOrderEvent).where(OpsOrderEvent.order_id == order_id)
        if kind:
            q = q.where(OpsOrderEvent.kind == kind)
        return list((await s.scalars(q.order_by(OpsOrderEvent.id))).all())


async def state_of(order_id):
    async with async_session_maker() as s:
        return await s.get(OpsOrderState, order_id)


# ---------------------------------------------------------------- auth: Telegram initData
async def test_telegram_auth_maps_staff_and_issues_ops_token(db, client, monkeypatch):
    monkeypatch.setenv("TELEGRAM_OPS_BOT_TOKEN", BOT_TOKEN)
    tg = random.randint(10**8, 10**9)
    staff = await mk_staff(db, "production", tg=tg)
    import time
    r = await client.post("/api/v1/ops/auth/telegram",
                          json={"init_data": make_init_data(user_id=tg, auth_date=int(time.time()),
                                                            extra={"start_param": "o_CC-1111-0001"})})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["staff"]["key"] == staff.key and body["staff"]["via"] == "telegram"
    assert body["start_param"] == "o_CC-1111-0001"
    assert body["staff"]["can"]["card_details"] is True and body["staff"]["can"]["setup"] is False
    me = await client.get("/api/v1/ops/me", headers={"Authorization": "Bearer " + body["token"]})
    assert me.status_code == 200 and me.json()["staff"]["id"] == str(staff.id)
    assert r.headers["cache-control"] == "no-store"


async def test_telegram_auth_refusals(db, client, monkeypatch):
    import time
    monkeypatch.delenv("TELEGRAM_OPS_BOT_TOKEN", raising=False)
    r = await client.post("/api/v1/ops/auth/telegram", json={"init_data": make_init_data()})
    assert r.status_code == 503 and r.json()["code"] == "not_configured"
    monkeypatch.setenv("TELEGRAM_OPS_BOT_TOKEN", BOT_TOKEN)
    r = await client.post("/api/v1/ops/auth/telegram", json={"init_data": make_init_data(auth_date=1)})
    assert r.status_code == 401 and r.json()["code"] == "expired"
    r = await client.post("/api/v1/ops/auth/telegram", json={"init_data": make_init_data(tamper=True,
                                                                                     auth_date=int(time.time()))})
    assert r.status_code == 401 and r.json()["code"] == "bad_hash"
    r = await client.post("/api/v1/ops/auth/telegram",
                          json={"init_data": make_init_data(user_id=777, auth_date=int(time.time()))})
    assert r.status_code == 403 and r.json()["code"] == "not_linked" and "message" in r.json()
    inactive_tg = random.randint(10**8, 10**9)
    await mk_staff(db, "sales", tg=inactive_tg, active=False)
    r = await client.post("/api/v1/ops/auth/telegram",
                          json={"init_data": make_init_data(user_id=inactive_tg, auth_date=int(time.time()))})
    assert r.status_code == 403 and r.json()["code"] == "not_linked"
    r = await client.post("/api/v1/ops/auth/telegram", json={})
    assert r.status_code == 422 and r.json()["code"] == "invalid"


async def test_board_gate_founder_always_others_only_when_flag_on(db, client):
    await ops_config.set(db, "hub", {"flags": {"board": False}})
    founder, sales = await mk_staff(db, "founder"), await mk_staff(db, "sales")
    assert (await client.get("/api/v1/ops/me", headers=auth(founder))).status_code == 200
    r = await client.get("/api/v1/ops/me", headers=auth(sales))
    assert r.status_code == 403 and r.json()["code"] == "board_off"
    await ops_config.set(db, "hub", {"flags": {"board": True}})
    assert (await client.get("/api/v1/ops/me", headers=auth(sales))).status_code == 200


async def test_unauthenticated_and_deactivated(db, client):
    r = await client.get("/api/v1/ops/summary")
    assert r.status_code == 401 and r.json()["code"] == "signed_out"
    s = await mk_staff(db, "sales")
    h = auth(s)
    s.active = False
    await db.commit()
    r = await client.get("/api/v1/ops/summary", headers=h)
    assert r.status_code == 401


# ---------------------------------------------------------------- auth: one-time link
async def test_login_link_single_use(db, client):
    s = await mk_staff(db, "dispatch")
    url = await board.create_login_link(db, s)
    assert url.startswith(board.board_url() + "/login#t=")
    token = url.split("#t=", 1)[1]
    row = await db.get(OpsAction, token.split(".")[0])
    assert row.kind == "board_login" and row.status == "confirmed" and token.split(".")[1] not in str(row.params)
    r = await client.post("/api/v1/ops/auth/link", json={"token": token})
    assert r.status_code == 200 and r.json()["staff"]["via"] == "link"
    r = await client.post("/api/v1/ops/auth/link", json={"token": token})
    assert r.status_code == 401 and r.json()["code"] == "link_invalid"
    r = await client.post("/api/v1/ops/auth/link", json={"token": token.split(".")[0] + ".wrongsecretxx"})
    assert r.status_code == 401


async def test_login_link_expiry(db, client):
    s = await mk_staff(db, "dispatch")
    url = await board.create_login_link(db, s, now=datetime.now(timezone.utc) - timedelta(minutes=11))
    r = await client.post("/api/v1/ops/auth/link", json={"token": url.split("#t=", 1)[1]})
    assert r.status_code == 401
    assert await board.consume_login_link(db, "garbage") is None


# ---------------------------------------------------------------- auth: admin dashboard JWT
async def test_admin_jwt_mapped_staff_and_unmapped_viewer(db, client):
    from app.services.auth_service import auth_service
    mapped_agent, viewer_agent = await mk_agent(db), await mk_agent(db, AgentRole.ADMIN)
    staff = await mk_staff(db, "payments", agent_id=mapped_agent.id)
    t1 = auth_service.create_access_token(mapped_agent.id, mapped_agent.email, "agent")
    r = await client.get("/api/v1/ops/me", cookies={"carboncraft_token": t1})
    assert r.status_code == 200 and r.json()["staff"]["key"] == staff.key and r.json()["staff"]["via"] == "admin"
    t2 = auth_service.create_access_token(viewer_agent.id, viewer_agent.email, "admin")
    r = await client.get("/api/v1/ops/me", headers={"Authorization": "Bearer " + t2})
    assert r.status_code == 200
    me = r.json()["staff"]
    assert me["roles"] == ["viewer"] and not me["can"]["note"] and me["can"]["view"]
    o = await mk_order(db)
    await live(db, o, "in_production")
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/transition", headers={"Authorization": "Bearer " + t2},
                          json={"transition": "made", "expected_version": 1})
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
    detail = (await client.get(f"/api/v1/ops/orders/{o.order_number}", headers={"Authorization": "Bearer " + t2})).json()
    assert detail["transitions"] == [] and detail["can"]["note"] is False


# ---------------------------------------------------------------- reads
async def test_summary_lists_and_detail(db, client):
    prod = await mk_staff(db, "production")
    a, b = await mk_order(db), await mk_order(db)
    await live(db, a, "in_production")
    await live(db, b, "awaiting_balance")
    h = auth(prod)
    s = (await client.get("/api/v1/ops/summary", headers=h)).json()
    assert s["counts"]["in_production"] >= 1 and s["triage_count"] is None
    assert a.order_number in [i["order_number"] for i in s["my_tasks"]]
    assert b.order_number not in [i["order_number"] for i in s["my_tasks"]]
    items = (await client.get("/api/v1/ops/orders", params={"stage": "in_production"}, headers=h)).json()["items"]
    item = next(i for i in items if i["order_number"] == a.order_number)
    assert item["service"] == "diy" and item["balance"] == 1599.0 and item["what"].startswith("Black metal")
    found = (await client.get("/api/v1/ops/orders", params={"q": a.order_number.lower()}, headers=h)).json()["items"]
    assert [i["order_number"] for i in found] == [a.order_number]
    d = (await client.get(f"/api/v1/ops/orders/{a.order_number}", headers=h)).json()
    assert d["stage"] == "in_production" and d["live"] and d["version"] == 1
    assert d["transitions"][0]["name"] == "made" and d["transitions"][0]["to_stage"] == "awaiting_balance"
    assert d["customer"]["tel"].startswith("tel:+9190") and d["customer"]["whatsapp"].startswith("https://wa.me/9190")
    assert d["money"]["paid"] == 2000.0 and d["timeline"][0]["title"].startswith("Added to the board")
    r = await client.get("/api/v1/ops/orders/CC-0000-0000", headers=h)
    assert r.status_code == 404 and r.json()["code"] == "not_found"
    r = await client.get("/api/v1/ops/orders", params={"stage": "nope"}, headers=h)
    assert r.status_code == 422


async def test_resolve_scan(db, client):
    s = await mk_staff(db, "dispatch")
    o = await mk_order(db)
    await live(db, o, "packed")
    awb = "AWB" + rnd(9)
    st = await db.get(OpsOrderState, o.id)
    st.flags = {"awb": awb}
    await db.commit()
    h = auth(s)
    r = (await client.get("/api/v1/ops/resolve", params={"text": f"https://t.me/x/board?startapp=o_{o.order_number}"},
                          headers=h)).json()
    assert r == {"order_number": o.order_number, "via": "code"}
    r = (await client.get("/api/v1/ops/resolve", params={"text": awb.lower()}, headers=h)).json()
    assert r == {"order_number": o.order_number, "via": "awb"}
    r = (await client.get("/api/v1/ops/resolve", params={"text": "zzzz-nothing"}, headers=h)).json()
    assert r == {"matches": []}


# ---------------------------------------------------------------- writes: transitions through the engine
async def test_transition_goes_through_engine_with_source_board(db, client, monkeypatch):
    calls = []
    real = ops.apply

    async def spy(*a, **kw):
        calls.append(kw)
        return await real(*a, **kw)
    monkeypatch.setattr(ops, "apply", spy)
    prod = await mk_staff(db, "production")
    o = await mk_order(db)
    await live(db, o, "in_production")
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/transition", headers=auth(prod),
                          json={"transition": "made", "expected_version": 1, "params": {"junk": "x"}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert calls and calls[0]["source"] == "board" and calls[0]["params"] == {}
    assert body["result"]["to_stage"] == "awaiting_balance" and body["result"]["undo_until"]
    assert body["order"]["stage"] == "awaiting_balance" and body["order"]["undo"]["event_id"] == body["result"]["event_id"]
    ev = (await events(o.id, "transition"))[-1]
    assert ev.source == "board" and ev.actor_staff_id == prod.id and ev.transition == "made"
    # stale version → 409 with the fresh order
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/transition", headers=auth(prod),
                          json={"transition": "made", "expected_version": 1})
    assert r.status_code == 409 and r.json()["code"] == "stale" and r.json()["order"]["version"] == 2
    # undo within the window
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/undo", headers=auth(prod),
                          json={"event_id": body["result"]["event_id"]})
    assert r.status_code == 200 and r.json()["order"]["stage"] == "in_production"
    assert (await events(o.id, "undo"))[-1].source == "board"


async def test_permissions_on_every_write(db, client):
    sales, prod = await mk_staff(db, "sales"), await mk_staff(db, "production")
    o = await mk_order(db)
    await live(db, o, "ready_for_production")
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/transition", headers=auth(sales),
                          json={"transition": "start", "expected_version": 1})
    assert r.status_code == 403 and r.json() == {"code": "forbidden", "message": "Only Production can do this"}
    assert (await events(o.id, "denied"))[-1].source == "board"
    assert (await state_of(o.id)).stage == "ready_for_production"
    # undo of someone else's tap
    ok = await client.post(f"/api/v1/ops/orders/{o.order_number}/transition", headers=auth(prod),
                           json={"transition": "start", "expected_version": 1})
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/undo", headers=auth(sales),
                          json={"event_id": ok.json()["result"]["event_id"]})
    assert r.status_code == 403
    # undo of an event of another order
    other = await mk_order(db)
    await live(db, other, "design")
    r = await client.post(f"/api/v1/ops/orders/{other.order_number}/undo", headers=auth(prod),
                          json={"event_id": ok.json()["result"]["event_id"]})
    assert r.status_code == 404
    # guard + missing param messages are the engine's
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/transition", headers=auth(sales),
                          json={"transition": "hold", "expected_version": 2})
    assert r.status_code == 422 and r.json()["code"] == "missing_param"
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/transition", headers=auth(sales),
                          json={"transition": "hold", "expected_version": 2, "params": {"reason": "Waiting for customer"}})
    assert r.status_code == 200 and r.json()["order"]["hold_reason"] == "Waiting for customer"
    # triage and card details are permissioned too
    assert (await client.get("/api/v1/ops/triage", headers=auth(sales))).status_code == 403
    assert (await client.post("/api/v1/ops/triage/adopt", headers=auth(sales),
                              json=[{"order_number": o.order_number}])).status_code == 403
    assert (await client.post("/api/v1/ops/triage/dismiss", headers=auth(sales),
                              json={"order_numbers": [o.order_number]})).status_code == 403
    assert (await client.get(f"/api/v1/ops/orders/{o.order_number}/card-details", headers=auth(sales))).status_code == 403


async def test_note(db, client):
    s = await mk_staff(db, "sales")
    o = await mk_order(db)
    await live(db, o, "design")
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/note", headers=auth(s), json={"text": "  call after 6  "})
    assert r.status_code == 200
    ev = (await events(o.id, "note"))[-1]
    assert ev.note == "call after 6" and ev.source == "board" and ev.actor_staff_id == s.id
    assert r.json()["order"]["timeline"][-1]["title"] == "Note"
    assert (await client.post(f"/api/v1/ops/orders/{o.order_number}/note", headers=auth(s),
                              json={"text": ""})).status_code == 422


# ---------------------------------------------------------------- card details
async def test_card_details_permission_and_event(db, client):
    prod, founder = await mk_staff(db, "production"), await mk_staff(db, "founder")
    o = await mk_order(db, card_number="4000000000000002")
    await live(db, o, "in_production")
    r = await client.get(f"/api/v1/ops/orders/{o.order_number}/card-details", headers=auth(prod))
    assert r.status_code == 200 and r.json()["card_number"] == "4000000000000002"
    assert r.headers["cache-control"] == "no-store, private"
    ev = (await events(o.id, "card_details_viewed"))[-1]
    assert ev.actor_staff_id == prod.id and ev.source == "board" and "4000" not in str(ev.payload)
    assert (await client.get(f"/api/v1/ops/orders/{o.order_number}/card-details", headers=auth(founder))).status_code == 200
    nod = await mk_order(db, details=False)
    r = await client.get(f"/api/v1/ops/orders/{nod.order_number}/card-details", headers=auth(prod))
    assert r.status_code == 404 and r.json()["code"] == "no_details"


# ---------------------------------------------------------------- photos and files
def _jpeg(color=(10, 20, 30)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, "JPEG")
    return buf.getvalue()


async def test_photo_upload_limits_store_dedupe_and_made(db, client, monkeypatch, tmp_path):
    from app.services.file_service import FileService
    monkeypatch.setattr(FileService, "UPLOAD_BASE_DIR", tmp_path / "order_attachments")
    monkeypatch.setattr(board, "file_roots", lambda: [tmp_path.resolve()])
    monkeypatch.setattr(board, "MAX_PHOTO_BYTES", 50_000)
    prod = await mk_staff(db, "production")
    o = await mk_order(db)
    await live(db, o, "in_production")
    url = f"/api/v1/ops/orders/{o.order_number}/photo"
    r = await client.post(url, headers=auth(prod), files={"file": ("x.jpg", b"%PDF-1.4 not a photo", "image/jpeg")})
    assert r.status_code == 415 and r.json()["code"] == "bad_type"
    r = await client.post(url, headers=auth(prod), files={"file": ("x.jpg", b"\xff\xd8\xff" + b"0" * 60_000, "image/jpeg")})
    assert r.status_code == 413 and r.json()["code"] == "too_large"
    r = await client.post(url, headers=auth(prod), data={"kind": "selfie"}, files={"file": ("x.jpg", _jpeg(), "image/jpeg")})
    assert r.status_code == 422
    img = _jpeg()
    r = await client.post(url, headers=auth(prod), data={"kind": "proof_photo", "mark_made": "true", "expected_version": "1"},
                          files={"file": ("p.jpg", img, "image/jpeg")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created"] and body["made"]["ok"] and body["order"]["stage"] == "awaiting_balance"
    f = await db.get(OpsFile, body["file"]["id"])
    assert f.order_id == o.id and f.mime == "image/jpeg" and f.uploaded_by_staff_id == prod.id
    made = (await events(o.id, "transition"))[-1]
    assert made.transition == "made" and made.payload["params"]["photo_file_id"] == body["file"]["id"]
    assert (await events(o.id, "photo"))[-1].payload["file_id"] == body["file"]["id"]
    # same photo again → deduped, no new event
    r = await client.post(url, headers=auth(prod), files={"file": ("p.jpg", img, "image/jpeg")})
    assert r.json()["created"] is False and len(await events(o.id, "photo")) == 1
    # file: signed URL works without auth; unsigned needs auth; thumbnail exists
    signed = body["file"]["url"]
    got = await client.get("/api/v1/ops" + signed)
    assert got.status_code == 200 and got.content == img and got.headers["content-type"] == "image/jpeg"
    thumb = await client.get("/api/v1/ops" + body["file"]["thumb_url"])
    assert thumb.status_code == 200 and thumb.content[:3] == b"\xff\xd8\xff"
    assert (await client.get(f"/api/v1/ops/files/{f.id}")).status_code == 401
    assert (await client.get(f"/api/v1/ops/files/{f.id}", headers=auth(prod))).status_code == 200
    assert (await client.get(f"/api/v1/ops/files/{f.id}?exp=1&sig=x")).status_code == 401


async def test_photo_needs_permission(db, client):
    from app.services.auth_service import auth_service
    agent = await mk_agent(db, AgentRole.ADMIN)
    o = await mk_order(db)
    t = auth_service.create_access_token(agent.id, agent.email, "admin")
    r = await client.post(f"/api/v1/ops/orders/{o.order_number}/photo", headers={"Authorization": "Bearer " + t},
                          files={"file": ("p.jpg", _jpeg(), "image/jpeg")})
    assert r.status_code == 403


# ---------------------------------------------------------------- triage
async def test_triage_list_adopt_dismiss(db, client):
    founder = await mk_staff(db, "founder")
    paid = await mk_order(db, status=OrderStatus.IN_PRODUCTION)
    unpaid = await mk_order(db, status=OrderStatus.PENDING, advance=D(0), pay=PaymentStatus.PENDING)
    old = await mk_order(db, created=datetime.now(timezone.utc) - timedelta(days=200))
    done = await mk_order(db, status=OrderStatus.DELIVERED)
    skip = await mk_order(db)
    h = auth(founder)
    t = (await client.get("/api/v1/ops/triage", headers=h)).json()
    nums = {i["order_number"]: i for i in t["items"]}
    assert paid.order_number in nums and nums[paid.order_number]["inferred_stage"] == "in_production"
    assert unpaid.order_number not in nums and old.order_number not in nums and done.order_number not in nums
    assert (await client.get("/api/v1/ops/summary", headers=h)).json()["triage_count"] == t["total"]
    r = await client.post("/api/v1/ops/triage/dismiss", headers=h, json={"order_numbers": [skip.order_number]})
    assert r.status_code == 200
    assert skip.order_number not in {i["order_number"] for i in (await client.get("/api/v1/ops/triage", headers=h)).json()["items"]}
    r = await client.post("/api/v1/ops/triage/adopt", headers=h, json=[
        {"order_number": paid.order_number, "stage": "made"}, {"order_number": "CC-0000-0001"},
        {"order_number": paid.order_number, "stage": "bogus"}])
    res = r.json()["results"]
    assert res[0]["ok"] and res[0]["stage"] == "made"
    assert res[1]["code"] == "not_found" and res[2]["code"] == "wrong_stage"
    st = await state_of(paid.id)
    assert st.live and st.stage == "made"
    ev = (await events(paid.id, "transition"))[-1]
    assert ev.transition == "adopt" and ev.source == "board" and ev.actor_staff_id == founder.id
    assert paid.order_number not in {i["order_number"] for i in (await client.get("/api/v1/ops/triage", headers=h)).json()["items"]}


# ---------------------------------------------------------------- /board command
class _Ctx:
    def __init__(self, db, staff, private):
        self.db, self.staff, self.is_private, self.sent = db, staff, private, []

    async def reply(self, text, **kw):
        self.sent.append((text, kw))
        return 1


async def test_board_command_private_web_app_and_group_link(db):
    from app.services.ops.telegram import registry
    registry.clear()
    board.register()
    board.register()
    spec = registry.COMMANDS["board"]
    assert spec.ephemeral and set(spec.scopes) == {"private", "group"}
    s = await mk_staff(db, "sales")
    dm = _Ctx(db, s, True)
    await spec.fn(dm)
    btn = dm.sent[0][1]["buttons"][0][0]
    assert btn["web_app"]["url"] == board.board_url() and dm.sent[0][1]["ephemeral"]
    grp = _Ctx(db, s, False)
    await spec.fn(grp)
    rows = grp.sent[0][1]["buttons"]
    assert len(rows) == 1 and "#t=" in rows[0][0]["url"] and "web_app" not in rows[0][0]
    await ops_config.set(db, "board", {"app_short_name": "board"})
    grp2 = _Ctx(db, s, False)
    await spec.fn(grp2)
    assert grp2.sent[0][1]["buttons"][0][0]["url"] == "https://t.me/mira_carboncraft_bot/board?startapp=home"
    nobody = _Ctx(db, None, False)
    await spec.fn(nobody)
    assert "buttons" not in nobody.sent[0][1]
    registry.clear()
