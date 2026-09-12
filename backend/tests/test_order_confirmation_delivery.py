"""Isolated receipt tests; optional Redis integration uses a dedicated Unix socket.

REDIS_TEST_SOCKET must point to a disposable test server, never production Redis.
"""

import asyncio
import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import redis.asyncio as aioredis

from app.schemas.message import WhatsAppStatusUpdate
from app.services import message_status_service as service
from app.services import order_confirmation_delivery as tracking


class MessageStatusTests(unittest.IsolatedAsyncioTestCase):
    async def apply(self, message, status):
        db = AsyncMock()
        db.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: message)
        context = AsyncMock()
        context.__aenter__.return_value = db
        with patch.object(service, "async_session_maker", return_value=context), \
             patch.object(service, "record_confirmation_receipt", new_callable=AsyncMock) as receipt, \
             patch.object(service, "_broadcast_status_update", new_callable=AsyncMock) as broadcast:
            await service.process_message_statuses([WhatsAppStatusUpdate(
                id="wamid.test", status=status, timestamp="1789120000", recipient_id="test",
            )])
        return db, receipt, broadcast

    def message(self, **kwargs):
        values = dict(id=uuid4(), conversation_id=uuid4(), delivered_at=None,
                      read_at=None, failed_at=None, failure_reason=None)
        values.update(kwargs)
        return SimpleNamespace(**values)

    async def test_failure_after_delivery_is_ignored(self):
        message = self.message(delivered_at=datetime.now(timezone.utc))
        db, _, broadcast = await self.apply(message, "failed")
        self.assertIsNone(message.failed_at)
        db.commit.assert_not_awaited()
        broadcast.assert_not_awaited()

    async def test_read_clears_failure_and_backfills_delivery(self):
        message = self.message(failed_at=datetime.now(timezone.utc), failure_reason="old failure")
        db, _, broadcast = await self.apply(message, "read")
        self.assertIsNone(message.failed_at)
        self.assertIsNone(message.failure_reason)
        self.assertIsNotNone(message.delivered_at)
        self.assertIsNotNone(message.read_at)
        db.commit.assert_awaited_once()
        broadcast.assert_awaited_once()

    async def test_receipt_is_correlated_even_before_inbox_row_exists(self):
        _, receipt, broadcast = await self.apply(None, "failed")
        receipt.assert_awaited_once_with("wamid.test", "failed")
        broadcast.assert_not_awaited()


class TrackingAvailabilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_storage_or_cleanup_error_does_not_turn_accepted_send_into_failure(self):
        client = AsyncMock()
        client.eval.side_effect = ConnectionError("test unavailable")
        client.aclose.side_effect = ConnectionError("test cleanup failed")
        with patch.object(tracking.aioredis, "from_url", return_value=client):
            await tracking.register_confirmation_message("payment", "wamid")
            await tracking.register_card_details_message("order", "wamid", "claim")
            await tracking.record_confirmation_receipt("wamid", "failed")


@unittest.skipUnless(os.environ.get("REDIS_TEST_SOCKET"), "dedicated Redis test socket required")
class ConfirmationRedisTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.socket = os.environ["REDIS_TEST_SOCKET"]
        self.r = aioredis.Redis(unix_socket_path=self.socket, decode_responses=True)
        await self.r.flushdb()
        self.factory = patch.object(tracking.aioredis, "from_url", side_effect=lambda _: aioredis.Redis(
            unix_socket_path=self.socket, decode_responses=True,
        ))
        self.factory.start()

    async def asyncTearDown(self):
        self.factory.stop()
        await self.r.aclose()

    async def register(self, wamid="first"):
        await self.r.set("cc:rzp:confirm:payment", "1")
        await tracking.register_confirmation_message("payment", wamid)

    async def state(self):
        return await self.r.hgetall("cc:rzp:confirm-status:payment")

    async def test_acceptance_does_not_claim_delivery(self):
        await self.register()
        self.assertEqual(await self.state(), {"wamid": "first", "status": "accepted"})
        self.assertEqual(await self.r.get("cc:rzp:confirm:payment"), "first")

    async def test_failure_frees_exact_attempt(self):
        await self.register()
        await tracking.record_confirmation_receipt("first", "failed")
        self.assertEqual((await self.state())["status"], "failed")
        self.assertIsNone(await self.r.get("cc:rzp:confirm:payment"))

    async def test_early_failure_reconciles_on_registration(self):
        await tracking.record_confirmation_receipt("first", "failed")
        await self.register()
        self.assertEqual((await self.state())["status"], "failed")
        self.assertIsNone(await self.r.get("cc:rzp:confirm:payment"))

    async def test_old_failure_cannot_release_new_attempt(self):
        await self.register()
        await tracking.record_confirmation_receipt("first", "failed")
        await self.register("second")
        await tracking.record_confirmation_receipt("first", "failed")
        self.assertEqual(await self.r.get("cc:rzp:confirm:payment"), "second")
        self.assertEqual(await self.state(), {"wamid": "second", "status": "accepted"})

    async def test_old_failure_cannot_release_inflight_claim(self):
        await self.register()
        await tracking.record_confirmation_receipt("first", "failed")
        await self.r.set("cc:rzp:confirm:payment", "1")
        await tracking.record_confirmation_receipt("first", "failed")
        self.assertEqual(await self.r.get("cc:rzp:confirm:payment"), "1")

    async def test_read_is_terminal_even_with_late_failure(self):
        await self.register()
        for status in ("failed", "read", "failed", "sent", "delivered"):
            await tracking.record_confirmation_receipt("first", status)
        self.assertEqual((await self.state())["status"], "read")
        self.assertEqual(await self.r.get("cc:rzp:confirm:payment"), "first")

    async def test_unmatched_receipts_expire_quickly(self):
        await tracking.record_confirmation_receipt("unrelated", "delivered")
        self.assertLessEqual(await self.r.ttl("cc:order-confirm:receipt:unrelated"), 3600)
        self.assertEqual(await self.r.exists("cc:order-confirm:wamid:unrelated"), 0)

    async def test_registration_racing_failure_always_releases_matching_guard(self):
        for i in range(10):
            payment, wamid = f"race-{i}", f"wamid-{i}"
            await self.r.set(f"cc:rzp:confirm:{payment}", "1")
            await asyncio.gather(
                tracking.register_confirmation_message(payment, wamid),
                tracking.record_confirmation_receipt(wamid, "failed"),
            )
            self.assertIsNone(await self.r.get(f"cc:rzp:confirm:{payment}"))
            self.assertEqual(await self.r.hget(f"cc:rzp:confirm-status:{payment}", "status"), "failed")

    async def register_details(self, wamid="details-first", claim="claim-first"):
        await self.r.set("cc:cardreq:sent:order", claim)
        await tracking.register_card_details_message("order", wamid, claim)

    async def test_details_async_failure_releases_claim(self):
        await self.register_details()
        await tracking.record_confirmation_receipt("details-first", "failed")
        self.assertIsNone(await self.r.get("cc:cardreq:sent:order"))
        self.assertEqual(await self.r.hget("cc:cardreq:status:order", "status"), "failed")

    async def test_details_early_failure_reconciles(self):
        await tracking.record_confirmation_receipt("details-first", "failed")
        await self.register_details()
        self.assertIsNone(await self.r.get("cc:cardreq:sent:order"))
        self.assertEqual(await self.r.hget("cc:cardreq:status:order", "status"), "failed")

    async def test_details_old_failure_cannot_release_new_claim(self):
        await self.register_details()
        await tracking.record_confirmation_receipt("details-first", "failed")
        await self.register_details("details-second", "claim-second")
        await tracking.record_confirmation_receipt("details-first", "failed")
        self.assertEqual(await self.r.get("cc:cardreq:sent:order"), "claim-second")
        self.assertEqual(await self.r.hget("cc:cardreq:status:order", "wamid"), "details-second")

    async def test_details_forced_send_cannot_steal_another_claim(self):
        await self.register_details()
        # Even if a caller accidentally registers a forced send, its UUID does
        # not own the existing guard, so the atomic check rejects registration.
        await tracking.register_card_details_message("order", "forced", "claim-forced")
        await tracking.record_confirmation_receipt("forced", "failed")
        self.assertEqual(await self.r.get("cc:cardreq:sent:order"), "claim-first")
        self.assertEqual(await self.r.hget("cc:cardreq:status:order", "wamid"), "details-first")

    async def test_details_positive_receipt_remains_terminal(self):
        await self.register_details()
        for status in ("delivered", "read", "failed"):
            await tracking.record_confirmation_receipt("details-first", status)
        self.assertEqual(await self.r.get("cc:cardreq:sent:order"), "claim-first")
        self.assertEqual(await self.r.hget("cc:cardreq:status:order", "status"), "read")

    async def test_details_failure_cannot_release_new_inflight_claim(self):
        await self.register_details()
        await self.r.set("cc:cardreq:sent:order", "new-inflight-claim")
        await tracking.record_confirmation_receipt("details-first", "failed")
        self.assertEqual(await self.r.get("cc:cardreq:sent:order"), "new-inflight-claim")


if __name__ == "__main__":
    unittest.main()
