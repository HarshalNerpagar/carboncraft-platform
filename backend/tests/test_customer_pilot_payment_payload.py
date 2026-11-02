"""Offline payload contracts; no database, app startup or payment calls."""
import importlib
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import types
import unittest

from pydantic import ValidationError


# Relative imports resolve without executing the application's services/__init__.
_package = types.ModuleType("pilot_payment_payload_testpkg")
_package.__path__ = [str(Path(__file__).resolve().parents[1] / "app/services")]
sys.modules[_package.__name__] = _package
payload = importlib.import_module(_package.__name__ + ".customer_pilot_payment_payload")
_canonical = "app.services.customer_pilot_payment_payload"
_previous = sys.modules.get(_canonical)
sys.modules[_canonical] = payload
try:
    policy = importlib.import_module(_package.__name__ + ".customer_pilot_policy")
finally:
    if _previous is None:
        sys.modules.pop(_canonical, None)
    else:
        sys.modules[_canonical] = _previous


def quote(**changes):
    values = dict(tier="classic", service="full", custom=True, pickup=True,
                  discount=0, payment_plan="advance")
    return policy.compute_quote(policy.QuoteSpec(**(values | changes)))


def request(**changes):
    now = datetime(2026, 9, 29, 8, tzinfo=timezone.utc)
    values = dict(quote=quote(), customer_phone="919999999999",
                  address=payload.ShippingAddress(name="Test Recipient", address_line1="1 Test Street", address_line2=None, country="India",
                      city="Nashik", state="Maharashtra", postal_code="422001"),
                  payment_configuration="synthetic-test-gateway", reference_id="PILOT-test-001",
                  order_number="TEST-001", now=now, expires_at=now + timedelta(hours=24),
                  product_compliance=dict(country_of_origin="IN", importer_name="Test Importer",
                      importer_address=dict(address_line1="2 Test Road", city="Nashik", zone_code="MH",
                                            postal_code="422001", country_code="IN")))
    return payload.build_payment_payload(**(values | changes))


class NativePaymentPayloadTests(unittest.TestCase):
    def test_a_multi_card_request_names_every_card_and_charges_the_summed_advance_once_with_one_pickup(self):
        multi = quote(service="full", custom=False, pickup=True,
                      extra_cards=[dict(tier="classic", service="full", custom=True, mx_variant=None)])
        parameters = request(quote=multi)["interactive"]["action"]["parameters"]
        self.assertEqual(parameters["total_amount"]["value"], 2 * 100000 + 40000)
        item = parameters["order"]["items"][0]
        self.assertEqual(item["name"], "2 cards: Our design + Customised design: advance")
        self.assertEqual((item["quantity"], item["amount"]["value"]), (1, 200000))
        self.assertEqual(parameters["order"]["shipping"]["value"], 40000)

    def test_physical_goods_with_confirmed_beneficiary_and_current_gateway(self):
        result = request()
        self.assertEqual(result["to"], "919999999999")
        self.assertEqual(result["interactive"]["action"]["name"], "review_and_pay")
        p = result["interactive"]["action"]["parameters"]
        self.assertEqual(p["type"], "physical-goods")
        self.assertEqual(p["beneficiaries"][0]["postal_code"], "422001")
        self.assertNotIn("address_line2", p["beneficiaries"][0])
        self.assertNotIn("shipping_info", p)
        self.assertNotIn("payment_type", p)
        gateway = p["payment_settings"][0]["payment_gateway"]
        self.assertEqual(gateway["type"], "razorpay")
        self.assertEqual(gateway["configuration_name"], "synthetic-test-gateway")
        self.assertEqual(gateway["razorpay"]["receipt"], p["reference_id"])
        self.assertEqual(p["order"]["items"][0]["importer_address"]["address_line1"], "2 Test Road")

    def test_advance_charges_only_deposit_and_one_pickup(self):
        result = request()
        p = result["interactive"]["action"]["parameters"]
        self.assertEqual(p["total_amount"], {"value": 140000, "offset": 100})
        self.assertEqual(p["order"]["subtotal"]["value"], 100000)
        self.assertEqual(p["order"]["shipping"]["value"], 40000)
        body = result["interactive"]["body"]["text"]
        for expected in ["₹4,899", "Advance to confirm your order: ₹1,400", "Remaining ₹3,499 once your card is ready, before dispatch",
                         "Founder test", "Fulfilment is on hold"]:
            self.assertIn(expected, body)
        self.assertNotIn("confirmed", body)

    def test_all_supported_quote_variants_satisfy_provider_arithmetic(self):
        for tier, service in [("classic", "self"), ("classic", "full"), ("tapnpay", "full")]:
            for payment_plan in ["advance", "cod", "full"]:
                for pickup in ([False, True] if service == "full" else [False]):
                    for discount in ([0, 500] if tier == "classic" else [0]):
                        q = quote(tier=tier, service=service, custom=False, pickup=pickup,
                                  discount=discount, payment_plan=payment_plan)
                        result = request(quote=q)
                        p = result["interactive"]["action"]["parameters"]
                        o = p["order"]
                        item_sum = sum(x["amount"]["value"] * x["quantity"] for x in o["items"])
                        self.assertEqual(item_sum, o["subtotal"]["value"])
                        self.assertEqual(p["total_amount"]["value"], item_sum + o["tax"]["value"] + o["shipping"]["value"])
                        self.assertEqual(p["total_amount"]["value"], q.pay_now_paise)
                        self.assertLessEqual(len(result["interactive"]["body"]["text"]), 1024)
                        self.assertLessEqual(len(result["interactive"]["footer"]["text"]), 60)
                        self.assertNotIn("discount", o)  # Card amount is already net.

    def test_cod_surcharge_remains_in_later_balance(self):
        result = request(quote=quote(payment_plan="cod"))
        p = result["interactive"]["action"]["parameters"]
        self.assertEqual(p["total_amount"]["value"], 140000)
        body = result["interactive"]["body"]["text"]
        self.assertIn("Remaining ₹4,199 on delivery", body)
        self.assertIn("COD surcharge in remaining balance: ₹700", body)

    def test_production_request_is_concise_without_pilot_or_em_dash(self):
        result = request(fulfilment_hold=False)
        self.assertEqual(result['interactive']['footer']['text'], 'CarbonCraft')
        body = result['interactive']['body']['text']
        self.assertNotIn('Founder', body)
        self.assertNotIn('—', str(result))
        self.assertIn('Metal card: advance', str(result))

    def test_deferred_physical_advance_is_explicit_and_never_digital_or_fake_address(self):
        with self.assertRaises(ValueError):
            request(address=None)
        result = request(address=None, allow_deferred_address=True)
        parameters = result['interactive']['action']['parameters']
        self.assertEqual(parameters['type'], 'physical-goods')
        self.assertNotIn('beneficiaries', parameters)
        with self.assertRaises(ValueError):
            request(address=None, allow_deferred_address=True, quote=quote(payment_plan='full'))

    def test_tampered_quote_and_mutated_address_rejected(self):
        with self.assertRaises(ValueError):
            request(quote=replace(quote(), pay_now_paise=100))
        bad = payload.ShippingAddress.model_construct(name="Test", address_line1="X", address_line2=None, city="X",
            state="X", country="India", postal_code="bad")
        with self.assertRaises(ValidationError):
            request(address=bad)

    def test_address_validates_without_guessing_or_silent_truncation(self):
        valid = dict(name="Test", address_line1="X", address_line2=None, country="India", city="X", state="X", postal_code="422001")
        for change in [dict(country="US"), dict(postal_code="000000"), dict(city=""),
                       dict(address_line1="x" * 101), dict(name=" Test"), dict(state="A\nB"),
                       dict(name="A\u200bB"), dict(name="x" * 101), dict(extra="hidden")]:
            with self.subTest(change=change), self.assertRaises(ValidationError):
                payload.ShippingAddress(**(valid | change))

    def test_reference_phone_and_expiry_fail_closed(self):
        now = datetime(2026, 9, 29, 8, tzinfo=timezone.utc)
        for change in [dict(reference_id="x" * 36), dict(reference_id="foo/bar"),
                       dict(customer_phone="+919999999999"), dict(customer_phone="19999999999"),
                       dict(payment_configuration=""), dict(payment_configuration="not\nvalid"),
                       dict(expires_at=now + timedelta(hours=25)),
                       dict(expires_at=now + timedelta(seconds=299)),
                       dict(expires_at=now.replace(tzinfo=None))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                request(**change)

    def test_catalog_or_verified_compliance_required(self):
        with self.assertRaises(ValueError):
            request(product_compliance=None)
        with self.assertRaises(ValueError):
            request(catalog_id="1234", retailer_id="test-sku")
        result = request(product_compliance=None, catalog_id="1234", retailer_id="test-sku")
        order = result["interactive"]["action"]["parameters"]["order"]
        self.assertEqual(order["catalog_id"], "1234")
        self.assertEqual(order["items"][0]["retailer_id"], "test-sku")
        self.assertNotIn("importer_name", order["items"][0])


if __name__ == "__main__":
    unittest.main()
