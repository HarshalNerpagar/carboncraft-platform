"""Outbound inbox routing regression tests; SQL runs only in disposable SQLite memory."""

import sqlite3
import unittest
from datetime import datetime, timedelta
from enum import Enum
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from sqlalchemy.dialects import sqlite

from app.models import Channel, Conversation, ConversationChannel, Customer, Message
from app.services.whatsapp_service import WhatsAppService


class RoutingDatabase:
    """Execute the real selection predicates and joins on tiny in-memory tables.

    ORM persistence is mocked; reads return fixture model objects by selected ID.
    No running application database, HTTP request, or message send is involved.
    """
    def __init__(self, records):
        self.sql = sqlite3.connect(":memory:")
        self.objects = {}
        self.added = []
        self.commit = AsyncMock()
        self.refresh = AsyncMock()
        for model in (Customer, Channel, Conversation):
            columns = ', '.join('"' + c.name + '"' for c in model.__table__.columns)
            self.sql.execute(f'CREATE TABLE {model.__tablename__} ({columns})')
        for record in records:
            self.objects[record.id.hex] = record
            values = {
                column.name: self.value(getattr(record, column.name, None))
                for column in record.__table__.columns
            }
            columns = ', '.join('"' + name + '"' for name in values)
            placeholders = ', '.join('?' for _ in values)
            self.sql.execute(
                f'INSERT INTO {record.__tablename__} ({columns}) VALUES ({placeholders})',
                tuple(values.values()),
            )

    @staticmethod
    def value(value):
        if isinstance(value, UUID):
            return value.hex
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, datetime):
            return value.isoformat()
        return value

    async def execute(self, query):
        compiled = query.compile(dialect=sqlite.dialect())
        params = tuple(self.value(compiled.params[key]) for key in compiled.positiontup)
        row = self.sql.execute(str(compiled), params).fetchone()
        found = self.objects[row[0]] if row else None
        return SimpleNamespace(scalar_one_or_none=lambda: found)

    def add(self, record):
        self.added.append(record)

    async def flush(self):
        for record in self.added:
            if record.id is None:
                record.id = uuid4()


class OutboundBrandRoutingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cc, self.mx = uuid4(), uuid4()
        self.customer = Customer(id=uuid4(), phone="+918149804558")
        self.cc_channel = Channel(id=uuid4(), brand_id=self.cc, is_active=True,
                                  channel_type=ConversationChannel.WHATSAPP,
                                  created_at=datetime(2026, 1, 1))
        self.mx_channel = Channel(id=uuid4(), brand_id=self.mx, is_active=True,
                                  channel_type=ConversationChannel.WHATSAPP,
                                  created_at=datetime(2026, 1, 1))

    def conversation(self, channel, days=0, **kwargs):
        return Conversation(
            id=uuid4(), customer_id=self.customer.id,
            channel=ConversationChannel.WHATSAPP, channel_id=channel.id,
            brand_id=kwargs.get("brand_id", channel.brand_id),
            started_at=datetime(2026, 9, 1) + timedelta(days=days),
        )

    async def log(self, records, brand=True):
        db = RoutingDatabase([self.customer, *records])
        self.addCleanup(db.sql.close)
        message = await WhatsAppService().log_outbound_message(
            db, customer_id=self.customer.id, content="Test confirmation",
            whatsapp_message_id="wamid.test", brand_id=self.cc if brand else None,
        )
        return db, message

    async def test_newer_other_brand_conversation_is_not_selected(self):
        cc_conversation = self.conversation(self.cc_channel)
        mx_conversation = self.conversation(self.mx_channel, days=1)
        db, message = await self.log([
            self.cc_channel, self.mx_channel, cc_conversation, mx_conversation,
        ])
        self.assertEqual(message.conversation_id, cc_conversation.id)
        self.assertEqual([type(record) for record in db.added], [Message])
        db.commit.assert_awaited_once()

    async def test_only_other_brand_conversation_creates_correct_brand_conversation(self):
        db, message = await self.log([
            self.cc_channel, self.mx_channel, self.conversation(self.mx_channel),
        ])
        conversation = next(record for record in db.added if isinstance(record, Conversation))
        self.assertEqual(conversation.brand_id, self.cc)
        self.assertEqual(conversation.channel_id, self.cc_channel.id)
        self.assertEqual(message.conversation_id, conversation.id)

    async def test_missing_requested_brand_channel_does_not_fall_back(self):
        db, message = await self.log([self.mx_channel, self.conversation(self.mx_channel)])
        self.assertIsNone(message)
        self.assertEqual(db.added, [])
        db.commit.assert_not_awaited()

    async def test_inconsistent_or_inactive_channel_is_not_reused(self):
        invalid = self.conversation(self.mx_channel, days=1, brand_id=self.cc)
        inactive = Channel(id=uuid4(), brand_id=self.cc, is_active=False,
                           channel_type=ConversationChannel.WHATSAPP,
                           created_at=datetime(2026, 1, 1))
        db, message = await self.log([
            self.cc_channel, self.mx_channel, inactive,
            invalid, self.conversation(inactive, days=2),
        ])
        conversation = next(record for record in db.added if isinstance(record, Conversation))
        self.assertEqual(message.conversation_id, conversation.id)
        self.assertEqual(conversation.channel_id, self.cc_channel.id)

    async def test_legacy_caller_without_brand_keeps_existing_selection(self):
        mx_conversation = self.conversation(self.mx_channel, days=1)
        _, message = await self.log([
            self.cc_channel, self.mx_channel, self.conversation(self.cc_channel), mx_conversation,
        ], brand=False)
        self.assertEqual(message.conversation_id, mx_conversation.id)


if __name__ == "__main__":
    unittest.main()
