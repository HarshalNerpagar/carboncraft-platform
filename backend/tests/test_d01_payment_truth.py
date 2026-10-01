"""Isolated D01 unit tests: no app startup, database fixtures, network or real sends.

Run directly with `python -m unittest discover -s tests -p test_d01_payment_truth.py`.
Supply development DATABASE_URL/SECRET_KEY pointing at a non-routable test host.
"""

import asyncio
import hashlib
import hmac
import json
import unittest
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from pydantic import ValidationError

from app.api.website import orders as api
from app.api.webhooks import razorpay as webhook
from app.models.order import Order, OrderSource, OrderStatus, PaymentStatus, ServiceType
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.schemas.acquisition import WebsiteAcquisition
from app.services.order_service import OrderService
from app.services.payment_service import PaymentService


def brand(slug="carboncraft"):
    return SimpleNamespace(id=uuid4(), slug=slug, name="Test brand", color="#000", order_prefix="CC")


def order(b=None):
    return Order(
        id=uuid4(), brand_id=(b or brand()).id, customer_id=uuid4(),
        order_number="CC-2609-9999", source=OrderSource.WEBSITE,
        status=OrderStatus.PENDING, payment_status=PaymentStatus.PENDING,
        amount=Decimal("2999"), advance_amount=Decimal("1000"),
        advance_paid=Decimal("0"), balance_paid=Decimal("0"),
        razorpay_order_id="order_test", razorpay_payment_id="pay_test",
        shipping_phone=None, shipping_name="Test", card_design="Test design",
        service_type=ServiceType.FULL_SERVICE,
        flagged_for_review=False, flag_reason=None, acquisition=None,
    )


def payment(o, **kwargs):
    values = dict(
        id=uuid4(), order_id=o.id, brand_id=o.brand_id, amount=Decimal("1000"),
        status=TransactionStatus.SUCCESS, payment_type=PaymentType.ADVANCE,
        verified_at=datetime.now(), razorpay_payment_id="pay_test",
        razorpay_order_id="order_test", gateway_response=provider(),
    )
    values.update(kwargs)
    return Payment(**values)


def provider(**kwargs):
    return dict(status="captured", currency="INR", order_id="order_test", amount=100000, **kwargs)


def payload(**kwargs):
    values = dict(
        customerName="Test", whatsappNumber="9000000000", service="full-service",
        paymentOption="advance", tier="classic", razorpayPaymentId="pay_test",
        razorpayOrderId="order_test", razorpaySignature="test_signature",
        product={"name": "Test design", "price": 3499},
        paymentDetails={"price": 3499, "total": 3499, "payNow": 1000},
        acquisition={"experiment": "D01", "arm": "prospecting", "ad_id": "123", "provenance": "website_click"},
    )
    values.update(kwargs)
    return api.WebsiteOrderCreate(**values)


class AttributionTests(unittest.TestCase):
    def test_bounded_unknown_and_provenance(self):
        self.assertIsNone(WebsiteAcquisition().attribution_dict())
        with self.assertRaises(ValidationError):
            WebsiteAcquisition(ad_id="x" * 65)
        with self.assertRaises(ValidationError):
            WebsiteAcquisition(provenance="native_meta_referral")
        self.assertNotIn("card_number", WebsiteAcquisition(ad_id="1", card_number="not stored").attribution_dict())

    def test_builder_and_stash_roundtrip_preserve_acquisition(self):
        b = brand()
        for data in (payload(), api.WebsiteOrderCreate.model_validate_json(payload().model_dump_json())):
            built = api._build_website_order_create(data, b, "Test", "9000000000", None)
            self.assertEqual(built.acquisition.ad_id, "123")
            self.assertTrue(built.website_payment_unverified)
            self.assertEqual(built.website_advance_amount, Decimal("1000"))
        legacy = api._build_website_order_create(payload(acquisition=None, campaign="legacy"), b, "Test", None, None)
        self.assertEqual(legacy.acquisition.utm_campaign, "legacy")
        other = api._build_website_order_create(payload(), brand("metalexpress"), "Test", None, None)
        self.assertFalse(other.website_payment_unverified)

    def test_d02_content_and_exact_identity_survive_stash_roundtrip(self):
        for content in ("ace-control", "trader-challenger"):
            acquisition={"experiment":"D02","arm":"prospecting","campaign_id":"100",
                "adset_id":"200","ad_id":"300","utm_campaign":"cc-web-d02",
                "utm_content":content,"first_touch_at":"2026-09-14T02:00:00Z",
                "provenance":"website_click"}
            data=payload(acquisition=acquisition)
            restored=api.WebsiteOrderCreate.model_validate_json(data.model_dump_json())
            built=api._build_website_order_create(restored,brand(),"Test",None,None)
            self.assertEqual(built.acquisition.attribution_dict(),acquisition)

    def test_enrichment_preserves_first_touch_and_paid_state(self):
        o = order()
        o.acquisition = {"experiment": "D01", "ad_id": "original"}
        o.status = OrderStatus.SHIPPED
        o.payment_status = PaymentStatus.FULLY_PAID
        o.advance_paid = Decimal("1000")
        o.balance_paid = Decimal("1999")
        OrderService(None)._enrich_order(o, dict(
            acquisition={"ad_id": "new"}, status=OrderStatus.PENDING,
            payment_status=PaymentStatus.PENDING, advance_paid=Decimal("0"),
        ))
        self.assertEqual(o.acquisition["ad_id"], "original")
        self.assertEqual(o.status, OrderStatus.SHIPPED)
        self.assertEqual(o.payment_status, PaymentStatus.FULLY_PAID)
        self.assertEqual(o.advance_paid, Decimal("1000"))

    def test_cross_brand_order_reuse_rejected(self):
        with self.assertRaises(ValueError):
            OrderService._check_existing_brand(order(), uuid4())


class CapturedValidationTests(unittest.TestCase):
    def test_valid_deposit_and_rejected_provider_mismatches(self):
        o = order()
        PaymentService._validate_captured_checkout(o, PaymentType.ADVANCE, "order_test", Decimal("1000"), provider())
        cases = [
            (Decimal("1000"), {**provider(), "status": "authorized"}),
            (Decimal("1000"), {**provider(), "status": "failed"}),
            (Decimal("1000"), {**provider(), "currency": "USD"}),
            (Decimal("1000"), {**provider(), "order_id": "another_order"}),
            (Decimal("100"), provider()),
        ]
        for amount, raw in cases:
            with self.subTest(raw=raw, amount=amount), self.assertRaises(ValueError):
                PaymentService._validate_captured_checkout(o, PaymentType.ADVANCE, "order_test", amount, raw)


class LockedDatabase:
    """Small state fake exercising service order-lock/recheck ordering."""
    def __init__(self, state):
        self.state, self.holds_lock = state, False

    async def execute(self, query):
        if query._for_update_arg is not None:
            await self.state.lock.acquire()
            self.holds_lock = True
        return SimpleNamespace(scalar_one_or_none=lambda: self.state.order)

    def add(self, p):
        p.id = p.id or uuid4()
        self.state.payments.append(p)

    async def commit(self):
        if self.holds_lock:
            self.holds_lock = False
            self.state.lock.release()

    async def refresh(self, p):
        return None


class PaymentServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_create_with_provider_id_stays_provisional(self):
        b = brand()
        data = api._build_website_order_create(payload(), b, "Test", None, None)
        data.customer_id = uuid4()
        db = AsyncMock()
        result = SimpleNamespace(
            scalar_one_or_none=lambda: b,
            scalars=lambda: SimpleNamespace(first=lambda: None),
        )
        db.execute.return_value = result
        added = []

        def add(row):
            row.id = row.id or uuid4()
            added.append(row)

        db.add = add
        service = OrderService(db)
        service.generate_order_number = AsyncMock(return_value="CC-2609-9999")
        with patch("app.services.order_service.score_order_event", new=AsyncMock()):
            created = await service.create_order(data)
        self.assertEqual(created.status, OrderStatus.PENDING)
        self.assertEqual(created.payment_status, PaymentStatus.PENDING)
        self.assertEqual(created.advance_paid, Decimal("0"))
        self.assertIsNone(created.confirmed_at)
        self.assertEqual(created.acquisition["ad_id"], "123")

    async def test_concurrent_callback_and_webhook_record_once(self):
        o = order()
        state = SimpleNamespace(order=o, lock=asyncio.Lock(), payments=[])

        async def duplicate(_):
            await asyncio.sleep(0)
            return state.payments[0] if state.payments else None

        services = [PaymentService(LockedDatabase(state)) for _ in range(2)]
        for service in services:
            service._check_duplicate_payment = AsyncMock(side_effect=duplicate)
            service.verify_payment_signature = lambda *_: True
            service._verify_razorpay_amount = lambda *_: (Decimal("1000"), PaymentMethod.UPI, provider())
        with patch("app.services.payment_service.score_order_event", new=AsyncMock()):
            results = await asyncio.gather(*[
                service.record_website_payment(o.id, Decimal("1000"), PaymentType.ADVANCE,
                    "pay_test", "order_test", "signature", require_captured=True)
                for service in services
            ])
        self.assertEqual(len(state.payments), 1)
        self.assertEqual(results[0].id, results[1].id)
        self.assertEqual(o.advance_paid, Decimal("1000"))
        self.assertEqual(o.status, OrderStatus.CONFIRMED)

    async def test_duplicate_from_other_order_is_rejected(self):
        o = order()
        state = SimpleNamespace(order=o, lock=asyncio.Lock(), payments=[])
        service = PaymentService(LockedDatabase(state))
        service._check_duplicate_payment = AsyncMock(return_value=payment(order()))
        with self.assertRaises(ValueError):
            await service.record_website_payment(o.id, Decimal("1000"), PaymentType.ADVANCE,
                "pay_test", "order_test", "signature", require_captured=True)
        self.assertEqual(state.payments, [])

    async def test_invalid_signature_never_records_payment(self):
        o = order()
        state = SimpleNamespace(order=o, lock=asyncio.Lock(), payments=[])
        service = PaymentService(LockedDatabase(state))
        service._check_duplicate_payment = AsyncMock(return_value=None)
        service.verify_payment_signature = lambda *_: False
        with self.assertRaises(ValueError):
            await service.record_website_payment(o.id, Decimal("1000"), PaymentType.ADVANCE,
                "pay_test", "order_test", "bad_signature", require_captured=True)
        self.assertEqual(state.payments, [])
        self.assertEqual(o.advance_paid, Decimal("0"))

    async def test_duplicate_cannot_bypass_signature_verification(self):
        o = order()
        state = SimpleNamespace(order=o, lock=asyncio.Lock(), payments=[payment(o)])
        service = PaymentService(LockedDatabase(state))
        service._check_duplicate_payment = AsyncMock(return_value=state.payments[0])
        service.verify_payment_signature = lambda *_: False
        with self.assertRaises(ValueError):
            await service.record_website_payment(o.id, Decimal("1000"), PaymentType.ADVANCE,
                "pay_test", "order_test", "bad_signature", require_captured=True)
        service._check_duplicate_payment.assert_not_called()


class ApiTruthTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Legacy checkout has no additive durable intent; payment truth stays unchanged.
        self.enterContext(patch("app.services.journey_checkout.by_provider", new=AsyncMock(return_value=None)))

    async def test_balance_returns_cash_without_first_paid_event(self):
        b = brand()
        o, db = order(b), AsyncMock()
        signature = hmac.new(api.settings.razorpay_key_secret.encode(),
            b"balance_test|pay_test", hashlib.sha256).hexdigest()
        data = api.BalancePaymentSubmit(orderNumber=o.order_number,
            razorpayPaymentId="pay_test", razorpayOrderId="balance_test", razorpaySignature=signature)
        p = payment(o, payment_type=PaymentType.BALANCE, amount=Decimal("1999"),
            gateway_response={**provider(), "order_id": "balance_test", "amount": 199900})
        with patch.object(api, "OrderService") as orders, \
            patch.object(PaymentService, "record_payment_link_paid", new=AsyncMock(return_value=p)):
            orders.return_value.get_order_by_number = AsyncMock(return_value=o)
            response = await api.record_website_balance_payment(data, db, b)
        self.assertTrue(response["payment_verified"])
        self.assertEqual(response["verified_amount"], 1999)
        self.assertNotIn("first_paid_event_id", response)

    async def test_uncaptured_balance_does_not_report_verified_cash(self):
        b = brand()
        o, db = order(b), AsyncMock()
        signature = hmac.new(api.settings.razorpay_key_secret.encode(),
            b"balance_test|pay_test", hashlib.sha256).hexdigest()
        data = api.BalancePaymentSubmit(orderNumber=o.order_number,
            razorpayPaymentId="pay_test", razorpayOrderId="balance_test", razorpaySignature=signature)
        p = payment(o, payment_type=PaymentType.BALANCE, amount=Decimal("1999"),
            gateway_response={**provider(), "status": "authorized", "order_id": "balance_test", "amount": 199900})
        with patch.object(api, "OrderService") as orders, \
            patch.object(PaymentService, "record_payment_link_paid", new=AsyncMock(return_value=p)):
            orders.return_value.get_order_by_number = AsyncMock(return_value=o)
            response = await api.record_website_balance_payment(data, db, b)
        self.assertEqual(response.status_code, 202)
        self.assertFalse(json.loads(response.body)["payment_verified"])

    async def test_missing_payment_never_creates_order(self):
        with patch.object(api, "OrderService") as service:
            response = await api.create_website_order(payload(razorpaySignature=None), AsyncMock(), brand())
        self.assertEqual(response.status_code, 400)
        self.assertFalse(json.loads(response.body)["payment_verified"])
        service.assert_not_called()

    async def test_verification_failure_never_confirms_or_emits_success(self):
        b, db = brand(), AsyncMock()
        o = order(b)
        for error in [ValueError("Invalid signature"), ValueError("capture pending"), TimeoutError("unavailable")]:
            with self.subTest(error=error), \
                patch.object(api, "OrderService") as orders, \
                patch.object(api, "PaymentService") as payments, \
                patch.object(api, "_link_custom_uploads", new=AsyncMock()), \
                patch.object(api, "_attach_product_image", new=AsyncMock()), \
                patch.object(api, "_send_order_confirmation_notification", new=AsyncMock()) as notify:
                orders.return_value.create_order = AsyncMock(return_value=o)
                payments.return_value.record_website_payment = AsyncMock(side_effect=error)
                response = await api.create_website_order(payload(), db, b)
                self.assertEqual(response.status_code, 202)
                body = json.loads(response.body)
                self.assertFalse(body["success"])
                self.assertFalse(body["payment_verified"])
                self.assertNotIn("first_paid_event_id", body)
                notify.assert_not_called()
        self.assertEqual(o.advance_paid, Decimal("0"))

    async def test_verified_success_uses_provider_cash_and_stable_event(self):
        b, o, db = brand(), order(), AsyncMock()
        with patch.object(api, "OrderService") as orders, \
            patch.object(api, "PaymentService") as payments, \
            patch.object(api, "_link_custom_uploads", new=AsyncMock()), \
            patch.object(api, "_attach_product_image", new=AsyncMock()), \
            patch.object(api, "_send_order_confirmation_notification", new=AsyncMock()), \
            patch.object(api, "_make_order_token", return_value="test"), \
            patch.object(api, "_make_card_link_token", return_value="test"):
            orders.return_value.create_order = AsyncMock(return_value=o)
            payments.return_value.record_website_payment = AsyncMock(return_value=payment(o))
            responses = [await api.create_website_order(payload(paymentDetails={"price":3499,"total":3499,"payNow":1}), db, b) for _ in range(2)]
            await asyncio.sleep(0)
        self.assertTrue(responses[0].payment_verified)
        self.assertEqual(responses[0].verified_amount, 1000)
        self.assertEqual(responses[0].first_paid_event_id, responses[1].first_paid_event_id)
        self.assertEqual(responses[0].first_paid_event_id, f"cc-first-paid-{o.id}")

    async def test_webhook_repairs_existing_provisional_order(self):
        b, o, db = brand(), order(), AsyncMock()
        db.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: b)
        with patch("app.services.payment_service.PaymentService") as payments, \
            patch.object(api, "_send_order_confirmation_notification", new=AsyncMock()) as notify:
            payments.return_value.record_website_payment = AsyncMock(return_value=payment(o))
            result = await webhook._reconcile_existing_website_order(db, o, "pay_test", "order_test")
            self.assertTrue(result)
            self.assertTrue(payments.return_value.record_website_payment.call_args.kwargs["require_captured"])
            notify.assert_not_called()  # This synthetic order deliberately has no contact.

    async def test_webhook_recovery_failure_does_not_notify(self):
        b, o, db = brand(), order(), AsyncMock()
        o.shipping_phone = "9000000000"
        db.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: b)
        with patch("app.services.payment_service.PaymentService") as payments, \
            patch.object(api, "_send_order_confirmation_notification", new=AsyncMock()) as notify:
            payments.return_value.record_website_payment = AsyncMock(side_effect=ValueError("capture pending"))
            with self.assertRaises(ValueError):
                await webhook._reconcile_existing_website_order(db, o, "pay_test", "order_test")
            notify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
