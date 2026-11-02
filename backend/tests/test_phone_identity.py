"""International identity regressions. No network calls or production DB access."""
import base64
import unittest
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.utils.phone import (
    normalize_phone_for_db, normalize_whatsapp_id, to_wa_send_number, format_phone_display,
)
from app.utils.phone_migration import decode_legacy_sender, plan_customer_phones
from app.models import Customer
from app.services.whatsapp_service import WhatsAppService
from app.services.notification_service import NotificationService
from app.services import welcome_service
from app.services.whatsapp_payment_service import format_phone_number
from app.schemas.customer import CustomerCreate
from app.schemas.order import OrderCreate
from app.api.admin.whatsapp_payments import CreatePaymentOrderRequest, CreateAdvancePaymentRequest
from app.services.message_status_service import FAILURE_REASONS
from tests.test_outbound_brand_routing import RoutingDatabase


def wamid(phone):
    return 'wamid.' + base64.b64encode(b'\x1c\x18' + bytes([len(phone)]) + phone.encode() + b'\x15\x02random').decode()


class PhoneIdentityTests(unittest.TestCase):
    def test_provider_to_storage_to_send_preserves_all_international_lengths(self):
        for digits in ('6591919195', '4745924097', '9607590757', '3546111234',
                       '85251234567', '14155552671', '442079460123', '923318080180',
                       '393294971821', '918149804558', '919112345678', '123456789012345'):
            with self.subTest(digits=digits):
                stored = normalize_whatsapp_id(digits)
                self.assertEqual(stored, '+' + digits)
                self.assertEqual(normalize_phone_for_db(stored), stored)
                self.assertEqual(to_wa_send_number(stored), digits)
                self.assertEqual(format_phone_display(stored).replace(' ', ''), stored)
                self.assertEqual(format_phone_number(stored), digits)

    def test_same_ten_digits_are_distinct_provider_and_indian_human_inputs(self):
        self.assertEqual(normalize_whatsapp_id('6591919195'), '+6591919195')
        self.assertEqual(normalize_phone_for_db('6591919195'), '+916591919195')
        self.assertEqual(normalize_phone_for_db('+65 9191 9195'), '+6591919195')
        self.assertEqual(normalize_phone_for_db('0065 9191 9195'), '+6591919195')

    def test_human_indian_formats_converge_and_are_idempotent(self):
        for value in ('8149804558', '08149804558', '918149804558', '+91 81498-04558', '00918149804558'):
            result = normalize_phone_for_db(value)
            self.assertEqual(result, '+918149804558')
            self.assertEqual(normalize_phone_for_db(result), result)

    def test_ambiguous_stored_values_cannot_be_sent(self):
        for value in ('6591919195', '8149804558', '', None, '+', '+006591919195', '+1234567890123456', '+65bad91919195'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                to_wa_send_number(value)

    def test_malformed_human_numbers_are_rejected_instead_of_salvaging_digits(self):
        for value in ('', 'phone6591919195', '+65+91919195', '++6591919195', '１２３４５６７８９０', '+123', '4745924097'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_phone_for_db(value)

    def test_human_api_boundaries_keep_international_country(self):
        self.assertEqual(CustomerCreate(phone='+65 9191 9195').phone, '+6591919195')
        self.assertEqual(OrderCreate(customer_phone='+65 9191 9195', card_type='matte_black').customer_phone, '+6591919195')
        common = dict(customer_phone='+65 9191 9195', customer_name='Test', product_type='matte_black_metal')
        self.assertEqual(CreatePaymentOrderRequest(**common, amount=2999).customer_phone, '+6591919195')
        self.assertEqual(CreateAdvancePaymentRequest(**common, advance_amount=1000, total_amount=2999).customer_phone, '+6591919195')

    def test_delivery_failure_does_not_claim_customer_is_off_whatsapp(self):
        self.assertIn('131026', FAILURE_REASONS[131026])
        self.assertNotIn('number may not be', FAILURE_REASONS[131026])


class MigrationPlanTests(unittest.TestCase):
    def row(self, old, *identities, id='customer-1'):
        return {'id': id, 'phone': old, 'wamids': [wamid(p) for p in identities]}

    def test_existing_history_repairs_short_foreign_and_preserves_indian(self):
        rows = [self.row('6591919195', '6591919195'),
                self.row('8149804558', '918149804558', id='customer-2')]
        changes = plan_customer_phones(rows)
        self.assertEqual([c['new'] for c in changes], ['+6591919195', '+918149804558'])
        self.assertEqual([c['id'] for c in changes], ['customer-1', 'customer-2'])

    def test_distinct_identities_with_same_local_digits_are_not_merged(self):
        changes = plan_customer_phones([
            self.row('6591919195', '6591919195'),
            self.row('916591919195', '916591919195', id='customer-2'),
        ])
        self.assertEqual([c['new'] for c in changes], ['+6591919195', '+916591919195'])

    def test_mixed_identity_and_duplicate_destination_abort(self):
        for rows in ([self.row('6591919195', '6591919195', '916591919195')],
                     [self.row('8149804558', '918149804558'), self.row('918149804558', id='customer-2')],
                     [self.row('8149804558', '6591919195')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                plan_customer_phones(rows)

    def test_unverified_legacy_numbers_preserve_old_meaning_and_plan_is_idempotent(self):
        changes = plan_customer_phones([self.row('8149804558'), self.row('923318080180', id='customer-2')])
        self.assertEqual([c['new'] for c in changes], ['+918149804558', '+923318080180'])
        self.assertEqual(plan_customer_phones([self.row('+6591919195', '6591919195')]), [])

    def test_decoder_never_uses_arbitrary_digit_runs(self):
        self.assertEqual(decode_legacy_sender(wamid('6591919195')), '6591919195')
        for raw in (b'junk6591919195', b'\x1c\x18\x0c6591919195', b'\x1c\x18\x036591919195'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_legacy_sender('wamid.' + base64.b64encode(raw).decode())


class IdentityFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_inbound_lookup_selects_exact_foreign_identity_not_indian_collision(self):
        foreign = Customer(id=uuid4(), phone='+6591919195', name='Foreign')
        indian = Customer(id=uuid4(), phone='+916591919195', name='Indian')
        db = RoutingDatabase([foreign, indian])
        self.addCleanup(db.sql.close)
        for identity, expected in (('6591919195', foreign), ('916591919195', indian)):
            found, created = await WhatsAppService().get_or_create_customer(db, identity)
            self.assertIs(found, expected)
            self.assertFalse(created)
        self.assertEqual(db.added, [])

    async def test_new_foreign_sender_does_not_reuse_indian_suffix_match(self):
        indian = Customer(id=uuid4(), phone='+916591919195', name='Indian')
        db = RoutingDatabase([indian])
        self.addCleanup(db.sql.close)
        found, created = await WhatsAppService().get_or_create_customer(db, '6591919195', 'Foreign')
        self.assertTrue(created)
        self.assertEqual(found.phone, '+6591919195')
        self.assertEqual(indian.phone, '+916591919195')

    async def test_dashboard_reply_targets_exact_identity_and_keeps_conversation(self):
        from datetime import datetime, timezone
        from app.api.admin import conversations as api
        from app.models import MessageType, ConversationChannel
        from app.services.conversation_lock_service import conversation_lock_service
        cid = uuid4()
        conv = NS(id=cid, customer_id=uuid4(), customer=NS(phone='+6591919195'),
                  channel_account=NS(channel_type=ConversationChannel.WHATSAPP),
                  first_agent_response_at=None, assigned_to_id=None)
        message = NS(id=uuid4(), conversation_id=cid, content='Test reply',
                     message_type=MessageType.TEXT, created_at=datetime.now(timezone.utc),
                     delivered_at=None, read_at=None, failed_at=None, failure_reason=None,
                     delivery_status='sent')
        db = NS(execute=AsyncMock(return_value=NS(scalar_one_or_none=lambda: conv)), commit=AsyncMock())
        client = NS(send_text_message=AsyncMock(return_value={'messages': [{'id': 'test'}]}))
        from app.services import customer_pilot_manual_send as manual_send
        with patch.object(api, 'whatsapp_client_for', return_value=client), \
             patch.object(manual_send, 'begin', AsyncMock(return_value=None)), \
             patch.object(api.whatsapp_service, 'save_message', AsyncMock(return_value=message)) as save, \
             patch.object(conversation_lock_service, 'can_agent_send_message', AsyncMock(return_value=(True, None))), \
             patch.object(conversation_lock_service, 'acquire_lock', AsyncMock()), \
             patch.object(api.connection_manager, 'broadcast_new_message', AsyncMock()):
            result = await api.send_message(str(cid), api.SendMessageRequest(content='Test reply'),
                                            db, NS(id=uuid4(), name='Test agent'))
        self.assertEqual(client.send_text_message.await_args.kwargs['to'], '6591919195')
        self.assertEqual(save.await_args.kwargs['conversation_id'], cid)
        self.assertEqual(result['conversation_id'], str(cid))

    async def test_transport_payload_keeps_provider_digits_for_text_and_media(self):
        import json
        import httpx
        import importlib
        transport = importlib.import_module("app.integrations.whatsapp_client")
        payloads = []
        def respond(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={'messages': [{'id': 'test'}]})
        client = transport.WhatsAppClient(phone_number_id='test', access_token='test')
        def pooled(**kwargs):
            return httpx.AsyncClient(transport=httpx.MockTransport(respond))
        with patch.object(transport, 'pooled_client', pooled):
            await client.send_text_message(to='6591919195', message='Test')
            await client.send_template_message(to='6591919195', template_name='test')
            await client.send_image(to='6591919195', image_url='https://example.com/test.jpg')
        self.assertEqual([p['to'] for p in payloads], ['6591919195'] * 3)

    async def test_order_tracking_rejects_same_suffix_in_another_country(self):
        from app.api.website import orders as api
        service = NS(get_order_by_number=AsyncMock(return_value=NS(shipping_phone='+6591919195')))
        with patch.object(api, 'OrderService', return_value=service):
            result = await api.track_order(api.OrderTrackRequest(orderNumber='TEST', phone='+916591919195'), object())
        self.assertFalse(result.success)
        self.assertEqual(result.message, 'Phone number does not match order')

    async def test_confirmation_does_not_reinterpret_international_digits_between_helpers(self):
        service = NotificationService.__new__(NotificationService)
        service.whatsapp = NS(send_template_message=AsyncMock(return_value={'messages': [{'id': 'test'}]}))
        service._save_outbound_message = AsyncMock()
        ok = await service.send_order_confirmation(
            phone='+6591919195', customer_name='Test', order_number='TEST', product_name='Card',
            amount=Decimal(1000), payment_type='advance', card_link_token='test-token', db=object(),
        )
        self.assertTrue(ok)
        self.assertEqual(service.whatsapp.send_template_message.await_args.kwargs['to'], '6591919195')
        self.assertEqual(service._save_outbound_message.await_args.kwargs['phone'], '+6591919195')

    async def test_welcome_uses_full_foreign_identity_for_every_card(self):
        client = NS(send_cta_url=AsyncMock(return_value={'messages': [{'id': 'test'}]}))
        with patch.object(welcome_service, 'whatsapp_client_for', return_value=client), \
             patch.object(welcome_service, '_log_and_broadcast', AsyncMock()):
            await welcome_service._send_wa_welcome(
                None, None, NS(), NS(phone='+6591919195'), NS(id=uuid4()), NS(slug='metalexpress'),
            )
        self.assertGreater(client.send_cta_url.await_count, 0)
        self.assertTrue(all(c.kwargs['to'] == '6591919195' for c in client.send_cta_url.await_args_list))


if __name__ == '__main__':
    unittest.main()
