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
        for key,value in [('currency','INR'),('market','US'),('service','full-service'),('tier','tapnpay'),('paymentOption','cod'),('needsPickup',True),('kind','custom'),('shippingCountry','IN'),('shippingState','Delhi')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                cart=self.cart();cart[key]=value;validate_market_cart(cart,349)
    def test_reject_tampered_money(self):
        for key in ['price','total','payNow','discount']:
            with self.subTest(key=key),self.assertRaises(ValueError):
                cart=self.cart();cart['paymentDetails'][key]=1;validate_market_cart(cart,349)
    def test_reject_missing_address(self):
        cart=self.cart();cart.pop('shippingAddress')
        with self.assertRaises(ValueError):validate_market_cart(cart,349)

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
        built=_build_website_order_create(WebsiteOrderCreate(**cart),SimpleNamespace(slug='carboncraft',id=None),'Test',None,None)
        self.assertEqual((built.market,built.currency,built.shipping_country),('AE','AED','AE'))
        self.assertEqual(built.website_advance_amount,Decimal('49'))
        self.assertEqual(built.subtotal,Decimal('349'))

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
