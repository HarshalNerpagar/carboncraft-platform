"""Offline financial-contract tests; no gateway, database or customer sends."""
import asyncio
import base64
import hashlib
import hmac
import json
import time
import unittest
from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from fastapi import HTTPException
from app.api.website import orders as api
from app.services.advance_offer import EXPERIMENT, MAX_AGE, resolve_deposit, verify_offer
from app.services.payment_service import PaymentService
from app.models.payment import PaymentType
from app.services import journey_checkout

SECRET = "isolated-advance-test-secret"
def offer(variant="treatment_500", age=0):
    payload = base64.urlsafe_b64encode(json.dumps({"experiment":EXPERIMENT,"variant":variant,"visitor_id":str(uuid4()),"issued_at":int(time.time())-age}, separators=(",",":")).encode()).decode().rstrip("=")
    signature = hmac.new(SECRET.encode(), ("carboncraft-advance-offer-v1:"+payload).encode(), hashlib.sha256).hexdigest()
    return {"token":payload+"."+signature}

def cart(variant="treatment_500", full=False, pickup=False):
    price=3499 if full else 2999
    return {"kind":"catalog","tier":"classic","method":"full" if full else "self","service":"full-service" if full else "diy","market":"IN","currency":"INR","paymentOption":"advance","needsPickup":pickup,"product":{"id":"cc-n365","name":"Test design","price":price},"paymentDetails":{"price":price,"total":price+(400 if pickup else 0),"discount":0,"payNow":(500 if variant=="treatment_500" else 1000)+(400 if pickup else 0)},"advance_offer":offer(variant)}

class AdvanceContractTests(unittest.TestCase):
    def test_both_arms_full_service_pickup_and_remaining_total(self):
        for variant in ("control_1000","treatment_500"):
            for full,pickup in ((False,False),(True,False),(True,True)):
                c=cart(variant,full,pickup)
                with patch.object(api.settings,"website_api_key",SECRET):
                    built=api._build_website_order_create(api.WebsiteOrderCreate(**c),SimpleNamespace(slug="carboncraft",id=uuid4()),"Test",None,None)
                self.assertEqual(built.subtotal,Decimal(str(c["paymentDetails"]["total"])))
                self.assertEqual(built.website_advance_amount,Decimal(str(c["paymentDetails"]["payNow"])))
                self.assertEqual(built.subtotal-built.website_advance_amount,Decimal(str(c["product"]["price"]-(500 if variant=="treatment_500" else 1000))))

    def test_custom_cod_and_tap_keep_their_deposits(self):
        for changed,expected in (({"kind":"custom"},1000),({"paymentOption":"cod"},1000),({"tier":"tapnpay"},2000)):
            c=cart();c.update(changed)
            self.assertEqual(resolve_deposit(c,"carboncraft",SECRET),Decimal(expected))
        c=cart();c["paymentOption"]="cod";c["paymentDetails"]["payNow"]=1000
        with patch.object(api.settings,"website_api_key",SECRET):
            built=api._build_website_order_create(api.WebsiteOrderCreate(**c),SimpleNamespace(slug="carboncraft",id=uuid4()),"Test",None,None)
        self.assertEqual(built.subtotal,Decimal("3399"))
        self.assertEqual(built.website_advance_amount,Decimal("1000"))

    def test_legacy_quote_and_stashed_callback_do_not_get_repriced(self):
        c=cart("control_1000");c.pop("advance_offer")
        self.assertEqual(resolve_deposit(c,"carboncraft",SECRET),Decimal("1000"))
        original=cart(); original["advance_offer"]=offer(age=MAX_AGE+1)
        intent=SimpleNamespace(cart=original)
        incoming=cart("control_1000");incoming["razorpayOrderId"]="order_test"
        restored=journey_checkout.restore_callback_cart(intent,incoming)
        self.assertEqual(restored["paymentDetails"]["payNow"],500)
        self.assertEqual(resolve_deposit(restored,"carboncraft",SECRET,check_age=False),Decimal("500"))
        with self.assertRaises(ValueError):resolve_deposit(original,"carboncraft",SECRET)

    def test_tampering_cross_brand_and_wrong_total_rejected(self):
        c=cart();bad=deepcopy(c);bad["advance_offer"]["token"]+="x"
        with self.assertRaises(ValueError):resolve_deposit(bad,"carboncraft",SECRET)
        for key in ("price","total","payNow","discount"):
            bad=deepcopy(c);bad["paymentDetails"][key]+=1
            with self.assertRaises(ValueError):resolve_deposit(bad,"carboncraft",SECRET)
        for changed in ({"service":"full-service"},{"method":"full"},{"needsPickup":True},{"market":"AE"},{"currency":"AED"}):
            bad=deepcopy(c);bad.update(changed)
            with self.assertRaises(ValueError):resolve_deposit(bad,"carboncraft",SECRET)
        with self.assertRaises(ValueError):resolve_deposit(c,"metalexpress",SECRET)

    def test_claim_metadata_is_derived_from_signature(self):
        value=offer();value.update(variant="control_1000",visitor_id="fake")
        self.assertEqual(verify_offer(value,SECRET)["variant"],"treatment_500")

    def test_capture_matches_actual_500_and_pending_never_qualifies(self):
        o=SimpleNamespace(amount=Decimal("2999"),advance_amount=Decimal("500"),currency="INR")
        provider={"status":"captured","order_id":"order_test","amount":50000,"currency":"INR"}
        PaymentService._validate_captured_checkout(o,PaymentType.ADVANCE,"order_test",Decimal("500"),provider)
        for change in ({"status":"authorized"},{"amount":100000},{"order_id":"order_other"},{"currency":"AED"}):
            with self.assertRaises(ValueError):PaymentService._validate_captured_checkout(o,PaymentType.ADVANCE,"order_test",Decimal("500"),{**provider,**change})

    def test_500_mint_requires_signed_offer_before_any_provider_call(self):
        brand=SimpleNamespace(id=uuid4(),slug="carboncraft")
        c=cart();c.pop("advance_offer")
        with patch.object(api.settings,"razorpay_key_id","rzp_test"),patch.object(api.settings,"razorpay_key_secret","isolated"),patch.object(api.settings,"website_api_key",SECRET),patch.object(api.razorpay,"Client") as client:
            with self.assertRaises(HTTPException) as exc:asyncio.run(api.create_razorpay_order_for_checkout(500,c,MagicMock(),brand))
            self.assertEqual(exc.exception.status_code,400);client.assert_not_called()

    def test_valid_500_mint_stashes_exact_offer_and_provider_amount(self):
        brand=SimpleNamespace(id=uuid4(),slug="carboncraft");c=cart();intent=SimpleNamespace(id=uuid4())
        prepare=AsyncMock(return_value=(intent,True));bind=AsyncMock()
        with patch.object(api.settings,"razorpay_key_id","rzp_test"),patch.object(api.settings,"razorpay_key_secret","isolated"),patch.object(api.settings,"website_api_key",SECRET),patch.object(api.razorpay,"Client") as client,patch.object(journey_checkout,"prepare",prepare),patch.object(journey_checkout,"bind_provider",bind),patch.object(api,"_stash_pending_order",AsyncMock()):
            client.return_value.order.create.return_value={"id":"order_test","amount":50000,"currency":"INR","notes":{"journey_intent_id":str(intent.id)}}
            result=asyncio.run(api.create_razorpay_order_for_checkout(500,c,MagicMock(),brand))
            self.assertEqual(result.amount,50000)
            self.assertEqual(prepare.call_args.args[2]["advance_offer"]["token"],c["advance_offer"]["token"])
            self.assertEqual(prepare.call_args.args[2]["advance_offer"]["variant"],"treatment_500")
            self.assertEqual(client.return_value.order.create.call_args.args[0]["amount"],50000)

if __name__=="__main__":unittest.main()
