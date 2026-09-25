"""Pure market quote tests: no database, credentials, or external calls."""
import copy
import unittest
from decimal import Decimal
from app.services.market_checkout import validate_market_cart

class UAEQuoteTests(unittest.TestCase):
    def cart(self):
        return dict(market='AE',currency='AED',shippingCountry='AE',tier='classic',service='diy',paymentOption='advance',kind='catalog',product={'price':349},paymentDetails={'price':349,'total':349,'payNow':49},shippingAddress='Test building 1',shippingCity='Dubai',shippingState='Dubai')
    def test_valid(self):
        validate_market_cart(self.cart(),Decimal('349'))
    def test_india_legacy(self):
        validate_market_cart({},Decimal('349'))
    def test_reject_cross_currency(self):
        with self.assertRaises(ValueError): validate_market_cart({'currency':'AED'},349)
    def test_reject_tampered_options(self):
        for key,value in [('currency','INR'),('market','US'),('service','full-service'),('tier','tapnpay'),('paymentOption','cod'),('needsPickup',True),('kind','custom'),('shippingCountry','IN')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                cart=self.cart();cart[key]=value;validate_market_cart(cart,349)
    def test_reject_tampered_money(self):
        for key in ['price','total','payNow','discount']:
            with self.subTest(key=key),self.assertRaises(ValueError):
                cart=self.cart();cart['paymentDetails'][key]=1;validate_market_cart(cart,349)
    def test_pay_first_without_address(self):
        cart=self.cart()
        for key in ("shippingAddress", "shippingCity", "shippingState"):
            cart.pop(key)
        validate_market_cart(cart,349)

if __name__=='__main__':unittest.main()

class CaptureCurrencyTests(unittest.TestCase):
    def test_capture_amount_currency_and_status(self):
        from app.services.payment_service import PaymentService
        from app.models.payment import PaymentType
        from types import SimpleNamespace
        order=SimpleNamespace(currency='AED',amount=Decimal('349'),advance_amount=Decimal('49'))
        good=dict(status='captured',currency='AED',order_id='order_test',amount=4900)
        PaymentService._validate_captured_checkout(order,PaymentType.ADVANCE,'order_test',Decimal('49'),good)
        for key,value in [('currency','INR'),('status','authorized'),('amount',34900),('order_id','other')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                changed={**good,key:value}
                PaymentService._validate_captured_checkout(order,PaymentType.ADVANCE,'order_test',Decimal('49'),changed)
    def test_builder_uses_aed49_advance(self):
        from app.api.website.orders import WebsiteOrderCreate,_build_website_order_create
        from types import SimpleNamespace
        cart=UAEQuoteTests().cart();cart['product']['name']='Design'
        for key in ('shippingAddress','shippingCity','shippingState'):
            cart.pop(key)
        built=_build_website_order_create(WebsiteOrderCreate(**cart),SimpleNamespace(slug='carboncraft',id=None),'Test',None,None)
        self.assertEqual((built.market,built.currency,built.shipping_country),('AE','AED','AE'))
        self.assertEqual(built.website_advance_amount,Decimal('49'))
        self.assertEqual(built.subtotal,Decimal('349'))
        self.assertEqual(built.shipping_address,'To be collected')
        self.assertTrue(built.website_payment_unverified)

class BalanceMintTests(unittest.IsolatedAsyncioTestCase):
    async def test_existing_aed_balance_works_with_new_checkout_disabled(self):
        from app.api.website import orders as api
        from types import SimpleNamespace
        from unittest.mock import AsyncMock,patch,Mock
        from uuid import uuid4
        b=SimpleNamespace(slug='carboncraft',id=uuid4())
        existing=SimpleNamespace(brand_id=b.id,amount=Decimal('349'),advance_paid=Decimal('49'),balance_paid=Decimal('0'),currency='AED')
        client=Mock();client.order.create.return_value={'id':'order_balance_test'}
        with patch.object(api.settings,'uae_checkout_enabled',False),patch.object(api.settings,'razorpay_key_id','test'),patch.object(api.settings,'razorpay_key_secret','test'),patch.object(api.OrderService,'get_order_by_number',AsyncMock(return_value=existing)),patch.object(api.razorpay,'Client',return_value=client):
            result=await api.create_razorpay_order_for_checkout(amount=300,order={'kind':'balance','orderNumber':'CC-TEST','market':'AE','currency':'AED'},db=AsyncMock(),brand=b)
        self.assertEqual(result.currency,'AED')
        self.assertEqual(client.order.create.call_args.args[0]['amount'],30000)
        self.assertEqual(client.order.create.call_args.args[0]['currency'],'AED')

class UAECardDetailsTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_emirate_rejected_before_mutation(self):
        from app.api.website import orders as api
        from app.models.order import OrderStatus
        from types import SimpleNamespace
        from unittest.mock import AsyncMock,patch
        from fastapi import HTTPException
        order=SimpleNamespace(market='AE',shipping_country='AE',status=OrderStatus.CONFIRMED,shipping_state='Dubai',shipping_address='Test building',shipping_city='Dubai')
        db=AsyncMock()
        with patch.object(api,'_order_from_card_token',AsyncMock(return_value=order)):
            with self.assertRaises(HTTPException) as ctx:
                await api.submit_card_details(api.CardDetailsSubmit(token='test',shippingState='Delhi'),db=db,brand=SimpleNamespace(slug='carboncraft'))
        self.assertEqual(ctx.exception.status_code,400)
        db.commit.assert_not_awaited()
        self.assertEqual(order.shipping_state,'Dubai')
    def test_prepaid_phone_preserves_country(self):
        from app.api.website.orders import WebsiteOrderCreate
        cart=UAEQuoteTests().cart();cart['product']['name']='Design';cart['whatsappNumber']='+971501234567'
        self.assertEqual(WebsiteOrderCreate(**cart).whatsappNumber,'+971501234567')

class UAEPostpayTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_address_rejected_after_payment(self):
        from app.api.website import orders as api
        from app.models.order import OrderStatus
        from types import SimpleNamespace
        from unittest.mock import AsyncMock,patch
        from fastapi import HTTPException
        from uuid import uuid4
        bid=uuid4();order=SimpleNamespace(id=uuid4(),brand_id=bid,market='AE',shipping_country='AE',status=OrderStatus.CONFIRMED,shipping_address='To be collected',shipping_city='To be collected',shipping_state='To be collected')
        db=AsyncMock()
        with patch.object(api.OrderService,'get_order_by_number',AsyncMock(return_value=order)),patch.object(api,'_make_order_token',return_value='test'):
            with self.assertRaises(HTTPException) as ctx:
                await api.complete_order_details(api.OrderCompleteDetails(orderNumber='CC-TEST',orderToken='test',market='AE'),db=db,brand=SimpleNamespace(id=bid))
        self.assertEqual(ctx.exception.status_code,400)
        db.commit.assert_not_awaited()

class UAEIdempotencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_callback_and_webhook_share_one_aed_advance(self):
        import asyncio
        from test_d01_payment_truth import order, LockedDatabase
        from app.services.payment_service import PaymentService
        from app.models.payment import PaymentType, PaymentMethod
        from types import SimpleNamespace
        from unittest.mock import AsyncMock,patch
        o=order();o.currency='AED';o.market='AE';o.shipping_country='AE'
        o.amount=Decimal('349');o.advance_amount=Decimal('49')
        state=SimpleNamespace(order=o,lock=asyncio.Lock(),payments=[])
        async def duplicate(_):
            await asyncio.sleep(0)
            return state.payments[0] if state.payments else None
        services=[PaymentService(LockedDatabase(state)) for _ in range(2)]
        for service in services:
            service._check_duplicate_payment=AsyncMock(side_effect=duplicate)
            service.verify_payment_signature=lambda *_:True
            service._verify_razorpay_amount=lambda *_:(Decimal('49'),PaymentMethod.CARD,dict(status='captured',currency='AED',order_id='order_test',amount=4900))
        with patch('app.services.payment_service.score_order_event',new=AsyncMock()):
            results=await asyncio.gather(*[service.record_website_payment(o.id,Decimal('49'),PaymentType.ADVANCE,'pay_test','order_test','signature',require_captured=True) for service in services])
        self.assertEqual(len(state.payments),1)
        self.assertEqual(results[0].id,results[1].id)
        self.assertEqual(state.payments[0].currency,'AED')
        self.assertEqual(o.advance_paid,Decimal('49'))
        self.assertEqual(o.amount-o.advance_paid-o.balance_paid,Decimal('300'))

class UAECustomQuoteTests(unittest.TestCase):
    def cart(self):
        cart=UAEQuoteTests().cart()
        cart.update(kind='custom',customImageRefs=['12345678-1234-1234-1234-123456789abc'],requirements='Minimal engraving')
        cart['product']={'name':'Your custom design','price':449}
        cart['paymentDetails']={'price':449,'total':449,'payNow':49}
        return cart
    def test_custom_quote_and_builder(self):
        from app.api.website.orders import WebsiteOrderCreate,_build_website_order_create
        from types import SimpleNamespace
        cart=self.cart()
        validate_market_cart(cart,349)
        built=_build_website_order_create(WebsiteOrderCreate(**cart),SimpleNamespace(slug='carboncraft',id=None),'Test',None,None)
        self.assertEqual(built.subtotal,Decimal('449'))
        self.assertEqual(built.website_advance_amount,Decimal('49'))
        self.assertEqual(built.subtotal-built.website_advance_amount,Decimal('400'))
        self.assertEqual(built.currency,'AED')
    def test_custom_tampering_rejected(self):
        for patch in ({'customImageRefs':[]},{'customImageRefs':['x']*6},{'kind':'catalog'},{'service':'full-service'}):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                validate_market_cart({**self.cart(),**patch},349)
        cart=self.cart();cart['paymentDetails']['total']=349
        with self.assertRaises(ValueError):validate_market_cart(cart,349)
