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
