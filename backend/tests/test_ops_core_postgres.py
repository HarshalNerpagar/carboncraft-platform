"""Ops Hub core against a disposable PostgreSQL database (scripts/test.sh): migration up/down, config, staff, engine
apply/undo/version/rollback/outbox, dashboard status audit, search and read models, proposals. Fake data only."""
import importlib.util
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select, text

from app.core.database import Base, async_session_maker, engine
from app.models import Agent, AgentRole, Customer
from app.models.ops import OPS_TABLES, OpsAction, OpsOrderEvent, OpsOrderState, OpsOutbox, OpsStaff
from app.models.order import CardType, Order, OrderStatus, PaymentStatus, ServiceType
from app.models.order_audit_log import OrderAuditAction, OrderAuditLog
from app.services.ops import actions, config as ops_config, engine as ops, queries, staff as staff_mod
from app.services.ops.engine import Actor
from app.services.order_service import OrderService

_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]
D = Decimal
T0 = datetime(2026, 11, 24, 6, 0, tzinfo=timezone.utc)


@pytest_asyncio.fixture
async def db():
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    ops_config.invalidate()
    ops.clear_effects()
    async with async_session_maker() as session:
        yield session
    ops.clear_effects()
    ops_config.invalidate()


def rnd(n):
    return "".join(random.choice("0123456789") for _ in range(n))


async def mk_order(db, *, status=OrderStatus.CONFIRMED, amount=D(4999), advance=D(1000), balance_paid=D(0),
                   pay=PaymentStatus.ADVANCE_PAID, details=True, service=ServiceType.DIY, name="Test Buyer",
                   phone=None, number=None, shipping_phone=None):
    cust = Customer(id=uuid4(), phone=phone or "+9190" + rnd(8), name=name)
    db.add(cust)
    await db.flush()
    o = Order(id=uuid4(), customer_id=cust.id, order_number=number or f"CC-{rnd(4)}-{rnd(4)}", status=status,
              amount=amount, advance_paid=advance, balance_paid=balance_paid, payment_status=pay,
              card_type=CardType.MATTE_BLACK, service_type=service,
              card_details_submitted_at=T0 - timedelta(days=1) if details else None, shipping_phone=shipping_phone)
    db.add(o)
    await db.commit()
    return o


async def mk_staff(db, *roles, agent_id=None, tg=None):
    s = OpsStaff(key="t" + uuid4().hex[:12], display_name="Tester", roles=list(roles), active=True, agent_id=agent_id,
                 telegram_user_id=tg)
    db.add(s)
    await db.commit()
    return s


async def mk_agent(db, name="Agent X", role=AgentRole.AGENT):
    a = Agent(id=uuid4(), email=uuid4().hex + "@invalid.test", password_hash="unused", name=name, role=role, is_active=True)
    db.add(a)
    await db.commit()
    return a


async def fresh(model, key):
    async with async_session_maker() as s:
        return await s.get(model, key)


async def events(order_id, kind=None):
    async with async_session_maker() as s:
        q = select(OpsOrderEvent).where(OpsOrderEvent.order_id == order_id)
        if kind:
            q = q.where(OpsOrderEvent.kind == kind)
        return list((await s.scalars(q.order_by(OpsOrderEvent.id))).all())


async def audits(order_id):
    async with async_session_maker() as s:
        return list((await s.scalars(select(OrderAuditLog).where(OrderAuditLog.order_id == order_id,
                                                                  OrderAuditLog.action == OrderAuditAction.STATUS_CHANGED)
                                     .order_by(OrderAuditLog.created_at))).all())


# ---------------------------------------------------------------- migration
async def test_migration_up_down_in_private_schema(db):
    path = Path(__file__).resolve().parents[1] / "alembic/versions/20261123_ops_hub.py"
    spec = importlib.util.spec_from_file_location("ops_hub_migration", path)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    assert (mig.revision, mig.down_revision) == ("ops_hub_001", "owed_items_001")
    schema = "ops_mig_" + uuid4().hex[:10]

    def run(fn):
        def inner(connection):
            with Operations.context(MigrationContext.configure(connection)):
                fn()
        return inner

    async def tables(conn):
        return set((await conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s"),
                                       {"s": schema})).scalars())

    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
            await conn.execute(text(f"SET LOCAL search_path TO {schema}"))
            await conn.execute(text("CREATE TABLE agents (id uuid PRIMARY KEY)"))
            await conn.execute(text("CREATE TABLE orders (id uuid PRIMARY KEY)"))
            await conn.run_sync(run(mig.upgrade))
            assert await tables(conn) == {"agents", "orders", *OPS_TABLES}
            # migration columns == model columns, for every table
            for name in OPS_TABLES:
                cols = set((await conn.execute(text(
                    "SELECT column_name FROM information_schema.columns WHERE table_schema = :s AND table_name = :t"),
                    {"s": schema, "t": name})).scalars())
                assert cols == {c.name for c in Base.metadata.tables[name].columns}, name
            idx = set((await conn.execute(text("SELECT indexname FROM pg_indexes WHERE schemaname = :s"), {"s": schema})).scalars())
            assert {"ix_ops_order_state_stage_live", "ix_ops_order_events_order_created", "ix_ops_outbox_status_next",
                    "ix_ops_actions_status_expires", "ix_ops_staff_telegram_user_id"} <= idx
            await conn.run_sync(run(mig.downgrade))
            assert await tables(conn) == {"agents", "orders"}
            await conn.run_sync(run(mig.upgrade))  # up again after down
            assert OPS_TABLES[0] in await tables(conn)
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))


# ---------------------------------------------------------------- config
async def test_config_defaults_dark_set_patch_and_cache(db):
    hub = await ops_config.hub(db)
    assert hub.enabled is False and hub.undo_window_s == 60 and hub.topics["today"] is None
    assert not await ops_config.is_enabled(db) and not await ops_config.flag(db, "intake")
    assert (await ops_config.brain(db)).enabled is False
    await ops_config.patch(db, "hub", {"enabled": True, "topics": {"today": 11}, "flags": {"intake": True}}, updated_by="test")
    hub = await ops_config.hub(db)
    assert hub.enabled and hub.topic("today") == 11 and hub.topic("payments") is None and hub.flag("intake")
    assert hub.quiet_hours == {"start": "21:30", "end": "09:30"}  # untouched defaults survive a patch
    await ops_config.patch(db, "hub", {"topics": {"payments": 12}})
    hub = await ops_config.hub(db)
    assert hub.topic("today") == 11 and hub.topic("payments") == 12
    # cache: a direct write is not seen until invalidated / fresh
    await db.execute(text("UPDATE ops_config SET value = jsonb_set(value, '{enabled}', 'false') WHERE key = 'hub'"))
    await db.commit()
    assert (await ops_config.get(db, "hub"))["enabled"] is True
    assert (await ops_config.get(db, "hub", fresh=True))["enabled"] is False
    await ops_config.set(db, "roles", {"permissions": {"made": ["production"]}})
    assert await ops_config.role_overrides(db) == {"made": frozenset({"production"})}
    await ops_config.set(db, "hub", {})
    await ops_config.set(db, "roles", {})


# ---------------------------------------------------------------- staff
async def test_seed_is_idempotent_links_agents_and_resolves(db):
    sayali_agent = await mk_agent(db, "Sayali")
    first = await staff_mod.seed_staff(db)
    second = await staff_mod.seed_staff(db)
    assert [s.key for s in first] == ["founder", "sayali", "hitesh", "piyush", "father"]
    assert [s.id for s in first] == [s.id for s in second]
    assert await db.scalar(select(func.count()).select_from(OpsStaff).where(OpsStaff.key.in_(
        ["founder", "sayali", "hitesh", "piyush", "father"]))) == 5
    kaka = await staff_mod.get_by_key(db, "Father")
    assert kaka.display_name == "Kaka" and kaka.roles == ["payments"]
    sayali = await staff_mod.get_by_key(db, "sayali")
    assert sayali.agent_id == sayali_agent.id and set(sayali.roles) == {"sales", "dispatch"}
    assert (await staff_mod.get_by_agent_id(db, sayali_agent.id)).key == "sayali"
    founder = await staff_mod.get_by_key(db, "founder")
    assert founder.agent_id is None
    assert {s.key for s in await staff_mod.unlinked(db)} >= {"founder", "piyush"}
    await staff_mod.link_telegram(db, sayali, 5550001, "sayali_tg")
    assert (await staff_mod.resolve(db, telegram_user_id=5550001)).key == "sayali"
    assert (await staff_mod.resolve(db, telegram_user_id=1, key="piyush")).key == "piyush"
    with pytest.raises(ValueError):
        await staff_mod.link_telegram(db, founder, 5550001)
    sayali.active = False
    await db.commit()
    assert await staff_mod.get_by_telegram_id(db, 5550001) is None
    assert "phone" not in staff_mod.describe(sayali)


# ---------------------------------------------------------------- engine
async def test_adopt_apply_and_audit(db):
    o = await mk_order(db)
    prod = await mk_staff(db, "production")
    r = await ops.adopt(db, o.id, Actor.system())
    assert r.ok and r.to_stage == "ready_for_production" and r.version == 1
    assert (await ops.adopt(db, o.id, Actor.system())).message == "Already on the hub"
    r = await ops.apply(db, o.id, "start", Actor.of(prod), expected_version=1, now=T0)
    assert r.ok and (r.from_stage, r.to_stage, r.version) == ("ready_for_production", "in_production", 2)
    assert r.message.startswith("Started ✓") and r.undo_until == T0 + timedelta(seconds=60)
    order = await fresh(Order, o.id)
    assert order.status == OrderStatus.IN_PRODUCTION and order.production_started_at == T0
    [a] = await audits(o.id)
    assert a.old_value == {"status": "confirmed"} and a.new_value == {"status": "in_production"}
    r = await ops.apply(db, o.id, "made", Actor.of(prod), expected_version=2, params={"photo_file_id": "P1"}, now=T0)
    assert r.ok and r.to_stage == "awaiting_balance" and "→ 💰 Balance Due" in r.message
    st = await fresh(OpsOrderState, o.id)
    assert st.version == 3 and st.flags == {"made_photo": "P1"} and st.stage_since == T0
    assert (await fresh(Order, o.id)).status == OrderStatus.IN_PRODUCTION  # conservative mapping: no status change
    assert len(await audits(o.id)) == 1
    evs = await events(o.id, "transition")
    assert [e.transition for e in evs] == ["adopt", "start", "made"]
    assert evs[-1].actor_staff_id == prod.id and evs[-1].source == "telegram" and evs[-1].version == 3
    assert evs[-1].payload["before"]["state"]["stage"] == "in_production"


async def test_refusals_leave_no_change(db):
    o = await mk_order(db)
    sales, prod = await mk_staff(db, "sales"), await mk_staff(db, "production")
    assert (await ops.apply(db, uuid4(), "start", Actor.of(prod))).code == "not_found"
    assert (await ops.apply(db, o.id, "start", Actor.of(prod))).code == "not_live"
    await ops.adopt(db, o.id, Actor.system(), stage="ready_for_production")
    r = await ops.apply(db, o.id, "start", Actor.of(prod), expected_version=7)
    assert (r.code, r.message, r.version) == ("stale", "Card was updated, check again", 1)
    r = await ops.apply(db, o.id, "start", Actor.of(sales))
    assert r.code == "forbidden" and r.message == "Only Production can do this"
    [denied] = await events(o.id, "denied")
    assert denied.transition == "start" and denied.actor_staff_id == sales.id
    assert (await ops.apply(db, o.id, "made", Actor.of(prod))).code == "wrong_stage"
    assert (await ops.apply(db, o.id, "teleport", Actor.of(prod))).code == "unknown_transition"
    assert (await ops.apply(db, o.id, "hold", Actor.of(sales))).code == "missing_param"
    assert (await ops.apply(db, o.id, "start", Actor.system())).code == "forbidden"     # not auto
    assert (await ops.apply(db, o.id, "start", Actor(kind="mira"))).code == "forbidden"  # Mira never acts directly
    st = await fresh(OpsOrderState, o.id)
    assert (st.stage, st.version) == ("ready_for_production", 1)
    assert len(await events(o.id, "transition")) == 1


async def test_guard_and_system_auto(db):
    o = await mk_order(db, status=OrderStatus.PENDING, advance=D(0), pay=PaymentStatus.PENDING)
    await ops.adopt(db, o.id, Actor.system())
    assert (await fresh(OpsOrderState, o.id)).stage == "awaiting_payment"
    r = await ops.apply(db, o.id, "paid", Actor.webhook())
    assert r.code == "guard_failed"
    o2 = await fresh(Order, o.id)
    async with async_session_maker() as s:
        row = await s.get(Order, o.id)
        row.advance_paid, row.payment_status = D(1000), PaymentStatus.ADVANCE_PAID
        await s.commit()
    r = await ops.apply(db, o.id, "paid", Actor.webhook(), source="system")
    assert r.ok and r.to_stage == "ready_for_production" and r.undo_until is None
    assert (await fresh(Order, o.id)).status == OrderStatus.CONFIRMED and o2.status == OrderStatus.PENDING


async def test_ship_then_undo_restores_everything(db):
    o = await mk_order(db, status=OrderStatus.IN_PRODUCTION, advance=D(4999), pay=PaymentStatus.FULLY_PAID)
    disp, other, boss = await mk_staff(db, "dispatch"), await mk_staff(db, "dispatch"), await mk_staff(db, "founder")
    await ops.adopt(db, o.id, Actor.system(), stage="ready_to_ship")
    r = await ops.apply(db, o.id, "book", Actor.of(disp), params={"awb": "AWB0001", "courier": "DTDC"}, now=T0)
    assert r.ok and r.to_stage == "label_ready"
    assert (await fresh(Order, o.id)).tracking_number is None  # AWB stays in ops flags until handover
    r = await ops.apply(db, o.id, "packed", Actor.of(other), now=T0)
    r = await ops.apply(db, o.id, "shipped", Actor.of(disp), now=T0 + timedelta(seconds=5))
    assert r.ok and r.to_stage == "shipped"
    order = await fresh(Order, o.id)
    assert (order.status, order.tracking_number, order.courier) == (OrderStatus.SHIPPED, "AWB0001", "DTDC")
    assert order.shipped_at == T0 + timedelta(seconds=5)
    ship_event = r.event_id
    later = T0 + timedelta(seconds=30)
    assert (await ops.undo(db, ship_event, Actor.of(other), now=later)).code == "forbidden"
    assert (await ops.undo(db, ship_event, Actor.of(disp), now=T0 + timedelta(seconds=70))).code == "undo_expired"
    u = await ops.undo(db, ship_event, Actor.of(disp), now=later)
    assert u.ok and (u.from_stage, u.to_stage) == ("shipped", "packed")
    order = await fresh(Order, o.id)
    assert (order.status, order.tracking_number, order.shipped_at) == (OrderStatus.IN_PRODUCTION, None, None)
    assert order.courier != "DTDC"
    st = await fresh(OpsOrderState, o.id)
    assert st.stage == "packed" and st.flags["awb"] == "AWB0001" and st.version == u.version
    assert (await ops.undo(db, ship_event, Actor.of(boss), now=later)).code == "undo_invalid"  # already undone
    [undo_ev] = await events(o.id, "undo")
    assert undo_ev.payload == {"undoes": ship_event}
    assert [a.new_value["status"] for a in await audits(o.id)] == ["shipped", "in_production"]
    # founder may undo someone else's tap; a later change blocks undo of the earlier one
    r = await ops.apply(db, o.id, "shipped", Actor.of(disp), now=later)
    assert (await ops.undo(db, r.event_id, Actor.of(boss), now=later)).ok
    r1 = await ops.apply(db, o.id, "shipped", Actor.of(disp), now=later)
    await ops.apply(db, o.id, "delivered", Actor.webhook(), now=later)
    assert (await ops.undo(db, r1.event_id, Actor.of(disp), now=later)).code == "undo_invalid"
    assert (await fresh(Order, o.id)).status == OrderStatus.DELIVERED


async def test_hold_resume_and_cancel(db):
    o = await mk_order(db)
    sales, boss = await mk_staff(db, "sales"), await mk_staff(db, "founder")
    await ops.adopt(db, o.id, Actor.system(), stage="design")
    r = await ops.apply(db, o.id, "hold", Actor.of(sales), params={"reason": "customer travelling"})
    assert r.ok
    st = await fresh(OpsOrderState, o.id)
    assert (st.stage, st.held_from_stage, st.hold_reason) == ("on_hold", "design", "customer travelling")
    r = await ops.apply(db, o.id, "resume", Actor.of(sales))
    assert r.ok and r.to_stage == "design"
    st = await fresh(OpsOrderState, o.id)
    assert st.held_from_stage is None and st.hold_reason is None
    assert (await ops.apply(db, o.id, "cancel", Actor.of(sales))).code == "forbidden"
    r = await ops.apply(db, o.id, "cancel", Actor.of(boss), now=T0)
    assert r.ok and (await fresh(Order, o.id)).status == OrderStatus.CANCELLED
    assert (await fresh(OpsOrderState, o.id)).live is False
    assert (await ops.undo(db, r.event_id, Actor.of(boss), now=T0 + timedelta(seconds=10))).ok
    assert (await fresh(Order, o.id)).status == OrderStatus.CONFIRMED and (await fresh(OpsOrderState, o.id)).live


async def test_effects_enqueue_outbox_in_same_transaction(db):
    o = await mk_order(db, advance=D(4999), pay=PaymentStatus.FULLY_PAID)
    prod = await mk_staff(db, "production")
    await ops.adopt(db, o.id, Actor.system(), stage="in_production")
    seen = []

    @ops.effect("made")
    async def render(ctx: ops.EffectContext):
        seen.append((ctx.transition, ctx.from_stage, ctx.to_stage, ctx.facts.balance))
        await ops.enqueue_outbox(ctx.db, "sendMessage", -100, {"text": "card"}, thread_id=5, order_id=ctx.order.id,
                                 dedupe_key=f"card:{ctx.order.id}:{ctx.state.version}", meta={"kind": "order_card"})

    ops.register_effect("*", render)  # same fn under '*': runs once per hook name
    ops.register_effect("made", render)  # idempotent
    r = await ops.apply(db, o.id, "made", Actor.of(prod))
    assert r.ok and seen == [("made", "in_production", "ready_to_ship", D(0))] * 2
    async with async_session_maker() as s:
        rows = list((await s.scalars(select(OpsOutbox).where(OpsOutbox.order_id == o.id))).all())
    assert len(rows) == 1 and rows[0].status == "queued" and rows[0].thread_id == 5 and rows[0].meta == {"kind": "order_card"}
    assert await ops.enqueue_outbox(db, "sendMessage", -100, {"text": "dup"}, dedupe_key=rows[0].dedupe_key) is None
    await db.rollback()


async def test_effect_failure_rolls_everything_back(db):
    o = await mk_order(db)
    oid = o.id  # the rollback below expires every ORM object in the session; keep plain ids
    prod = await mk_staff(db, "production")
    prod_id = prod.id
    await ops.adopt(db, oid, Actor.system(), stage="ready_for_production")

    async def enqueue_then_fail(ctx):
        await ops.enqueue_outbox(ctx.db, "sendMessage", -100, {"text": "x"}, order_id=ctx.order.id)
        raise RuntimeError("renderer bug")

    ops.register_effect("start", enqueue_then_fail)
    with pytest.raises(RuntimeError):
        await ops.apply(db, oid, "start", Actor.of(prod))
    st = await fresh(OpsOrderState, oid)
    assert (st.stage, st.version) == ("ready_for_production", 1)
    assert (await fresh(Order, oid)).status == OrderStatus.CONFIRMED
    assert [e.transition for e in await events(oid)] == ["adopt"]
    assert await audits(oid) == []
    async with async_session_maker() as s:
        assert await s.scalar(select(func.count()).select_from(OpsOutbox).where(OpsOutbox.order_id == oid)) == 0
    ops.clear_effects("start")
    prod = await db.get(OpsStaff, prod_id)  # the rollback expired every object in the session: reload
    assert (await ops.apply(db, oid, "start", Actor.of(prod))).ok  # session usable after the rollback


async def test_record_note(db):
    o = await mk_order(db)
    s = await mk_staff(db, "sales")
    await ops.adopt(db, o.id, Actor.system())
    eid = await ops.record(db, o.id, "note", Actor.of(s), note="Customer wants gold foil", payload={"amount": D("10.5")})
    [ev] = await events(o.id, "note")
    assert ev.id == eid and ev.note == "Customer wants gold foil" and ev.payload == {"amount": "10.5"}


# ---------------------------------------------------------------- dashboard status path
async def test_dashboard_status_change_writes_audit_and_event(db):
    agent = await mk_agent(db)
    o = await mk_order(db)
    await OrderService(db).update_status(o.id, OrderStatus.IN_PRODUCTION, notes="batch", agent_id=agent.id)
    [a] = await audits(o.id)
    assert a.agent_id == agent.id and a.old_value == {"status": "confirmed"} and a.new_value == {"status": "in_production"}
    [ev] = await events(o.id)
    assert (ev.kind, ev.source, ev.actor_kind, ev.from_stage, ev.note) == ("status_change", "dashboard", "agent", None, "batch")
    assert ev.payload["order_status"] == {"from": "confirmed", "to": "in_production"}
    assert ev.payload["agent_id"] == str(agent.id)
    # same status again: nothing new
    await OrderService(db).update_status(o.id, OrderStatus.IN_PRODUCTION, agent_id=agent.id)
    assert len(await audits(o.id)) == 1
    order = await fresh(Order, o.id)
    assert order.production_started_at is not None and "Status → in_production: batch" in order.internal_notes


async def test_dashboard_change_syncs_hub_live_order(db):
    agent = await mk_agent(db)
    linked = await mk_staff(db, "dispatch", agent_id=agent.id)
    o = await mk_order(db, advance=D(4999), pay=PaymentStatus.FULLY_PAID)
    await ops.adopt(db, o.id, Actor.system(), stage="design")
    await OrderService(db).update_status(o.id, OrderStatus.IN_PRODUCTION, agent_id=agent.id)
    st = await fresh(OpsOrderState, o.id)
    assert (st.stage, st.version) == ("in_production", 2)
    ev = (await events(o.id, "status_change"))[-1]
    assert (ev.from_stage, ev.to_stage, ev.actor_staff_id, ev.actor_kind) == ("design", "in_production", linked.id, "staff")
    await OrderService(db).add_tracking(o.id, "TRK1", "Delhivery", agent_id=agent.id)
    st = await fresh(OpsOrderState, o.id)
    assert st.stage == "shipped"
    assert [a.new_value["status"] for a in await audits(o.id)] == ["in_production", "shipped"]
    # flag off: audit still written, stage untouched
    await ops_config.patch(db, "hub", {"flags": {"dashboard_sync": False}})
    await OrderService(db).update_status(o.id, OrderStatus.DELIVERED, agent_id=agent.id)
    assert (await fresh(OpsOrderState, o.id)).stage == "shipped"
    assert len(await audits(o.id)) == 3
    await ops_config.set(db, "hub", {})


# ---------------------------------------------------------------- search + read models
async def test_find_orders_by_code_phone_name(db):
    tag = rnd(6)
    o1 = await mk_order(db, number="ZQ-2611-0042", name=f"Ravi Kumar{tag}", phone="+919812300042")
    o2 = await mk_order(db, number="ZQ-2611-0043", name=f"Ravi Kumar{tag}", shipping_phone="98123 00042")
    await ops.adopt(db, o1.id, Actor.system())
    by_code = await queries.find_orders(db, "zq-2611-0042")
    assert [h.order_number for h in by_code] == ["ZQ-2611-0042"] and by_code[0].live and by_code[0].stage
    assert {h.order_number for h in await queries.find_orders(db, "2611-0043")} == {"ZQ-2611-0043"}
    for typed in ("+91 98123 00042", "09812300042", "9812300042", "91-9812-300042"):
        hits = await queries.find_orders(db, typed)
        assert [h.order_number for h in hits][:2] == ["ZQ-2611-0042", "ZQ-2611-0043"], typed  # live first
    assert len(await queries.find_orders(db, "9812300042", live_only=True)) == 1
    assert {h.order_id for h in await queries.find_orders(db, f"kumar{tag}")} == {o1.id, o2.id}
    assert await queries.find_orders(db, "42") == []
    assert await queries.find_orders(db, "100%_") == []
    assert (await queries.order_by_number(db, "zq-2611-0043")).id == o2.id


async def test_queue_counts_timeline_my_tasks(db):
    prod, disp = await mk_staff(db, "production"), await mk_staff(db, "dispatch")
    a = await mk_order(db)
    b = await mk_order(db)
    c = await mk_order(db, advance=D(4999), pay=PaymentStatus.FULLY_PAID)
    await ops.adopt(db, a.id, Actor.system(), stage="ready_for_production", now=T0)
    await ops.adopt(db, b.id, Actor.system(), stage="ready_for_production", now=T0 + timedelta(minutes=1))
    await ops.adopt(db, c.id, Actor.system(), stage="ready_to_ship")
    q = await queries.queue(db, "ready_for_production")
    ours = [i.order_id for i in q if i.order_id in (a.id, b.id)]
    assert ours == [a.id, b.id]
    assert (await queries.counts_by_stage(db))["ready_for_production"] >= 2
    mine = {i.order_id for i in await queries.my_tasks(db, prod)}
    assert {a.id, b.id} <= mine and c.id not in mine
    assert c.id in {i.order_id for i in await queries.my_tasks(db, disp)}
    st = await db.get(OpsOrderState, c.id)
    st.assignee_staff_id = prod.id
    await db.commit()
    assert c.id in {i.order_id for i in await queries.my_tasks(db, prod)}
    assert c.id not in {i.order_id for i in await queries.my_tasks(db, disp)}
    await ops.apply(db, a.id, "start", Actor.of(prod))
    tl = await queries.timeline(db, a.id)
    assert [(e.kind, e.transition, e.actor_name) for e in tl] == [("transition", "adopt", None), ("transition", "start", "Tester")]
    order, facts, state = await queries.facts_for(db, a.id)
    assert facts.balance == D(3999) and facts.customer_name == "Test Buyer" and state.stage == "in_production"
    assert await queries.is_hub_live(db, a.id) and not await queries.is_hub_live(db, uuid4())


# ---------------------------------------------------------------- proposals
async def test_action_lifecycle(db):
    o = await mk_order(db, advance=D(4999), pay=PaymentStatus.FULLY_PAID)
    prod, sales = await mk_staff(db, "production"), await mk_staff(db, "sales")
    await ops.adopt(db, o.id, Actor.system(), stage="in_production")
    act = await actions.create(db, "transition", order_id=o.id, params={"transition": "made"}, allowed_roles=["production"],
                               now=T0)
    assert len(act.id) == 8 and set(act.id) <= set("abcdefghijklmnopqrstuvwxyz234567") and act.status == "pending"
    d = await actions.decide(db, act.id, sales, "yes", now=T0)
    assert d.code == "forbidden" and d.message == "Only Production can decide this"
    assert (await actions.decide(db, act.id, prod, "alt", now=T0)).code == "alt"
    d = await actions.decide(db, act.id, prod, "yes", now=T0)
    assert d.ok and d.code == "executed" and d.result["to_stage"] == "ready_to_ship"
    assert (await fresh(OpsAction, act.id)).status == "executed"
    assert (await fresh(OpsOrderState, o.id)).stage == "ready_to_ship"
    assert (await actions.decide(db, act.id, prod, "yes", now=T0)).code == "not_pending"
    # refused execution → failed, state untouched
    bad = await actions.create(db, "transition", order_id=o.id, params={"transition": "start"}, allowed_roles=["production"])
    d = await actions.decide(db, bad.id, prod, "yes")
    assert not d.ok and d.code == "failed" and (await fresh(OpsAction, bad.id)).result["code"] == "wrong_stage"
    # reject, expire
    rej = await actions.create(db, "note", proposed_by="mira")
    assert (await actions.decide(db, rej.id, prod, "no")).code == "forbidden"  # founder-only by default
    boss = await mk_staff(db, "founder")
    assert (await actions.decide(db, rej.id, boss, "no")).code == "rejected"
    old = await actions.create(db, "note", ttl=timedelta(minutes=5), now=T0)
    assert (await actions.decide(db, old.id, boss, "yes", now=T0 + timedelta(minutes=6))).code == "expired"
    old2 = await actions.create(db, "note", ttl=timedelta(minutes=5), now=T0)
    assert old2.id in await actions.expire_due(db, now=T0 + timedelta(hours=1))
    nox = await actions.create(db, "custom_kind")
    assert (await actions.decide(db, nox.id, boss, "yes")).code == "confirmed"  # no executor registered
    assert (await actions.decide(db, "zzzzzzzz", boss, "yes")).code == "not_found"
