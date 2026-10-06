"""Checkout convergence preserves explicit physical-card quantities."""
from decimal import Decimal
from uuid import uuid4
from app.api.website.orders import WebsiteOrderCreate, _build_website_order_create
from app.models import Brand
from app.models.order import Order
from app.services.order_service import OrderService


def test_verified_single_card_cart_preserves_quantity_and_pickup_price():
    cart = WebsiteOrderCreate(service='full-service', paymentOption='installment', tier='classic',
        product={'name': 'Metal card', 'price': 3499},
        paymentDetails={'price': 3499, 'total': 3899, 'payNow': 1400}, needsPickup=True)
    data = _build_website_order_create(cart, Brand(id=uuid4(), slug='carboncraft', name='CarbonCraft'),
        'Synthetic buyer', '+919000000001', None)
    assert data.quantity == 1 and data.pickup_requested
    assert data.subtotal == Decimal('3899') and data.website_advance_amount == Decimal('1400')


def test_placeholder_convergence_establishes_count_and_late_callback_cannot_erase_it():
    service = OrderService(None)
    order = Order(card_quantity=None)
    service._enrich_order(order, {'card_quantity': None})
    assert order.card_quantity is None
    service._enrich_order(order, {'card_quantity': 1})
    assert order.card_quantity == 1
    service._enrich_order(order, {'card_quantity': None})
    assert order.card_quantity == 1
    service._enrich_order(order, {'card_quantity': 4})
    assert order.card_quantity == 1


def test_order_bound_pilot_cannot_enable_other_or_historical_orders(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.services.shiprocket_pickup_service import order_enabled
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=1)
    chosen = Order(id=uuid4(), created_at=cutoff+timedelta(seconds=1))
    other = Order(id=uuid4(), created_at=chosen.created_at)
    monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED','false')
    monkeypatch.setenv('SR_FORWARD_PICKUP_PRODUCTION_SINCE',cutoff.isoformat())
    monkeypatch.setenv('SR_FORWARD_PICKUP_PILOT_ORDER_ID',str(chosen.id))
    assert order_enabled(chosen) and not order_enabled(other)
    chosen.created_at=cutoff-timedelta(seconds=1)
    assert not order_enabled(chosen)
    chosen.created_at=cutoff+timedelta(seconds=1)
    monkeypatch.setenv('SR_FORWARD_PICKUP_PILOT_ORDER_ID','invalid-id')
    assert not order_enabled(chosen)
