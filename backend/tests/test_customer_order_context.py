"""Order identity and buyer-state regressions, using real queries in memory only."""
import sqlite3
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from types import SimpleNamespace
from uuid import UUID, uuid4

from sqlalchemy.dialects import sqlite

from app.models import Brand, Channel, Conversation, ConversationChannel
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.order_attachment import OrderAttachment
from app.services.customer_order_context import (batch_order_context, order_conversation_context,
                                                  batch_customer_totals, list_customer_orders)


class ContextDatabase:
    def __init__(self, records):
        self.sql = sqlite3.connect(":memory:")
        self.sql.row_factory = sqlite3.Row
        self.calls = 0
        for model in (Order, Brand, Channel, Conversation, OrderAttachment):
            cols = ', '.join('"' + c.name + '"' for c in model.__table__.columns)
            self.sql.execute(f'CREATE TABLE {model.__tablename__} ({cols})')
        for record in records:
            values = {c.name: self.value(getattr(record, c.name, None)) for c in record.__table__.columns}
            cols = ', '.join('"' + n + '"' for n in values)
            marks = ', '.join('?' for _ in values)
            self.sql.execute(f'INSERT INTO {record.__tablename__} ({cols}) VALUES ({marks})', tuple(values.values()))

    @staticmethod
    def value(value):
        if isinstance(value, UUID):
            return value.hex
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        return value

    async def execute(self, query):
        self.calls += 1
        compiled = query.compile(dialect=sqlite.dialect(), compile_kwargs={"render_postcompile": True})
        params = tuple(self.value(compiled.params[k]) for k in compiled.positiontup)
        rows = self.sql.execute(str(compiled), params).fetchall()
        converted = []
        for row in rows:
            values = dict(row)
            for key, value in values.items():
                if value is None:
                    continue
                if key == "id" or key.endswith("_id"):
                    values[key] = UUID(value)
                elif key in {"created_at", "last_message_at"}:
                    values[key] = datetime.fromisoformat(value)
                elif key in {"amount", "advance_paid", "balance_paid"}:
                    values[key] = Decimal(value)
                elif key == "channel":
                    values[key] = ConversationChannel(value)
            converted.append(SimpleNamespace(**values))
        return SimpleNamespace(all=lambda: converted,
                               scalars=lambda: SimpleNamespace(all=lambda: converted),
                               scalar_one_or_none=lambda: rows[0][0] if rows else None)


class CustomerOrderContextTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.customer, self.other_customer, self.cc, self.mx = [uuid4() for _ in range(4)]

    def order(self, *, days=0, **kwargs):
        defaults = dict(id=uuid4(), order_number=f"CC-{days}", customer_id=self.customer,
                        brand_id=self.cc, status=OrderStatus.CONFIRMED,
                        payment_status=PaymentStatus.ADVANCE_PAID,
                        amount=Decimal("3999"), advance_paid=Decimal("1000"), balance_paid=Decimal("0"),
                        awaiting_payment_verification=False, created_at=datetime(2026, 9, 1) + timedelta(days=days))
        defaults.update(kwargs)
        return Order(**defaults)

    def db(self, records):
        db = ContextDatabase(records)
        self.addCleanup(db.sql.close)
        return db

    async def test_empty_page_does_not_query(self):
        db = self.db([])
        self.assertEqual(await batch_order_context(db, []), {})
        self.assertEqual(db.calls, 0)

    async def test_customer_and_brand_are_exact_pairs_and_one_query(self):
        selected = self.order()
        db = self.db([selected, self.order(brand_id=self.mx), self.order(customer_id=self.other_customer),
                      self.order(customer_id=self.other_customer, brand_id=self.mx)])
        contexts = await batch_order_context(db, [(self.customer, self.cc), (self.other_customer, self.mx)])
        self.assertEqual(db.calls, 1)
        self.assertEqual(contexts[(self.customer, self.cc)]["total_orders"], 1)
        self.assertEqual(contexts[(self.other_customer, self.mx)]["total_orders"], 1)
        self.assertEqual(contexts[(self.customer, self.cc)]["primary_order"]["id"], str(selected.id))

    async def test_paid_purchase_wins_over_newer_pending_checkout(self):
        paid = self.order()
        pending = self.order(days=2, payment_status=PaymentStatus.PENDING, advance_paid=Decimal(0), status=OrderStatus.PENDING)
        db = self.db([paid, pending])
        context = (await batch_order_context(db, [(self.customer, self.cc)]))[(self.customer, self.cc)]
        self.assertEqual([context[x] for x in ("total_orders", "purchased_orders", "active_orders", "pending_orders")], [2, 1, 1, 1])
        self.assertEqual(context["latest_order"]["id"], str(pending.id))
        self.assertEqual(context["primary_order"]["id"], str(paid.id))
        self.assertEqual(context["primary_order"]["balance_due"], "2999")

    async def test_unverified_proof_and_zero_value_paid_label_are_not_buyers(self):
        db = self.db([self.order(awaiting_payment_verification=True), self.order(days=1, advance_paid=Decimal(0))])
        context = (await batch_order_context(db, [(self.customer, self.cc)]))[(self.customer, self.cc)]
        self.assertEqual(context["purchased_orders"], 0)
        self.assertEqual(context["pending_orders"], 2)

    async def test_cod_and_fulfilled_are_buyers_without_advance(self):
        db = self.db([self.order(payment_status=PaymentStatus.COD, advance_paid=Decimal(0)),
                      self.order(days=1, status=OrderStatus.DELIVERED, payment_status=PaymentStatus.PENDING, advance_paid=Decimal(0))])
        context = (await batch_order_context(db, [(self.customer, self.cc)]))[(self.customer, self.cc)]
        self.assertEqual(context["purchased_orders"], 2)
        self.assertEqual(context["active_orders"], 1)
        self.assertEqual(context["primary_order"]["payment_status"], "cod")

    async def test_cancelled_and_refunded_are_history_not_pending_or_active(self):
        db = self.db([self.order(status=OrderStatus.CANCELLED), self.order(status=OrderStatus.REFUNDED),
                      self.order(payment_status=PaymentStatus.REFUNDED)])
        context = (await batch_order_context(db, [(self.customer, self.cc)]))[(self.customer, self.cc)]
        self.assertEqual(context["total_orders"], 3)
        self.assertEqual([context[x] for x in ("purchased_orders", "active_orders", "pending_orders")], [0, 0, 0])
        self.assertEqual(Decimal(context["primary_order"]["balance_due"]), 0)

    async def test_no_orders_and_null_brand_never_borrow_another_brand(self):
        db = self.db([self.order(brand_id=self.mx)])
        contexts = await batch_order_context(db, [(self.customer, self.cc), (self.customer, None)])
        self.assertEqual(contexts[(self.customer, self.cc)]["total_orders"], 0)
        self.assertNotIn((self.customer, None), contexts)

    def channel(self, *, brand=None, active=True, kind=ConversationChannel.WHATSAPP):
        return Channel(id=uuid4(), brand_id=brand or self.cc, is_active=active,
                       channel_type=kind, display_phone_number="+91 89990 10753")

    def conversation(self, channel, days=0, **kwargs):
        values = dict(id=uuid4(), customer_id=self.customer, brand_id=channel.brand_id,
                      channel_id=channel.id, channel=channel.channel_type,
                      started_at=datetime(2026, 9, 1) + timedelta(days=days))
        values.update(kwargs)
        return Conversation(**values)

    async def navigate(self, records, **order_kwargs):
        db = self.db([Brand(id=self.cc, slug="carboncraft"), *records])
        return await order_conversation_context(db, self.order(**order_kwargs))

    async def test_website_order_without_explicit_link_finds_correct_brand_chat(self):
        cc, mx = self.channel(), self.channel(brand=self.mx)
        correct, newer_wrong = self.conversation(cc), self.conversation(mx, days=5)
        result = await self.navigate([cc, mx, correct, newer_wrong])
        self.assertEqual(result["conversation_id"], str(correct.id))
        self.assertEqual(result["brand_slug"], "carboncraft")

    async def test_invalid_explicit_link_does_not_cross_customer_or_brand(self):
        cc, mx = self.channel(), self.channel(brand=self.mx)
        correct = self.conversation(cc)
        wrong = self.conversation(mx, customer_id=self.other_customer)
        result = await self.navigate([cc, mx, correct, wrong], conversation_id=wrong.id)
        self.assertEqual(result["conversation_id"], str(correct.id))

    async def test_explicit_valid_conversation_is_preferred_over_recent_session(self):
        channel = self.channel()
        old, new = self.conversation(channel), self.conversation(channel, days=2)
        result = await self.navigate([channel, old, new], conversation_id=old.id)
        self.assertEqual(result["conversation_id"], str(old.id))

    async def test_newest_session_on_single_number_selected_and_multi_number_is_ambiguous(self):
        a, b = self.channel(), self.channel()
        old, new, other = self.conversation(a), self.conversation(a, days=2), self.conversation(b, days=1)
        result = await self.navigate([a, old, new])
        self.assertEqual(result["conversation_id"], str(new.id))
        result = await self.navigate([a, b, old, new, other])
        self.assertTrue(result["ambiguous"])
        self.assertIsNone(result["conversation_id"])
        self.assertEqual(len(result["candidates"]), 2)

    async def test_inactive_or_inconsistent_channel_is_never_selected(self):
        inactive, mismatch = self.channel(active=False), self.channel(brand=self.mx)
        a, b = self.conversation(inactive), self.conversation(mismatch, brand_id=self.cc)
        result = await self.navigate([inactive, mismatch, a, b])
        self.assertIsNone(result["conversation_id"])
        self.assertEqual(result["candidates"], [])

    async def test_no_brand_has_no_unsafe_fallback(self):
        db = self.db([])
        result = await order_conversation_context(db, self.order(brand_id=None))
        self.assertIsNone(result["conversation_id"])
        self.assertEqual(db.calls, 0)


    async def test_customer_totals_count_orders_but_only_sum_verified_receipts(self):
        db = self.db([self.order(), self.order(brand_id=self.mx, advance_paid=Decimal("500")),
                      self.order(awaiting_payment_verification=True), self.order(payment_status=PaymentStatus.PENDING),
                      self.order(status=OrderStatus.CANCELLED), self.order(status=OrderStatus.REFUNDED),
                      self.order(customer_id=self.other_customer, advance_paid=Decimal("9000"))])
        totals = await batch_customer_totals(db, [self.customer])
        self.assertEqual(db.calls, 1)
        self.assertEqual(totals[self.customer]["total_orders"], 6)
        self.assertEqual(Decimal(totals[self.customer]["total_spent"]), Decimal("1500"))
        self.assertNotIn(self.other_customer, totals)

    async def test_customer_totals_empty_records_are_numeric_zero(self):
        db = self.db([])
        totals = await batch_customer_totals(db, [self.customer])
        self.assertEqual(totals[self.customer], {"total_orders": 0, "total_spent": "0"})

    async def test_customer_orders_query_restricts_exact_customer_and_brand(self):
        wanted = self.order()
        db = self.db([wanted, self.order(brand_id=self.mx), self.order(customer_id=self.other_customer)])
        selected = await list_customer_orders(db, self.customer, self.cc)
        self.assertEqual([row.id for row in selected], [wanted.id])
        all_brands = await list_customer_orders(db, self.customer)
        self.assertEqual(len(all_brands), 2)
