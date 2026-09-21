"""Real PostgreSQL cohort/dedup/ownership tests. Never allowed on production DB.

Run against a schema-only clone migrated to qualification_live_001, with
QUALIFICATION_TEST_DB=1 and DATABASE_URL ending /carboncraft_qualification_test_20260921.
Every test is inside an outer transaction rolled back even when APIs commit.
"""
import os
import unittest
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException
from app.core.config import settings
from app.core.database import engine
from app.models import Brand, Channel, Customer, Conversation, Message, Agent
from app.models.agent import AgentRole
from app.models.message import SenderType
from app.models.conversation import ConversationStatus
from app.models.qualification import QualificationSession as Session, QualificationEvent as Event, QualificationOutbox as Outbox
from app.api.admin.qualification import BRAND_ID, overview, leads, manage, ranking_sql
from app.services.qualification_priority import priority


@unittest.skipUnless(os.getenv("QUALIFICATION_TEST_DB") == "1", "Isolated database only")
class DatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        assert settings.database_url.endswith("/carboncraft_qualification_test_20260921"), "Refuse non-test database"
        self.connection = await engine.connect()
        self.transaction = await self.connection.begin()
        self.db = AsyncSession(bind=self.connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
        self.brand = Brand(id=BRAND_ID, slug="carboncraft", name="Fixture")
        self.agent = Agent(id=uuid4(), name="Fixture agent", email=f"{uuid4()}@example.invalid", password_hash="unused", role=AgentRole.AGENT)
        self.db.add_all([self.brand, self.agent])
        await self.db.flush()
        self.channel = Channel(id=uuid4(), brand_id=BRAND_ID, phone_number_id=uuid4().hex)
        self.db.add(self.channel)
        await self.db.flush()

    async def asyncTearDown(self):
        await self.db.close()
        await self.transaction.rollback()
        await self.connection.close()
        await engine.dispose()

    async def lead(self, state=None, status="active", customer=None):
        customer = customer or Customer(id=uuid4(), name="Fixture customer")
        self.db.add(customer)
        await self.db.flush()
        conv = Conversation(id=uuid4(), customer_id=customer.id, channel_id=self.channel.id, brand_id=BRAND_ID,
                            last_customer_message_at=datetime.now(timezone.utc), status=ConversationStatus.WAITING)
        self.db.add(conv)
        await self.db.flush()
        session = Session(id=uuid4(), conversation_id=conv.id, brand_id=BRAND_ID, channel_id=self.channel.id,
                          state={"stage": "menu", "_enrollment_cohort": "ads", **(state or {})}, status=status)
        self.db.add(session)
        await self.db.flush()
        return session, conv, customer

    async def test_unique_people_repeated_clicks_preview_exclusion_and_action_origin(self):
        session, conv, customer = await self.lead()
        second, _, _ = await self.lead(customer=customer)
        incoming = Message(id=uuid4(), conversation_id=conv.id, sender_type=SenderType.CUSTOMER, content="fixture")
        self.db.add(incoming)
        await self.db.flush()
        outbox = Outbox(id=uuid4(), session_id=session.id, source_message_id=incoming.id, ordinal=0,
                        message={"flow_stage": "menu"}, status="sent", provider_message_id="fixture-wamid")
        delivered = Message(conversation_id=conv.id, sender_type=SenderType.AGENT, content="fixture reply", whatsapp_message_id="fixture-wamid",
                            delivered_at=datetime.now(timezone.utc), read_at=datetime.now(timezone.utc))
        self.db.add_all([outbox, delivered])
        for item in (session, second):
            for _ in range(2):
                self.db.add(Event(session_id=item.id, kind="button_selected", action="price", details={"source_stage": "menu"}))
            self.db.add(Event(session_id=item.id, kind="link_request", action="designs", details={"classification": "estimated_human"}))
            self.db.add(Event(session_id=item.id, kind="link_request", action="video", details={"classification": "bot_or_unknown"}))
        await self.db.flush()
        result = await overview(30, "all", "ads", self.db, self.agent)
        self.assertEqual(result["totals"]["people"], 1)
        self.assertEqual(result["totals"]["button_selections"], 4)
        self.assertEqual(result["totals"]["link_open_people"], 1)
        self.assertEqual(result["actions"], [{"key": "price", "label": "Price", "selections": 4, "people": 1}])
        self.assertEqual(result["steps"][0], {"key": "menu", "label": "Menu", "sent": 1, "selected": 4, "people": 1})
        self.assertEqual(result["totals"]["delivered_messages"], 1)
        self.assertEqual(result["totals"]["read_messages"], 1)
        self.assertEqual(next(x for x in result["links"] if x["key"] == "video")["opens"], 0)
        self.assertEqual((await overview(30, "all", "other", self.db, self.agent))["totals"]["people"], 0)

    async def test_ranking_sql_matches_explanation_and_owned_lead_conflict(self):
        scenarios = [({}, "active"), ({"stage":"payment_support", "blocker":"opt_out"}, "handoff"),
                     ({"human_requested":True}, "handoff"), ({"stage":"ready_order"}, "handoff"),
                     ({"design":"Ace", "price_accepted":True}, "active"), ({"owner":"human"}, "handoff"),
                     ({"service":"full"}, "active"), ({"last_faq":"price"}, "active"), ({},"resolved"), ({},"stopped")]
        for state, status in scenarios:
            session, conv, _ = await self.lead(state, status)
            score, queue = ranking_sql()
            actual = (await self.db.execute(select(score, queue).select_from(Session).join(Conversation, Conversation.id == Session.conversation_id).where(Session.id == session.id))).one()
            wanted = priority(session.state, status)
            self.assertEqual(actual, (wanted[1], wanted[0]))
        result = await leads(30, "all", "ads", "all", "", 50, 0, self.db, self.agent)
        self.assertEqual(result["total"], 10)
        self.assertEqual(result["items"][0]["priority_score"], 100)
        session, conv, _ = await self.lead()
        await manage(conv.id, "claim", self.db, self.agent)
        self.assertEqual(session.status, "handoff")
        self.assertTrue(session.state["_agent_takeover"])
        other = Agent(id=uuid4(), name="Other", role=AgentRole.AGENT)
        with self.assertRaises(HTTPException) as error:
            await manage(conv.id, "claim", self.db, other)
        self.assertEqual(error.exception.status_code, 409)
        await manage(conv.id, "resolve", self.db, self.agent)
        with self.assertRaises(HTTPException):
            await manage(conv.id, "release", self.db, self.agent)

    async def test_captured_advances_exclude_unverified_balance_and_repeat_payments(self):
        from app.models.order import Order, CardType
        from app.models.payment import Payment, PaymentType, TransactionStatus
        session, conv, customer = await self.lead()
        order = Order(id=uuid4(), customer_id=customer.id, conversation_id=conv.id, brand_id=BRAND_ID, amount=2999, card_type=CardType.MATTE_BLACK)
        self.db.add(order)
        await self.db.flush()
        stamp = datetime.now(timezone.utc)
        for kind, provider, verified in [(PaymentType.ADVANCE, "authorized", stamp),
                                          (PaymentType.ADVANCE, "captured", None),
                                          (PaymentType.BALANCE, "captured", stamp)]:
            self.db.add(Payment(order_id=order.id, brand_id=BRAND_ID, amount=1000, payment_type=kind,
                status=TransactionStatus.SUCCESS, verified_at=verified, gateway_response={"status":provider}, created_at=stamp))
        await self.db.flush()
        result = await overview(0, "all", "all", self.db, self.agent)
        self.assertEqual(result["totals"]["verified_advance_people"], 0)
        for _ in range(2):
            self.db.add(Payment(order_id=order.id, brand_id=BRAND_ID, amount=1000, payment_type=PaymentType.ADVANCE,
                status=TransactionStatus.SUCCESS, verified_at=stamp, gateway_response={"status":"captured"}, created_at=stamp))
        await self.db.flush()
        result = await overview(0, "all", "all", self.db, self.agent)
        self.assertEqual(result["totals"]["verified_advance_people"], 1)
