"""One order, up to three cards: each card costs what that card costs alone, and a single card is exactly as before."""
from dataclasses import asdict, replace

import pytest
from pydantic import ValidationError

from app.services import customer_pilot_policy as policy
from app.services.customer_pilot_policy import (ExtraCard, PilotProposal, QuoteSpec, compute_quote, format_quote,
    order_card_design, product_name, quote_card_lines, render_reply, same_quote_spec)

ONE = dict(tier='classic', service='self', custom=False, pickup=False, discount=0, payment_plan='advance')
CARD = dict(tier='classic', service='self', custom=False, mx_variant=None)


def spec(extra=(), **changes):
    return QuoteSpec(**(ONE | changes | {'extra_cards': [CARD | dict(c) for c in extra]}))


def money(q):
    return q.total_paise, q.pay_now_paise, q.balance_paise


# --- a single card is byte for byte what it was ---------------------------------------------------

def test_a_single_card_never_serialises_extra_cards_so_stored_quotes_are_unchanged():
    one = spec()
    assert one.model_dump() == {**ONE, 'mx_variant': None}
    assert 'extra_cards' not in one.model_dump(mode='json')
    assert 'extra_cards' not in one.model_dump_json()
    stored = {**asdict(compute_quote(one)), 'spec': one.model_dump()}
    assert stored['quantity'] == 1 and stored['spec'] == {**ONE, 'mx_variant': None}


def test_a_stored_single_card_quote_without_the_key_still_matches_and_compares_equal():
    legacy = {**ONE}
    assert same_quote_spec(legacy, spec())
    assert same_quote_spec({**ONE, 'mx_variant': None}, spec())
    assert QuoteSpec.model_validate(legacy).extra_cards == []
    assert not same_quote_spec(legacy, spec(extra=[{}]))


@pytest.mark.parametrize('change', [{}, {'service': 'full', 'pickup': True}, {'custom': True, 'discount': 500},
    {'tier': 'tapnpay', 'service': 'full'}, {'payment_plan': 'cod'}, {'payment_plan': 'full'}, {'mx_variant': 'amex-gold'}])
def test_single_card_money_and_text_are_unchanged(change):
    q = compute_quote(spec(**change))
    assert q.quantity == 1 and q.total_paise == q.pay_now_paise + q.balance_paise
    text = render_reply('{{quote_card}}|{{quote_total}}|{{quote_upfront}}|{{quote_balance}}|{{quote_cod_total}}', q)
    assert '{{' not in text
    assert product_name(q.spec) == policy.product_name(q.spec)
    assert order_card_design(q.spec) == ('Your customised metal card' if q.spec.custom else
        policy.MX_PRODUCTS[q.spec.mx_variant][0] if q.spec.mx_variant else 'Metal card')
    assert format_quote(q).startswith('TEST QUOTE · 1 ')


def test_one_plain_line_for_a_single_card():
    q = compute_quote(spec(service='full'))
    assert render_reply('{{quote_lines}}', q) == 'Our design with your details, full service: ₹3,499'


# --- money ------------------------------------------------------------------------------------

def test_two_cards_of_the_same_type_double_the_price_and_the_advance():
    q = compute_quote(spec(extra=[{}]))
    assert q.quantity == 2
    assert (q.card_total_paise, q.deposit_paise) == (2 * 299900, 2 * 100000)
    assert money(q) == (599800, 200000, 399800)


def test_our_design_plus_a_customised_design():
    q = compute_quote(spec(service='full', extra=[{'service': 'full', 'custom': True}]))
    assert (q.base_price_paise, q.custom_surcharge_paise) == (2 * 349900, 100000)
    assert money(q) == (349900 + 449900, 200000, 599800)


def test_amex_gold_self_transfer_plus_customised_full_service():
    q = compute_quote(spec(mx_variant='amex-gold', extra=[{'service': 'full', 'custom': True}]))
    assert money(q) == (299900 + 449900, 200000, 549800)
    assert q.pickup_fee_paise == 0 and q.discount_paise == 0


def test_the_pickup_fee_is_charged_once_per_order_and_paid_upfront():
    one_full = compute_quote(spec(service='full', pickup=True))
    two_full = compute_quote(spec(service='full', pickup=True, extra=[{'service': 'full'}]))
    assert two_full.pickup_fee_paise == one_full.pickup_fee_paise == 40000
    assert two_full.pay_now_paise == 2 * 100000 + 40000
    assert two_full.total_paise == 2 * 349900 + 40000
    mixed = compute_quote(spec(pickup=True, extra=[{'service': 'full'}]))  # one self-transfer, one full service
    assert mixed.pickup_fee_paise == 40000 and mixed.total_paise == 299900 + 349900 + 40000


def test_pickup_still_needs_a_full_service_card():
    with pytest.raises(ValidationError):
        spec(pickup=True, extra=[{}])


def test_the_discount_is_taken_once_per_order_and_never_above_500():
    q = compute_quote(spec(discount=500, extra=[{}, {}]))
    assert q.discount_paise == 50000 and q.card_total_paise == 3 * 299900 - 50000
    with pytest.raises(ValidationError):
        spec(discount=501, extra=[{}])
    with pytest.raises(ValidationError):  # a per-card discount field does not exist
        ExtraCard(**CARD, discount=500)


def test_a_tapnpay_card_still_never_takes_a_discount():
    with pytest.raises(ValidationError):
        spec(discount=100, extra=[{'tier': 'tapnpay', 'service': 'full'}])
    with pytest.raises(ValidationError):
        spec(tier='tapnpay', service='full', discount=100, extra=[{}])


def test_cod_surcharge_is_on_the_orders_remaining_balance_not_per_card():
    q = compute_quote(spec(payment_plan='cod', extra=[{}]))
    balance = 599800 - 200000
    expected = int((balance * 120 + 5000) // 10000) * 100  # 20% on the balance, nearest whole rupee, half up
    assert q.balance_paise == expected and q.cod_surcharge_paise == expected - balance
    assert q.pay_now_paise == 200000 and q.total_paise == 200000 + expected
    with_pickup = compute_quote(spec(service='full', pickup=True, payment_plan='cod', extra=[{'service': 'full'}]))
    no_pickup = compute_quote(spec(service='full', payment_plan='cod', extra=[{'service': 'full'}]))
    assert with_pickup.cod_surcharge_paise == no_pickup.cod_surcharge_paise  # pickup never carries the surcharge


def test_full_payment_covers_every_card_and_the_pickup():
    q = compute_quote(spec(service='full', pickup=True, payment_plan='full', extra=[{'service': 'full', 'custom': True}]))
    assert q.balance_paise == 0 and q.pay_now_paise == q.total_paise == 349900 + 449900 + 40000


@pytest.mark.parametrize('plan', ['advance', 'cod', 'full'])
@pytest.mark.parametrize('extra', [[{}], [{}, {}], [{'service': 'full', 'custom': True}, {'tier': 'tapnpay', 'service': 'full'}]])
def test_every_multi_card_quote_reconciles(plan, extra):
    q = compute_quote(spec(payment_plan=plan, extra=extra))
    assert q.total_paise == q.pay_now_paise + q.balance_paise
    assert q.total_paise == q.card_total_paise + q.pickup_fee_paise + q.cod_surcharge_paise
    assert all(isinstance(v, int) for k, v in vars(q).items() if k.endswith('_paise'))


# --- the limit and the rules of a card ---------------------------------------------------------------

def test_three_cards_are_allowed_and_four_are_rejected():
    assert compute_quote(spec(extra=[{}, {}])).quantity == 3
    with pytest.raises(ValidationError):
        spec(extra=[{}, {}, {}])
    assert policy.MAX_CARDS == 3


def test_tapnpay_may_be_mixed_in_with_its_own_rules():
    q = compute_quote(spec(extra=[{'tier': 'tapnpay', 'service': 'full'}]))
    assert q.deposit_paise == 100000 + 200000 and q.base_price_paise == 299900 + 699900
    assert money(q) == (299900 + 699900, 300000, 699800)
    assert policy.has_tapnpay(q.spec) and policy.tap_tier(q.spec) == 'classic'
    assert policy.tap_tier(spec(tier='tapnpay', service='full', extra=[{'tier': 'tapnpay', 'service': 'full'}])) == 'tapnpay'
    with pytest.raises(ValidationError):  # TapNpay needs full service, for every card
        spec(extra=[{'tier': 'tapnpay', 'service': 'self'}])


def test_amex_rules_hold_for_every_card():
    with pytest.raises(ValidationError):
        spec(extra=[{'mx_variant': 'amex-gold', 'custom': True}])
    with pytest.raises(ValidationError):
        spec(extra=[{'mx_variant': 'amex-gold', 'tier': 'tapnpay', 'service': 'full'}])
    q = compute_quote(spec(mx_variant='black-centurion', extra=[{'mx_variant': 'amex-gold', 'service': 'full'}]))
    assert money(q) == (349900 + 349900, 200000, 499800)


def test_no_model_typed_amount_or_quantity_is_accepted_anywhere_in_the_quote():
    for bad in ({'amount': 5998}, {'quantity': 2}, {'price': 1}, {'advance': 1}, {'pickup': True}, {'discount': 1}):
        with pytest.raises(ValidationError):
            ExtraCard(**CARD, **bad)
    for bad in ({'quantity': 2}, {'total': 1}, {'card_total_paise': 1}):
        with pytest.raises(ValidationError):
            QuoteSpec(**ONE, **bad)
    with pytest.raises(ValidationError):
        QuoteSpec(**ONE, extra_cards=[dict(CARD, amount=1)])
    with pytest.raises(ValidationError):  # strict: not a tuple or a count
        QuoteSpec(**ONE, extra_cards=2)


@pytest.mark.parametrize('reply', ['Dono cards ₹5998', '2 cards Rs. 5998', 'Total INR 5,998', 'Send 5998 rupees', 'Cards: ₹2999 + ₹2999'])
def test_the_gateway_refuses_an_amount_the_model_typed(reply):
    base = dict(reply=reply, memory_summary='x', quote=spec(extra=[{}]), design_ids=[], design_request=None, lead=None,
        resource_ids=[], button_ids=[], tasks=[], request_human=False, payment_offer=False, shipping_address=None)
    with pytest.raises(ValidationError):
        PilotProposal(**base)


def test_a_forged_multi_card_breakdown_is_rejected():
    q = compute_quote(spec(extra=[{}]))
    with pytest.raises(ValueError):
        render_reply('{{quote_total}}', replace(q, pay_now_paise=100000))
    with pytest.raises(ValueError):
        format_quote(replace(q, quantity=1))


def test_the_model_schema_closes_extra_cards_like_every_other_object():
    schema = PilotProposal.model_json_schema()
    card = schema['$defs']['ExtraCard']
    assert card['additionalProperties'] is False and set(card['required']) == set(card['properties'])
    assert 'default' not in card['properties']['mx_variant']
    quote = schema['$defs']['QuoteSpec']
    assert set(quote['required']) == set(quote['properties']) and 'extra_cards' in quote['required']
    assert 'default' not in quote['properties']['extra_cards']
    assert quote['properties']['extra_cards']['maxItems'] == 2
    assert not {'amount', 'quantity', 'price'} & set(card['properties'])


# --- what the customer and the staff are shown -------------------------------------------------------

def test_the_server_writes_one_priced_line_per_card():
    q = compute_quote(spec(mx_variant='amex-gold', extra=[{'service': 'full', 'custom': True}]))
    assert quote_card_lines(q.spec) == [
        '1. AMEX Gold, self-transfer: ₹2,999', '2. Your customised design, full service: ₹4,499']
    text = render_reply('{{quote_lines}}\nTotal {{quote_total}}. Abhi {{quote_upfront}}, baaki {{quote_balance}}.', q)
    assert text == ('1. AMEX Gold, self-transfer: ₹2,999\n2. Your customised design, full service: ₹4,499\n'
                    'Total ₹7,498. Abhi ₹2,000, baaki ₹5,498.')


def test_quote_lines_needs_a_calculated_quote_like_every_quote_slot():
    with pytest.raises(ValueError):
        render_reply('{{quote_lines}}', None)


def test_product_and_order_design_name_every_card():
    s = spec(mx_variant='amex-gold', extra=[{'service': 'full', 'custom': True}])
    assert product_name(s) == '2 cards: AMEX Gold + Customised design' == order_card_design(s)
    assert len(order_card_design(spec(mx_variant='black-centurion-forest', extra=[
        {'mx_variant': 'black-centurion-forest'}, {'mx_variant': 'black-centurion-forest'}]))) <= 200


def test_the_simulated_quote_itemises_the_cards():
    text = format_quote(compute_quote(spec(service='full', pickup=True, discount=500, extra=[{'service': 'full', 'custom': True}])))
    assert text.startswith('TEST QUOTE · 2 cards in one order')
    assert '1. Our design with your details, full service: ₹3,499' in text
    assert '2. Your customised design, full service: ₹4,499' in text
    assert 'Optional doorstep pickup (once per order): +₹400' in text and 'Card discount (once per order): −₹500' in text
    assert 'Total: ₹7,898' in text and 'Upfront: ₹2,400' in text


# --- the places that read an order or a stored quote -----------------------------------------------

def test_a_multi_card_order_is_never_edited_by_the_self_transfer_upgrade():
    from decimal import Decimal
    from types import SimpleNamespace as NS
    from app.models.order import CardType, OrderStatus, PaymentStatus
    from app.services.customer_pilot_order_changes import price_block
    order = NS(market='IN', currency='INR', shipping_country='IN', status=OrderStatus.PENDING,
        awaiting_payment_verification=False, payment_status=PaymentStatus.PENDING, card_type=CardType.WEBSITE_DESIGN,
        order_number='CC-2611-0001', pickup_requested=False, tracking_number=None, shipped_at=None,
        subtotal=Decimal('2999'), discount=Decimal('0'), amount=Decimal('2999'), total_paid=Decimal('0'),
        card_quantity=1, internal_notes='')
    assert price_block(order, []) is None  # a one-card order is as before
    order.card_quantity = 2
    assert price_block(order, []) == 'multi_card_order'
    order.card_quantity, order.internal_notes = 1, 'Quote stored. 2 CARDS in this order: 1. x'
    assert price_block(order, []) == 'multi_card_order'


def test_reengagement_and_followup_words_for_a_multi_card_quote():
    from app.services.customer_pilot_reengage import product_phrase
    assert product_phrase(None) == 'metal card' and product_phrase({'custom': True}) == 'custom metal card'
    assert product_phrase(spec(extra=[{}]).model_dump()) == 'order of 2 metal cards'
    assert product_phrase(spec(extra=[{}, {}]).model_dump()) == 'order of 3 metal cards'


def test_the_cards_note_for_staff_is_empty_for_one_card_and_names_each_card_otherwise():
    from app.services.customer_pilot_payments import cards_note, order_card_quantity, order_card_type, order_service_type
    from app.models.order import CardType, ServiceType
    assert cards_note(spec()) == ''
    note = cards_note(spec(mx_variant='amex-gold', extra=[{'service': 'full', 'custom': True}]))
    assert note.startswith('2 CARDS in this order: 1. AMEX Gold, self-transfer: ₹2,999; 2. Your customised design, full service')
    assert 'ONE card' in note and 'never by chat' in note
    # Several cards: the most special card type, full service if any card needs it, originals coming in counted.
    mixed = spec(mx_variant='amex-gold', extra=[{'service': 'full', 'custom': True}])
    assert (order_card_type(mixed), order_service_type(mixed), order_card_quantity(mixed)) == (CardType.CUSTOM, ServiceType.FULL_SERVICE, 1)
    assert order_card_type(spec(extra=[{'tier': 'tapnpay', 'service': 'full'}])) == CardType.NFC
    assert order_card_type(spec(mx_variant='amex-gold', extra=[{'mx_variant': 'amex-gold'}])) == CardType.AMERICAN_EXPRESS
    both_self = spec(extra=[{}, {}])
    assert (order_service_type(both_self), order_card_quantity(both_self)) == (ServiceType.DIY, 3)
    assert order_card_quantity(spec(service='full', extra=[{'service': 'full'}])) == 2
    assert order_card_quantity(spec()) == 1 and order_card_quantity(spec(service='full')) == 1


def test_the_person_who_confirms_receipt_sees_how_many_cards_the_advance_is_for():
    from decimal import Decimal
    from types import SimpleNamespace as NS
    from app.services.payment_approval import facts, order_label
    order = NS(order_number='CC-2611-0099')
    one = NS(amount=Decimal('1000'), currency='INR', gateway_response={'quote': {'quantity': 1}})
    two = NS(amount=Decimal('2000'), currency='INR', gateway_response={'quote': {'quantity': 2}})
    old = NS(amount=Decimal('1000'), currency='INR', gateway_response={})  # a payment from before multi-card orders
    assert order_label(order, one) == order_label(order, old) == 'CC-2611-0099'
    assert order_label(order, two) == 'CC-2611-0099 (2 cards)'
    assert facts(order, two, 'Asha', '3 Nov, 10:00 AM').startswith('Payment confirmation needed for order CC-2611-0099 (2 cards).')
    assert facts(order, one, 'Asha', '3 Nov, 10:00 AM').startswith('Payment confirmation needed for order CC-2611-0099.\n')
