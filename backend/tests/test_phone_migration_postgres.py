"""Exercise the real Alembic migration on a dedicated disposable PostgreSQL server.

Set PHONE_MIGRATION_TEST_URL to the isolated test container. Refuses other hosts.
All fixtures and schema changes roll back. Never uses application DATABASE_URL.
"""
import importlib.util
import os
from pathlib import Path
import unittest
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.exc import IntegrityError
from tests.test_phone_identity import wamid

URL = os.environ.get('PHONE_MIGRATION_TEST_URL')


@unittest.skipUnless(URL, 'requires an explicitly configured disposable PostgreSQL container')
class PhoneMigrationPostgresTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        if make_url(URL).host != 'carboncraft_phone_identity_test_db':
            raise RuntimeError('Refusing to run migration tests on a non-test database')
        self.engine = create_async_engine(URL)
        self.conn = await self.engine.connect()
        self.tx = await self.conn.begin()
        for ddl in (
            'CREATE TABLE customers (id uuid PRIMARY KEY, phone varchar(15) UNIQUE)',
            'CREATE TABLE conversations (id uuid PRIMARY KEY, customer_id uuid REFERENCES customers, channel text)',
            'CREATE TABLE messages (id uuid PRIMARY KEY, conversation_id uuid REFERENCES conversations, sender_type text, whatsapp_message_id text, failure_reason text)',
        ):
            await self.conn.execute(text(ddl))
        path = Path(__file__).resolve().parents[1] / 'alembic/versions/20260917_canonical_customer_phones.py'
        spec = importlib.util.spec_from_file_location('phone_migration', path)
        self.migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.migration)

    async def asyncTearDown(self):
        await self.tx.rollback()
        await self.conn.close()
        await self.engine.dispose()

    async def customer(self, phone, sender=None):
        cid, vid, mid = uuid4(), uuid4(), uuid4()
        await self.conn.execute(text('INSERT INTO customers VALUES (:id,:phone)'), {'id':cid,'phone':phone})
        await self.conn.execute(text("INSERT INTO conversations VALUES (:id,:cid,'whatsapp')"), {'id':vid,'cid':cid})
        if sender:
            await self.conn.execute(text("INSERT INTO messages (id,conversation_id,sender_type,whatsapp_message_id) VALUES (:id,:vid,'customer',:wamid)"), {'id':mid,'vid':vid,'wamid':wamid(sender)})
        return cid, vid, mid

    async def upgrade(self):
        def run(connection):
            with Operations.context(MigrationContext.configure(connection)):
                self.migration.upgrade()
        await self.conn.run_sync(run)

    async def test_repairs_in_place_and_enforces_future_writes(self):
        foreign = await self.customer('6591919195', '6591919195')
        indian = await self.customer('8149804558', '918149804558')
        await self.customer(None)
        await self.conn.execute(text("INSERT INTO messages VALUES (:id,:vid,'agent',NULL,'Not delivered — number may not be on WhatsApp')"), {'id': uuid4(), 'vid':foreign[1]})
        await self.upgrade()
        self.assertEqual(await self.conn.scalar(text("SELECT failure_reason FROM messages WHERE sender_type='agent'")), 'Not delivered — WhatsApp could not deliver (131026)')
        rows = dict((await self.conn.execute(text('SELECT id,phone FROM customers'))).all())
        self.assertEqual(rows[foreign[0]], '+6591919195')
        self.assertEqual(rows[indian[0]], '+918149804558')
        self.assertEqual(await self.conn.scalar(text('SELECT count(*) FROM messages m JOIN conversations v ON v.id=m.conversation_id JOIN customers c ON c.id=v.customer_id')), 3)
        for invalid in ('6591919195', '8149804558', '+006591919195', '+bad'):
            with self.subTest(phone=invalid):
                with self.assertRaises(IntegrityError):
                    async with self.conn.begin_nested():
                        await self.conn.execute(text('INSERT INTO customers VALUES (:id,:phone)'), {'id':uuid4(),'phone':invalid})
        # E.164 permits 15 digits PLUS the explicit '+' marker.
        await self.conn.execute(text('INSERT INTO customers VALUES (:id,:phone)'), {'id':uuid4(),'phone':'+123456789012345'})
        await self.upgrade_plan_noop()

    async def upgrade_plan_noop(self):
        from app.utils.phone_migration import EVIDENCE_QUERY, plan_customer_phones
        rows = (await self.conn.execute(text(EVIDENCE_QUERY))).mappings().all()
        self.assertEqual(plan_customer_phones(rows), [])

    async def test_collision_aborts_before_schema_or_data_changes(self):
        await self.customer('8149804558', '918149804558')
        await self.customer('918149804558', '918149804558')
        with self.assertRaisesRegex(ValueError, 'Identity collision'):
            await self.upgrade()
        self.assertEqual(await self.conn.scalar(text("SELECT character_maximum_length FROM information_schema.columns WHERE table_name='customers' AND column_name='phone'")), 15)
        self.assertEqual(await self.conn.scalar(text("SELECT count(*) FROM customers WHERE phone LIKE '+%'")), 0)


if __name__ == '__main__':
    unittest.main()
